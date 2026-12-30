# Proposition Auth Lab 9 — a valider par Wijdane avant fusion

Base: `main` du depot d'equipe + changement Inventory branche `inventory-lab8-lab9`
(ConfigMap `jwt-public-key`, chemin `/keys/public/jwt-public.pem`).

## Constat
- `main` contient encore Auth ancien: image 1.0, HS256, SQLite, token 1 jour.
- Shipping, Payments et Inventory verifient deja les tokens utilisateur RS256
  avec la cle publique d'Auth (empreinte d2f4d0ca...af0eeb verifiee).
- Inventory et Payments ont des `oauth.py` provisoires HS256 separes.

## Proposition
1. Remplacer `msoa-backend/auth-service` par Auth Lab 9 RS256 de Hiba.
2. Ajouter `POST /oauth/token` dans Auth (alias `/api/auth/oauth/token`):
   client_credentials, RS256, iss=msoa-auth, aud=msoa-api,
   token_type=access, scope, sans role, duree 15 minutes.
   Clients prepares: `inventory-partner` (inventory:read/write),
   `accounting-client` (payments:read). Secrets uniquement par variables
   d'environnement / Kubernetes Secrets, jamais dans Git.
3. Kubernetes: image Auth 2.3 a construire/pousser apres validation,
   CPU request 200m, readinessProbe, HPA 1-6 a 70%, PostgreSQL Auth,
   Secret `auth-jwt-private`, ConfigMap `jwt-public-key`,
   Secret `auth-db-secret`, Secret `auth-oauth-secrets`.
4. Compose: service `auth-db` PostgreSQL + Auth 2.3, cles montees depuis
   `deploy/keys/private` (non versionne) et `deploy/keys/public`.
5. Gateway: le proxy transmet deja `Authorization`; aucun edge_auth.py.
   Validation JWT locale dans chaque microservice.

## Reste a valider / adapter par l'equipe
- Accord leader pour remplacer Auth 1.0 dans la pile commune.
- Clients/scopes Catalog si scenario fournisseur retenu.
- Inventory/Payments: accepter les tokens OAuth RS256 d'Auth, puis retirer
  leurs oauth.py provisoires HS256.
- Creer les Secrets dans le cluster de demo sans envoyer la cle privee
  ni les client secrets dans le groupe.
- Construire et pousser `hibabounaga/auth-service:2.4`, puis test bout en bout.

## Tests prepares
- OAuth Auth: 2 tests Django passes localement (claims RS256, mauvais
  secret rejete, mauvais scope rejete).
