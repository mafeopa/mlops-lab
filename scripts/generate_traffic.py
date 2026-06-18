#!/usr/bin/env python3
"""
scripts/generate_traffic.py
Genera tráfico sintético hacia model-service o agent-service
mientras corre el Quality Gate, para que haya métricas reales
que Datadog pueda reportar.

Ejecutar EN TU PC (en paralelo al workflow de GitHub Actions),
o como parte de start_lab.py.

Uso:
    python scripts/generate_traffic.py --service model --duration 120
    python scripts/generate_traffic.py --service agent --duration 120
"""
import argparse
import time
import json
import random
import urllib.request

NORMAL_FEATURES = {
    "income": 55000, "debt_ratio": 0.28, "credit_score": 710,
    "employment_years": 5, "num_accounts": 3,
}

AGENT_QUERIES = [
    "¿Qué credit score necesito para tasa preferencial?",
    "¿Cuál es el debt ratio máximo aceptable?",
    "¿Cuántos años de empleo se requieren?",
]


def post_json(url, payload, timeout=10):
    data = json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data,
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except Exception as e:
        print(f"  ⚠️ Error: {e}")
        return None


def generate_model_traffic(base_url, duration):
    print(f"Generando tráfico hacia {base_url}/predict durante {duration}s...")
    end = time.time() + duration
    count = 0
    while time.time() < end:
        features = {**NORMAL_FEATURES,
            "income": NORMAL_FEATURES["income"] + random.randint(-5000, 5000)}
        result = post_json(f"{base_url}/predict", {
            "customer_id": f"traffic-gen-{count}",
            "features": features,
        })
        if result:
            count += 1
            print(f"  [{count}] {result.get('label')} conf={result.get('confidence', 0):.3f}")
        time.sleep(2)
    print(f"✅ {count} requests enviados")


def generate_agent_traffic(base_url, duration):
    print(f"Generando tráfico hacia {base_url}/chat durante {duration}s...")
    end = time.time() + duration
    count = 0
    while time.time() < end:
        query = random.choice(AGENT_QUERIES)
        result = post_json(f"{base_url}/chat", {
            "session_id": f"traffic-gen-{count}",
            "query": query,
            "history": [],
        }, timeout=30)
        if result:
            count += 1
            print(f"  [{count}] tokens={result.get('metadata', {}).get('token_usage', {})}")
        time.sleep(5)
    print(f"✅ {count} requests enviados")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--service", choices=["model", "agent"], required=True)
    parser.add_argument("--url", default=None,
        help="URL base del servicio (default: localhost)")
    parser.add_argument("--duration", type=int, default=120,
        help="Duración en segundos")
    args = parser.parse_args()

    if args.service == "model":
        url = args.url or "http://localhost:8000"
        generate_model_traffic(url, args.duration)
    else:
        url = args.url or "http://localhost:8002"
        generate_agent_traffic(url, args.duration)
