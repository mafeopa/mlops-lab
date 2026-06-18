# agent-service/app/agent.py
"""
Agente IA — Asistente de Análisis Financiero con RAG
Instrumentado con: Datadog LLM Observability + Prometheus custom metrics
"""
import os
import time
import logging
from typing import Optional

from ddtrace.llmobs import LLMObs
from ddtrace.llmobs.decorators import workflow, task, llm, embedding

from .metrics import (
    AGENT_REQUEST_LATENCY,
    AGENT_REQUESTS_TOTAL,
    LLM_TOKEN_USAGE,
    RETRIEVAL_LATENCY,
    RETRIEVAL_DOCS_RETRIEVED,
)

logger = logging.getLogger(__name__)

# ─── Inicializar LLM Observability ────────────────────────────────────────────
LLMObs.enable(
    ml_app="devops-ai-agent",
    env=os.getenv("DD_ENV", "development"),
    api_key=os.getenv("DD_API_KEY"),
)

MODEL_PROVIDER = os.getenv("LLM_PROVIDER", "anthropic")
MODEL_NAME = os.getenv("LLM_MODEL", "claude-sonnet-4-6")
AGENT_VERSION = os.getenv("AGENT_VERSION", "1.0.0")


class FinancialAgent:
    """
    Agente de análisis financiero con arquitectura RAG.
    
    Flujo:
    1. retrieve_context()  → busca documentos relevantes en el vector store
    2. build_prompt()      → construye el prompt con contexto + historial
    3. call_llm()          → llama al LLM y traza con DD LLM Observability
    4. post_process()      → valida y estructura la respuesta
    """

    def __init__(self):
        self.retriever = self._init_retriever()
        self.llm_client = self._init_llm_client()
        logger.info(f"FinancialAgent v{AGENT_VERSION} inicializado — modelo: {MODEL_NAME}")

    def _init_retriever(self):
        """Inicializa el vector store para RAG. Simulated para el laboratorio."""
        class _SimulatedRetriever:
            KNOWLEDGE_BASE = [
                {"id": "doc_1", "content": "El ratio deuda/ingreso óptimo es menor a 0.36 según estándares bancarios internacionales.", "score": 0.95},
                {"id": "doc_2", "content": "Un credit score superior a 720 se considera excelente y otorga acceso a las mejores tasas de interés.", "score": 0.88},
                {"id": "doc_3", "content": "La estabilidad laboral (más de 2 años en el mismo empleo) es un factor crítico para aprobación crediticia.", "score": 0.82},
                {"id": "doc_4", "content": "Diversificación de cuentas bancarias entre 3 y 5 es indicador de comportamiento financiero maduro.", "score": 0.79},
                {"id": "doc_5", "content": "Historial de pagos puntual en los últimos 24 meses es el factor de mayor peso en el scoring crediticio.", "score": 0.91},
            ]

            def search(self, query: str, top_k: int = 3) -> list[dict]:
                # En producción: llamada a Pinecone, Weaviate, pgvector, etc.
                return sorted(
                    self.KNOWLEDGE_BASE,
                    key=lambda x: x["score"],
                    reverse=True
                )[:top_k]

        return _SimulatedRetriever()

    def _init_llm_client(self):
        """Inicializa el cliente del LLM."""
        import anthropic
        return anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))

    @workflow  # DD LLM Observability — traza el flujo completo del agente
    def run(self, query: str, session_id: str, history: list[dict] = None) -> dict:
        """
        Punto de entrada principal del agente.
        
        Args:
            query: Pregunta o solicitud del usuario
            session_id: ID de sesión para trazabilidad multi-turno
            history: Historial de conversación previo
            
        Returns:
            dict con response, sources y metadata
        """
        start_time = time.time()
        history = history or []

        # Anotar metadata de la sesión en el span de LLMObs
        LLMObs.annotate(
            tags={
                "session.id": session_id,
                "agent.version": AGENT_VERSION,
                "query.length": len(query),
            }
        )

        # 1. Recuperar contexto relevante
        context_docs = self.retrieve_context(query)

        # 2. Construir prompt
        messages = self.build_messages(query, context_docs, history)

        # 3. Llamar al LLM
        response_text, token_usage = self.call_llm(messages)

        # 4. Post-procesar
        result = self.post_process(response_text, context_docs, token_usage)

        # Métricas Prometheus
        latency = time.time() - start_time
        AGENT_REQUEST_LATENCY.labels(
            agent_version=AGENT_VERSION,
            env=os.getenv("DD_ENV", "development"),
        ).observe(latency)

        AGENT_REQUESTS_TOTAL.labels(
            agent_version=AGENT_VERSION,
            status="success",
            env=os.getenv("DD_ENV", "development"),
        ).inc()

        LLM_TOKEN_USAGE.labels(
            model=MODEL_NAME,
            token_type="input",
            env=os.getenv("DD_ENV", "development"),
        ).inc(token_usage.get("input_tokens", 0))

        LLM_TOKEN_USAGE.labels(
            model=MODEL_NAME,
            token_type="output",
            env=os.getenv("DD_ENV", "development"),
        ).inc(token_usage.get("output_tokens", 0))

        logger.info(
            f"Agent run completado: session_id={session_id} "
            f"latency={latency:.2f}s tokens={token_usage}"
        )

        return result

    @task  # DD LLM Observability — traza el paso de recuperación
    def retrieve_context(self, query: str) -> list[dict]:
        """Recupera documentos relevantes del vector store."""
        retrieval_start = time.time()

        docs = self.retriever.search(query, top_k=3)

        retrieval_latency = time.time() - retrieval_start

        # Métricas Prometheus de retrieval
        RETRIEVAL_LATENCY.labels(
            env=os.getenv("DD_ENV", "development"),
        ).observe(retrieval_latency)

        RETRIEVAL_DOCS_RETRIEVED.labels(
            env=os.getenv("DD_ENV", "development"),
        ).observe(len(docs))

        # Anotar en el span de LLMObs
        LLMObs.annotate(
            input_data={"query": query},
            output_data={"retrieved_docs": len(docs), "top_score": docs[0]["score"] if docs else 0},
        )

        logger.info(f"Retrieval completado: {len(docs)} documentos recuperados")
        return docs

    def build_messages(self, query: str, context: list[dict], history: list[dict]) -> list[dict]:
        """Construye el array de mensajes para el LLM."""
        context_text = "\n".join([
            f"[Fuente {i+1}]: {doc['content']}"
            for i, doc in enumerate(context)
        ])

        system_prompt = f"""Eres un asistente experto en análisis de riesgo crediticio y finanzas personales.
Responde en español, de forma clara, precisa y profesional.
Basa tu análisis en el contexto proporcionado. Si la información no está en el contexto, indícalo.

CONTEXTO RELEVANTE:
{context_text}

Versión del agente: {AGENT_VERSION}
"""
        messages = []

        # Incluir historial de conversación
        for turn in history[-6:]:  # últimos 3 turnos (6 mensajes)
            messages.append({"role": turn["role"], "content": turn["content"]})

        messages.append({"role": "user", "content": query})

        return [{"role": "system", "content": system_prompt}] + messages

    @llm(
        model_name=MODEL_NAME,
        model_provider=MODEL_PROVIDER,
        name="financial_agent_llm_call",
    )  # DD LLM Observability — traza la llamada al LLM con tokens y latencia
    def call_llm(self, messages: list[dict]) -> tuple[str, dict]:
        """Realiza la llamada al LLM y registra usage de tokens."""
        system_message = next((m for m in messages if m["role"] == "system"), None)
        user_messages = [m for m in messages if m["role"] != "system"]

        # Anotar input en el span de LLMObs
        LLMObs.annotate(
            input_data=messages,
        )

        response = self.llm_client.messages.create(
            model=MODEL_NAME,
            max_tokens=1024,
            system=system_message["content"] if system_message else "",
            messages=user_messages,
        )

        response_text = response.content[0].text
        token_usage = {
            "input_tokens": response.usage.input_tokens,
            "output_tokens": response.usage.output_tokens,
        }

        # Anotar output y token usage en el span de LLMObs
        LLMObs.annotate(
            output_data=response_text,
            metrics={
                "input_tokens": token_usage["input_tokens"],
                "output_tokens": token_usage["output_tokens"],
                "total_tokens": token_usage["input_tokens"] + token_usage["output_tokens"],
            },
        )

        return response_text, token_usage

    @task
    def post_process(self, response: str, sources: list[dict], token_usage: dict) -> dict:
        """Estructura la respuesta final del agente."""
        return {
            "response": response,
            "sources": [
                {"id": doc["id"], "relevance_score": doc["score"]}
                for doc in sources
            ],
            "metadata": {
                "agent_version": AGENT_VERSION,
                "model": MODEL_NAME,
                "token_usage": token_usage,
            },
        }
