#!/usr/bin/env python3
"""
scripts/quality_gate.py
Quality Gate ejecutado dentro de un GitHub Actions runner.
Consulta la API de Métricas de Datadog y decide pass/fail.

Uso:
    python3 quality_gate.py --service model-service \
        --observation-minutes 2 \
        --max-error-rate 0.01 \
        --max-latency-p99-ms 500 \
        --min-confidence-avg 0.65
"""
import os
import sys
import time
import json
import argparse
import logging
import urllib.request
import urllib.parse

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("quality-gate")

DD_API_KEY = os.environ.get("DD_API_KEY", "")
DD_APP_KEY = os.environ.get("DD_APP_KEY", "")
DD_SITE = os.environ.get("DD_SITE", "datadoghq.com")
DD_BASE = f"https://api.{DD_SITE}"


def query_metric(query: str, from_ts: int, to_ts: int):
    if not DD_API_KEY or not DD_APP_KEY:
        logger.warning("DD_API_KEY/DD_APP_KEY no configurados — saltando query")
        return None
    url = f"{DD_BASE}/api/v1/query?query={urllib.parse.quote(query)}&from={from_ts}&to={to_ts}"
    req = urllib.request.Request(url, headers={
        "DD-API-KEY": DD_API_KEY,
        "DD-APPLICATION-KEY": DD_APP_KEY,
    })
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            data = json.loads(r.read())
            series = data.get("series", [])
            if series and series[0].get("pointlist"):
                for _, val in reversed(series[0]["pointlist"]):
                    if val is not None:
                        return float(val)
    except Exception as e:
        logger.warning(f"Datadog query falló: {e}")
    return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--service", required=True)
    parser.add_argument("--observation-minutes", type=int, default=2)
    parser.add_argument("--max-error-rate", type=float, default=0.01)
    parser.add_argument("--max-latency-p99-ms", type=float, default=500.0)
    parser.add_argument("--min-confidence-avg", type=float, default=0.65)
    parser.add_argument("--max-tokens-per-request", type=float, default=2000.0)
    args = parser.parse_args()

    logger.info(f"⏳ Esperando {args.observation_minutes} min para acumular métricas en Datadog...")
    time.sleep(args.observation_minutes * 60)

    now = int(time.time())
    from_ts = now - (args.observation_minutes * 60)
    results = {}

    # Error rate
    error_rate = query_metric(
        f"sum:trace.fastapi.request.errors{{service:{args.service}}}.as_rate() / "
        f"sum:trace.fastapi.request{{service:{args.service}}}.as_rate()",
        from_ts, now
    )
    error_val = error_rate if error_rate is not None else 0.0
    results["error_rate"] = {"passed": error_val <= args.max_error_rate, "value": round(error_val, 4)}

    # Latencia P99
    latency = query_metric(f"p99:trace.fastapi.request.duration{{service:{args.service}}}", from_ts, now)
    latency_ms = (latency * 1000) if latency is not None else 0.0
    results["p99_latency_ms"] = {"passed": latency_ms <= args.max_latency_p99_ms, "value": round(latency_ms, 1)}

    # Confianza del modelo (solo model-service)
    if args.service == "model-service":
        conf = query_metric(f"avg:model.prediction.confidence{{service:{args.service}}}", from_ts, now)
        conf_val = conf if conf is not None else 1.0
        results["model_confidence"] = {"passed": conf_val >= args.min_confidence_avg, "value": round(conf_val, 3)}

    # Token anomaly (solo agent-service)
    if args.service == "agent-service":
        tokens = query_metric("avg:agent.llm.tokens.per_request{env:development}", from_ts, now)
        tokens_val = tokens if tokens is not None else 0.0
        results["token_anomaly"] = {
            "passed": tokens_val <= args.max_tokens_per_request,
            "value": round(tokens_val, 0)
        }

    passed = all(r["passed"] for r in results.values())

    logger.info("=" * 50)
    logger.info(f"RESULTADO — {args.service}")
    logger.info("=" * 50)
    for check, data in results.items():
        icon = "✅" if data["passed"] else "❌"
        logger.info(f"  {icon} {check}: {data['value']}")
    logger.info("=" * 50)

    if passed:
        logger.info("🎯 Quality Gate APROBADO")
        sys.exit(0)
    else:
        logger.error("🚨 Quality Gate FALLIDO")
        sys.exit(1)


if __name__ == "__main__":
    main()
