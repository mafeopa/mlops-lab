# agent-service/app/main.py
"""
Agente IA — API FastAPI
Endpoints de conversación con el FinancialAgent.
"""
import os
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
import uvicorn

from ddtrace import patch_all
from ddtrace.contrib.fastapi import TraceMiddleware
patch_all()

from .agent import FinancialAgent
from .metrics import start_metrics_server

logging.basicConfig(
    level=logging.INFO,
    format='{"time": "%(asctime)s", "level": "%(levelname)s", '
           '"service": "agent-service", "message": "%(message)s", '
           '"dd.trace_id": "%(dd.trace_id)s", "dd.span_id": "%(dd.span_id)s"}',
)
logger = logging.getLogger(__name__)

AGENT_VERSION = os.getenv("AGENT_VERSION", "1.0.0")
ENV = os.getenv("DD_ENV", "development")


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info(f"Iniciando agent-service v{AGENT_VERSION}")
    app.state.agent = FinancialAgent()
    start_metrics_server(port=8003)
    logger.info("FinancialAgent listo — Prometheus activo en :8003")
    yield
    logger.info("Apagando agent-service")


app = FastAPI(
    title="AI Agent Service — Financial Advisor",
    version=AGENT_VERSION,
    lifespan=lifespan,
)
app.add_middleware(TraceMiddleware, service="agent-service")


# ─── Schemas ──────────────────────────────────────────────────────────────────

class ChatMessage(BaseModel):
    role: str = Field(..., pattern="^(user|assistant)$")
    content: str


class AgentRequest(BaseModel):
    session_id: str = Field(..., description="ID de sesión para trazabilidad")
    query: str = Field(..., min_length=5, max_length=2000)
    history: list[ChatMessage] = Field(default=[], max_length=20)


class AgentResponse(BaseModel):
    session_id: str
    response: str
    sources: list[dict]
    metadata: dict


# ─── Endpoints ────────────────────────────────────────────────────────────────

@app.get("/health")
async def health():
    return {"status": "ok", "version": AGENT_VERSION, "env": ENV}


@app.post("/chat", response_model=AgentResponse)
async def chat(request: AgentRequest):
    """
    Endpoint de conversación con el agente IA.
    
    Traza el flujo completo en Datadog LLM Observability:
    - Workflow span (run completo)
    - Task span (retrieve_context)
    - LLM span (call_llm con tokens)
    """
    agent: FinancialAgent = app.state.agent
    try:
        history = [{"role": m.role, "content": m.content} for m in request.history]
        result = agent.run(
            query=request.query,
            session_id=request.session_id,
            history=history,
        )
        return AgentResponse(
            session_id=request.session_id,
            response=result["response"],
            sources=result["sources"],
            metadata=result["metadata"],
        )
    except Exception as e:
        logger.error(f"Error en agent.run: session_id={request.session_id} error={e}")
        raise HTTPException(status_code=500, detail="Error interno del agente")


if __name__ == "__main__":
    uvicorn.run("app.main:app", host="0.0.0.0", port=8002, reload=False)
