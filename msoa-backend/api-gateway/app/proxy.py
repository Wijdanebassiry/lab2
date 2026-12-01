"""Transfert transparent d'une requete vers un microservice (reverse proxy).

forward() ne choisit pas la destination : la passerelle (main.py) lui donne
l'adresse deja resolue. Elle transmet la requete sans la modifier et renvoie la
reponse du service telle quelle.
"""

import logging
import uuid

import httpx
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

logger = logging.getLogger("gateway.proxy")

# En-tetes propres a une connexion : ils ne sont jamais retransmis (RFC 9110).
HOP_BY_HOP = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "proxy-connection",
    "te",
    "trailer",
    "transfer-encoding",
    "upgrade",
}
# Recalcules par httpx pour la requete vers le service.
REQUEST_DROPPED = HOP_BY_HOP | {"host", "content-length"}
# httpx decode deja le corps de la reponse : on ne renvoie ni sa longueur ni son encodage.
RESPONSE_DROPPED = HOP_BY_HOP | {"content-length", "content-encoding"}


def _declared_in_connection(headers: list[tuple[str, str]]) -> set[str]:
    """Noms d'en-tetes cites dans l'en-tete Connection : ils sont aussi propres a la connexion."""
    names: set[str] = set()
    for name, value in headers:
        if name.lower() == "connection":
            names.update(token.strip().lower() for token in value.split(",") if token.strip())
    return names


def _target_url(request: Request, address: str) -> str:
    """address + chemin brut + query string telle quelle (sans decoder ni re-encoder)."""
    raw_path = request.scope.get("raw_path")
    if raw_path:
        path = raw_path.split(b"?", 1)[0].decode("latin-1")
    else:
        path = request.url.path
    url = address.rstrip("/") + path
    query = request.scope.get("query_string", b"")
    if query:
        url += "?" + query.decode("latin-1")
    return url


def _request_headers(request: Request) -> list[tuple[str, str]]:
    """En-tetes a envoyer au service : ceux du client, sans ceux de connexion, plus X-Forwarded-*."""
    incoming = [(k.decode("latin-1"), v.decode("latin-1")) for k, v in request.headers.raw]
    dropped = REQUEST_DROPPED | _declared_in_connection(incoming)

    headers: list[tuple[str, str]] = []
    forwarded_for: list[str] = []
    request_id = None
    for name, value in incoming:
        lower = name.lower()
        if lower in dropped or lower in ("x-forwarded-proto", "x-forwarded-host"):
            continue
        if lower == "x-forwarded-for":
            forwarded_for.append(value)
            continue
        if lower == "x-request-id":
            request_id = value  # on garde l'identifiant fourni par le client
            continue
        headers.append((name, value))

    if request.client and request.client.host:
        forwarded_for.append(request.client.host)
    if forwarded_for:
        headers.append(("X-Forwarded-For", ", ".join(forwarded_for)))
    headers.append(("X-Forwarded-Proto", request.url.scheme))
    headers.append(("X-Forwarded-Host", request.headers.get("host", request.url.netloc)))
    headers.append(("X-Request-Id", request_id or str(uuid.uuid4())))
    return headers


async def forward(request, service, address, client):
    """Transmet `request` a `address` avec `client` (httpx.AsyncClient) et renvoie une Response."""
    url = _target_url(request, address)
    body = await request.body()

    try:
        upstream = await client.request(
            request.method,
            url,
            headers=_request_headers(request),
            content=body or None,
            follow_redirects=False,  # les redirections sont renvoyees au client
        )
    except httpx.TimeoutException as exc:
        logger.warning("%s %s -> %s : delai depasse (%s)", request.method, url, service, exc)
        return JSONResponse({"error": f"{service} did not answer in time"}, status_code=504)
    except httpx.RequestError as exc:
        logger.warning("%s %s -> %s : injoignable (%s)", request.method, url, service, exc)
        return JSONResponse({"error": f"{service} is unreachable"}, status_code=502)

    response = Response(content=upstream.content, status_code=upstream.status_code)
    upstream_headers = upstream.headers.multi_items()
    dropped = RESPONSE_DROPPED | _declared_in_connection(upstream_headers)
    for name, value in upstream_headers:
        if name.lower() in dropped:
            continue
        # raw_headers garde les doublons (plusieurs Set-Cookie)
        response.raw_headers.append((name.lower().encode("latin-1"), value.encode("latin-1")))
    return response