# model-service/app/main.py
"""
Servicio de inferencia ML — Clasificador de Riesgo Crediticio
Instrumentado con: Datadog APM + Prometheus custom metrics
"""
import os
import time
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
import uvicorn

# Datadog — inicializar ANTES de cualquier otro import de la app
from ddtrace import patch_all, tracer
from ddtrace.contrib.fastapi import TraceMiddleware
patch_all()

from .model import ModelPredictor
from .schemas import PredictionRequest, PredictionResponse, HealthResponse
from .metrics import (
    MODEL_INFERENCE_LATENCY,
    MODEL_PREDICTIONS_TOTAL,
    MODEL_CONFIDENCE_HISTOGRAM,
    LOW_CONFIDENCE_COUNTER,
    start_metrics_server,
)

# ─── Logging estructurado (compatible con Datadog Log Management) ──────────────
logging.basicConfig(
    level=logging.INFO,
    format='{"time": "%(asctime)s", "level": "%(levelname)s", '
           '"service": "model-service", "message": "%(message)s", '
           '"dd.trace_id": "%(dd.trace_id)s", "dd.span_id": "%(dd.span_id)s"}',
)
logger = logging.getLogger(__name__)

MODEL_VERSION = os.getenv("MODEL_VERSION", "1.0.0")
ENV = os.getenv("DD_ENV", "development")


# ─── Lifespan: inicialización y teardown ──────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info(f"Iniciando model-service v{MODEL_VERSION} en entorno {ENV}")
    app.state.predictor = ModelPredictor(version=MODEL_VERSION)
    start_metrics_server(port=8001)  # Prometheus scrape endpoint
    logger.info("ModelPredictor cargado — servidor de métricas Prometheus activo en :8001")
    yield
    logger.info("Apagando model-service")


# ─── App ──────────────────────────────────────────────────────────────────────
app = FastAPI(
    title="ML Model Service — Credit Risk Classifier",
    version=MODEL_VERSION,
    lifespan=lifespan,
)
app.add_middleware(TraceMiddleware, service="model-service")


# ─── Endpoints ────────────────────────────────────────────────────────────────

@app.get("/health", response_model=HealthResponse, tags=["ops"])
async def health():
    """Endpoint de salud — usado por Kubernetes liveness/readiness probes."""
    return HealthResponse(
        status="ok",
        version=MODEL_VERSION,
        env=ENV,
    )


@app.get("/metrics/ready", tags=["ops"])
async def readiness():
    """Readiness probe — valida que el modelo está cargado."""
    if not hasattr(app.state, "predictor") or app.state.predictor is None:
        raise HTTPException(status_code=503, detail="Modelo no disponible")
    return {"ready": True}


@app.post("/predict", response_model=PredictionResponse, tags=["inference"])
async def predict(request: PredictionRequest):
    """
    Endpoint de inferencia principal.
    
    Realiza una predicción de riesgo crediticio e instrumenta:
    - Datadog APM span con atributos del modelo
    - Métricas Prometheus de latencia y confianza
    """
    predictor: ModelPredictor = app.state.predictor
    start_time = time.time()

    with tracer.trace("model.predict", service="model-service", resource="credit_risk") as span:
        span.set_tag("model.version", MODEL_VERSION)
        span.set_tag("model.type", "gradient_boosting_classifier")
        span.set_tag("env", ENV)
        span.set_tag("request.customer_id", request.customer_id)

        try:
            result = predictor.predict(request.features)
            confidence = result["confidence"]
            label = result["label"]
            latency_ms = (time.time() - start_time) * 1000

            # ── Datadog custom metrics via DogStatsD ──────────────────────────
            from datadog import statsd
            statsd.histogram(
                "model.prediction.confidence",
                confidence,
                tags=[f"env:{ENV}", f"model_version:{MODEL_VERSION}", f"label:{label}"],
            )
            statsd.timing(
                "model.inference.latency_ms",
                latency_ms,
                tags=[f"env:{ENV}", f"model_version:{MODEL_VERSION}"],
            )
            statsd.increment(
                "model.predictions.total",
                tags=[f"env:{ENV}", f"label:{label}"],
            )

            if confidence < 0.60:
                statsd.increment(
                    "model.prediction.low_confidence",
                    tags=[f"env:{ENV}", f"model_version:{MODEL_VERSION}"],
                )
                span.set_tag("prediction.low_confidence", True)
                logger.warning(
                    f"Predicción de baja confianza: customer_id={request.customer_id} "
                    f"confidence={confidence:.3f} label={label}"
                )

            # ── Prometheus metrics ────────────────────────────────────────────
            MODEL_INFERENCE_LATENCY.labels(
                model_version=MODEL_VERSION, env=ENV
            ).observe(latency_ms / 1000)

            MODEL_PREDICTIONS_TOTAL.labels(
                model_version=MODEL_VERSION, label=label, env=ENV
            ).inc()

            MODEL_CONFIDENCE_HISTOGRAM.labels(
                model_version=MODEL_VERSION, env=ENV
            ).observe(confidence)

            if confidence < 0.60:
                LOW_CONFIDENCE_COUNTER.labels(
                    model_version=MODEL_VERSION, env=ENV
                ).inc()

            # ── Enriquecer span con resultado ─────────────────────────────────
            span.set_tag("prediction.label", label)
            span.set_tag("prediction.confidence", confidence)
            span.set_tag("prediction.latency_ms", round(latency_ms, 2))

            logger.info(
                f"Predicción completada: customer_id={request.customer_id} "
                f"label={label} confidence={confidence:.3f} latency_ms={latency_ms:.1f}"
            )

            return PredictionResponse(
                customer_id=request.customer_id,
                label=label,
                confidence=confidence,
                latency_ms=round(latency_ms, 2),
                model_version=MODEL_VERSION,
            )

        except Exception as e:
            span.set_tag("error", True)
            span.set_tag("error.message", str(e))
            logger.error(f"Error en predicción: customer_id={request.customer_id} error={e}")
            raise HTTPException(status_code=500, detail="Error interno de inferencia")


@app.post("/predict/batch", tags=["inference"])
async def predict_batch(requests: list[PredictionRequest]):
    """Inferencia en lote — hasta 100 registros por request."""
    if len(requests) > 100:
        raise HTTPException(status_code=400, detail="Máximo 100 registros por batch")

    with tracer.trace("model.predict_batch", service="model-service") as span:
        span.set_tag("batch.size", len(requests))
        results = []
        for req in requests:
            # Reutiliza lógica del endpoint /predict internamente
            predictor: ModelPredictor = app.state.predictor
            result = predictor.predict(req.features)
            results.append({
                "customer_id": req.customer_id,
                "label": result["label"],
                "confidence": result["confidence"],
            })
        return {"predictions": results, "count": len(results)}


if __name__ == "__main__":
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=False)
