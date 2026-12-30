from .grpc_server import start_grpc
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .database import Base, SessionLocal, engine, wait_for_db
from .models import Stock
from .oauth import router as oauth_router
from .routes import router
from .saga import start_saga
from .service import publish_snapshot

SEED = [
    {"product_id": "1", "quantity": 12},  # Lenovo ThinkPad E14
    {"product_id": "2", "quantity": 20},  # Samsung Galaxy A55
    {"product_id": "3", "quantity": 8},   # Sony WH-1000XM5
    {"product_id": "4", "quantity": 25},  # Logitech MX Master 3S
    {"product_id": "5", "quantity": 10},  # Dell UltraSharp 27
    {"product_id": "6", "quantity": 15},  # Apple iPad Air
]


def seed() -> None:
    with SessionLocal() as db:
        if db.query(Stock).count() == 0:
            db.add_all([Stock(**row) for row in SEED])
            db.commit()


@asynccontextmanager
async def lifespan(app: FastAPI):
    wait_for_db()
    Base.metadata.create_all(engine)
    seed()
    with SessionLocal() as db:
        publish_snapshot(db)
    saga_stop = start_saga()
    grpc_server = start_grpc()
    yield
    saga_stop.set()
    grpc_server.stop(grace=2)


app = FastAPI(title="Inventory Service", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(RequestValidationError)
async def validation_handler(request, exc):
    first = exc.errors()[0]
    loc = ".".join(str(x) for x in first["loc"] if x != "body")
    return JSONResponse(
        status_code=422,
        content={"message": "Invalid request body.", "detail": f"{loc}: {first['msg']}"},
    )


@app.exception_handler(HTTPException)
async def http_error(request, exc):
    return JSONResponse(status_code=exc.status_code,
                        content={"message": exc.detail, "detail": exc.detail})


app.include_router(router)
app.include_router(oauth_router)


@app.get("/health")
def health():
    return {"status": "UP", "service": "inventory"}