# model-service/app/schemas.py
from pydantic import BaseModel, Field, field_validator
from typing import Optional


class FeatureSet(BaseModel):
    income: float = Field(..., ge=0, le=1_000_000, description="Ingreso anual en USD")
    debt_ratio: float = Field(..., ge=0.0, le=1.0, description="Ratio deuda/ingreso")
    credit_score: float = Field(..., ge=300, le=850, description="Score crediticio FICO")
    employment_years: float = Field(..., ge=0, le=50, description="Años de empleo")
    num_accounts: int = Field(..., ge=0, le=30, description="Número de cuentas bancarias")


class PredictionRequest(BaseModel):
    customer_id: str = Field(..., description="Identificador único del cliente")
    features: dict[str, float] = Field(..., description="Features para la predicción")

    @field_validator("features")
    @classmethod
    def validate_required_features(cls, v):
        required = {"income", "debt_ratio", "credit_score", "employment_years", "num_accounts"}
        missing = required - set(v.keys())
        if missing:
            raise ValueError(f"Features requeridos faltantes: {missing}")
        return v


class PredictionResponse(BaseModel):
    customer_id: str
    label: str = Field(..., description="'low_risk' o 'high_risk'")
    confidence: float = Field(..., ge=0.0, le=1.0)
    latency_ms: float
    model_version: str


class HealthResponse(BaseModel):
    status: str
    version: str
    env: str
