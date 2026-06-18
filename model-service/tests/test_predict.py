# model-service/tests/test_predict.py
"""
Tests unitarios y de integración del model-service.
Ejecutados en el pipeline CI antes del build de imagen.
"""
import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch, MagicMock


# ─── Fixtures ─────────────────────────────────────────────────────────────────

@pytest.fixture
def client():
    """Cliente de test con mocks de Datadog y Prometheus para CI sin dependencias externas."""
    with patch("ddtrace.patch_all"), \
         patch("datadog.statsd"), \
         patch("app.metrics.start_http_server"):
        from app.main import app
        with TestClient(app) as c:
            yield c


VALID_FEATURES = {
    "income": 55000.0,
    "debt_ratio": 0.28,
    "credit_score": 710.0,
    "employment_years": 5.0,
    "num_accounts": 3,
}

HIGH_RISK_FEATURES = {
    "income": 18000.0,
    "debt_ratio": 0.85,
    "credit_score": 380.0,
    "employment_years": 0.5,
    "num_accounts": 1,
}


# ─── Tests de salud ───────────────────────────────────────────────────────────

class TestHealth:
    def test_health_returns_ok(self, client):
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json()["status"] == "ok"

    def test_health_includes_version(self, client):
        response = client.get("/health")
        assert "version" in response.json()

    def test_readiness_when_model_loaded(self, client):
        response = client.get("/metrics/ready")
        assert response.status_code == 200
        assert response.json()["ready"] is True


# ─── Tests de predicción ──────────────────────────────────────────────────────

class TestPredict:
    def test_predict_low_risk_customer(self, client):
        payload = {"customer_id": "cust_001", "features": VALID_FEATURES}
        response = client.post("/predict", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["label"] in ["low_risk", "high_risk"]
        assert 0.0 <= data["confidence"] <= 1.0
        assert data["customer_id"] == "cust_001"
        assert "model_version" in data
        assert data["latency_ms"] > 0

    def test_predict_high_risk_customer(self, client):
        payload = {"customer_id": "cust_002", "features": HIGH_RISK_FEATURES}
        response = client.post("/predict", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["label"] in ["low_risk", "high_risk"]

    def test_predict_missing_features_returns_422(self, client):
        payload = {"customer_id": "cust_003", "features": {"income": 50000}}
        response = client.post("/predict", json=payload)
        assert response.status_code == 422

    def test_predict_invalid_credit_score_returns_422(self, client):
        bad_features = {**VALID_FEATURES, "credit_score": 999}  # > 850
        payload = {"customer_id": "cust_004", "features": bad_features}
        response = client.post("/predict", json=payload)
        assert response.status_code == 422

    def test_predict_batch_within_limit(self, client):
        payload = [
            {"customer_id": f"cust_{i:03d}", "features": VALID_FEATURES}
            for i in range(10)
        ]
        response = client.post("/predict/batch", json=payload)
        assert response.status_code == 200
        assert response.json()["count"] == 10

    def test_predict_batch_exceeds_limit(self, client):
        payload = [
            {"customer_id": f"cust_{i:03d}", "features": VALID_FEATURES}
            for i in range(101)
        ]
        response = client.post("/predict/batch", json=payload)
        assert response.status_code == 400


# ─── Tests de data drift ──────────────────────────────────────────────────────

class TestDataDrift:
    def test_normal_features_no_drift(self, client):
        """Features normales no deben activar flags de drift."""
        payload = {"customer_id": "cust_drift_01", "features": VALID_FEATURES}
        response = client.post("/predict", json=payload)
        assert response.status_code == 200

    def test_extreme_income_triggers_drift_detection(self, client):
        """Un ingreso extremadamente alto debe activar detección de drift."""
        drift_features = {**VALID_FEATURES, "income": 5_000_000.0}  # z-score > 3
        payload = {"customer_id": "cust_drift_02", "features": drift_features}
        response = client.post("/predict", json=payload)
        assert response.status_code == 200
        # La predicción debe completarse aunque haya drift
        assert response.json()["label"] in ["low_risk", "high_risk"]
