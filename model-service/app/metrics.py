# model-service/app/metrics.py
"""
Métricas Prometheus custom para el model-service.
Se exponen en :8001/metrics para scraping por Prometheus.
"""
from prometheus_client import (
    Counter,
    Histogram,
    Gauge,
    start_http_server,
    REGISTRY,
)

# ─── Histograma de latencia de inferencia ─────────────────────────────────────
MODEL_INFERENCE_LATENCY = Histogram(
    name="model_inference_latency_seconds",
    documentation="Latencia de inferencia del modelo en segundos",
    labelnames=["model_version", "env"],
    buckets=[0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5],
)

# ─── Contador total de predicciones ───────────────────────────────────────────
MODEL_PREDICTIONS_TOTAL = Counter(
    name="model_predictions_total",
    documentation="Total de predicciones realizadas por label",
    labelnames=["model_version", "label", "env"],
)

# ─── Histograma de distribución de confianza ──────────────────────────────────
MODEL_CONFIDENCE_HISTOGRAM = Histogram(
    name="model_prediction_confidence",
    documentation="Distribución de confianza de las predicciones (señal de data drift)",
    labelnames=["model_version", "env"],
    buckets=[0.5, 0.55, 0.60, 0.65, 0.70, 0.75, 0.80, 0.85, 0.90, 0.95, 1.0],
)

# ─── Contador de predicciones con baja confianza (data drift proxy) ───────────
LOW_CONFIDENCE_COUNTER = Counter(
    name="model_low_confidence_predictions_total",
    documentation="Predicciones con confianza < 0.60 — proxy de data drift",
    labelnames=["model_version", "env"],
)

# ─── Gauge de versión del modelo (útil para alertas de rollback) ──────────────
MODEL_VERSION_INFO = Gauge(
    name="model_version_info",
    documentation="Información de la versión del modelo activa",
    labelnames=["model_version", "env"],
)

# ─── Contador de drift detectado por feature ──────────────────────────────────
DATA_DRIFT_COUNTER = Counter(
    name="model_data_drift_total",
    documentation="Features con data drift detectado (z-score > 3.0)",
    labelnames=["feature", "model_version", "env"],
)


def start_metrics_server(port: int = 8001) -> None:
    """Inicia el servidor HTTP de Prometheus en el puerto especificado."""
    start_http_server(port)
