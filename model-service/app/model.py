# model-service/app/model.py
"""
ModelPredictor — Clasificador de Riesgo Crediticio
Simula un modelo GradientBoosting con detección de data drift integrada.
En producción real, cargarías tu modelo desde MLflow, S3, o GCS.
"""
import os
import time
import hashlib
import logging
import numpy as np
from typing import Any

from ddtrace import tracer
from ddtrace.llmobs import LLMObs  # Para modelos custom en DD ML Observability

logger = logging.getLogger(__name__)

# Umbrales de referencia (distribución del training set)
REFERENCE_STATS = {
    "income":          {"mean": 52000.0, "std": 18000.0},
    "debt_ratio":      {"mean": 0.35,    "std": 0.15},
    "credit_score":    {"mean": 680.0,   "std": 80.0},
    "employment_years":{"mean": 6.5,     "std": 4.0},
    "num_accounts":    {"mean": 3.2,     "std": 1.5},
}

DRIFT_Z_THRESHOLD = 3.0  # z-score > 3 → posible drift


class ModelPredictor:
    """
    Encapsula el modelo de clasificación y la lógica de instrumentación.
    
    Instrumenta automáticamente:
    - Datadog APM (via ddtrace)
    - Data drift detection → DogStatsD metrics
    - Prometheus metrics (expuestas desde metrics.py)
    """

    def __init__(self, version: str = "1.0.0"):
        self.version = version
        self.model = self._load_model()
        logger.info(f"Modelo v{version} cargado correctamente")

    def _load_model(self):
        """
        Carga el modelo serializado.
        En este laboratorio simulamos el modelo para no requerir MLflow.
        En producción: mlflow.sklearn.load_model("models:/credit-risk/Production")
        """
        # Simulación del modelo para el laboratorio
        class _SimulatedModel:
            def predict_proba(self, features: np.ndarray) -> np.ndarray:
                """Simula probabilidades realistas basadas en los features."""
                # Lógica determinista basada en features para reproducibilidad
                score = (
                    0.3 * (features[0, 2] / 850)          # credit_score normalizado
                    - 0.25 * features[0, 1]                # debt_ratio (negativo)
                    + 0.2 * (features[0, 0] / 100000)      # income normalizado
                    + 0.15 * (features[0, 3] / 20)         # employment_years
                    + 0.1 * np.random.uniform(-0.1, 0.1)   # ruido realista
                )
                prob_low_risk = min(max(score, 0.05), 0.95)
                return np.array([[1 - prob_low_risk, prob_low_risk]])

        return _SimulatedModel()

    @tracer.wrap(service="model-service", resource="model.predict_internal")
    def predict(self, features: dict[str, float]) -> dict[str, Any]:
        """
        Ejecuta la inferencia y detecta data drift en tiempo real.
        
        Args:
            features: diccionario con los features del cliente
            
        Returns:
            dict con label, confidence y metadata de drift
        """
        # 1. Validar y vectorizar features
        feature_array = self._vectorize(features)

        # 2. Detectar drift ANTES de inferencia
        drift_flags = self._detect_drift(features)

        # 3. Inferencia
        proba = self.model.predict_proba(feature_array)
        prob_low_risk = float(proba[0, 1])
        prob_high_risk = float(proba[0, 0])

        label = "low_risk" if prob_low_risk >= 0.5 else "high_risk"
        confidence = max(prob_low_risk, prob_high_risk)

        # 4. Reportar drift a Datadog si se detectó
        if drift_flags:
            self._report_drift(drift_flags, features)

        return {
            "label": label,
            "confidence": confidence,
            "probabilities": {
                "low_risk": round(prob_low_risk, 4),
                "high_risk": round(prob_high_risk, 4),
            },
            "drift_detected": len(drift_flags) > 0,
            "drift_features": drift_flags,
        }

    def _vectorize(self, features: dict[str, float]) -> np.ndarray:
        """Convierte el dict de features a array ordenado para el modelo."""
        ordered = [
            features.get("income", 0.0),
            features.get("debt_ratio", 0.0),
            features.get("credit_score", 600.0),
            features.get("employment_years", 0.0),
            features.get("num_accounts", 0.0),
        ]
        return np.array([ordered])

    def _detect_drift(self, features: dict[str, float]) -> list[str]:
        """
        Detecta data drift por z-score respecto a la distribución de training.
        
        Retorna lista de features con drift detectado.
        """
        drift_flags = []
        for feature_name, stats in REFERENCE_STATS.items():
            value = features.get(feature_name)
            if value is None:
                continue
            z_score = abs((value - stats["mean"]) / stats["std"])
            if z_score > DRIFT_Z_THRESHOLD:
                drift_flags.append(feature_name)
                logger.warning(
                    f"Data drift detectado: feature={feature_name} "
                    f"value={value} z_score={z_score:.2f}"
                )
        return drift_flags

    def _report_drift(self, drift_flags: list[str], features: dict):
        """Envía métricas de drift a Datadog via DogStatsD."""
        from datadog import statsd
        for feature in drift_flags:
            statsd.increment(
                "model.data_drift.detected",
                tags=[
                    f"env:{os.getenv('DD_ENV', 'development')}",
                    f"model_version:{self.version}",
                    f"feature:{feature}",
                ],
            )
            statsd.gauge(
                "model.feature.value",
                features.get(feature, 0),
                tags=[
                    f"feature:{feature}",
                    f"model_version:{self.version}",
                ],
            )
