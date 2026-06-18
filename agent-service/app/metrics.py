# agent-service/app/metrics.py
from prometheus_client import Counter, Histogram, start_http_server

AGENT_REQUEST_LATENCY = Histogram(
    "agent_request_latency_seconds",
    "Latencia end-to-end del agente IA",
    labelnames=["agent_version", "env"],
    buckets=[0.1, 0.5, 1.0, 2.0, 5.0, 10.0, 30.0],
)

AGENT_REQUESTS_TOTAL = Counter(
    "agent_requests_total",
    "Total de requests al agente",
    labelnames=["agent_version", "status", "env"],
)

LLM_TOKEN_USAGE = Counter(
    "agent_llm_tokens_total",
    "Total de tokens consumidos por el LLM",
    labelnames=["model", "token_type", "env"],
)

RETRIEVAL_LATENCY = Histogram(
    "agent_retrieval_latency_seconds",
    "Latencia del vector search (RAG retrieval)",
    labelnames=["env"],
    buckets=[0.01, 0.05, 0.1, 0.25, 0.5, 1.0],
)

RETRIEVAL_DOCS_RETRIEVED = Histogram(
    "agent_retrieval_docs_count",
    "Número de documentos recuperados por query",
    labelnames=["env"],
    buckets=[1, 2, 3, 5, 10],
)


def start_metrics_server(port: int = 8003):
    start_http_server(port)
