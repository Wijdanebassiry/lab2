from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.exceptions import HTTPException as FHTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.encoders import jsonable_encoder
from .database import Base, engine
from .routes import router
from .oauth import router as oauth_router
from .messaging import kafka_events
from contextlib import asynccontextmanager
from .messaging import kafka_events, rabbit
from .messaging.kafka_consumer import consumer as saga_consumer

Base.metadata.create_all(bind=engine)

@asynccontextmanager
async def lifespan(app):
    saga_consumer.start()          # Lab 8 Q11 : ecoute orders.events (OrderCancelled)
    yield
    await saga_consumer.stop()
    kafka_events.publisher.close()
    rabbit.publisher.close()
     # vide et ferme proprement le producteur Kafka

app = FastAPI(title="Payment Service", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"],
                   allow_methods=["*"], allow_headers=["*"])

@app.exception_handler(FHTTPException)
async def http_exc(request: Request, exc: FHTTPException):
    return JSONResponse(status_code=exc.status_code,
                        content={"message": exc.detail, "detail": exc.detail})

@app.exception_handler(RequestValidationError)
async def validation_exc(request: Request, exc: RequestValidationError):
    # Meme format d'erreur que les autres codes (cf. CONTRACTS.md)
    return JSONResponse(status_code=422,
                        content={"message": "Invalid request body.",
                                 "detail": jsonable_encoder(exc.errors())})
app.include_router(router)
app.include_router(oauth_router)

@app.get("/health")
def health():
    return {"status": "UP", "service": "payment"}