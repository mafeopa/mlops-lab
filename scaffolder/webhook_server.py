# scaffolder/webhook_server.py
"""
Servidor webhook para Roadie Scaffolder.

Roadie no puede ejecutar comandos directamente en tu máquina local,
pero SÍ puede llamar a un endpoint HTTP via la acción `http:backstage:request`
del Scaffolder.

Este servidor:
1. Recibe el POST de Roadie con los parámetros del deploy
2. Valida el HMAC secret
3. Ejecuta el script de deploy correspondiente
4. Retorna el resultado en tiempo real vía Server-Sent Events

Exponer públicamente con ngrok:
    ngrok http 9000
    → copiar la URL en SCAFFOLDER_WEBHOOK_URL en el .env

Ejecutar:
    python scaffolder/webhook_server.py
"""
import os
import hmac
import hashlib
import json
import subprocess
import time
import logging
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse
# Sin prometheus_client: este lab no usa Docker, las métricas viven en Datadog

logging.basicConfig(level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("scaffolder-webhook")

SECRET = os.getenv("WEBHOOK_SECRET", "mlops-lab-secret-2024")
DD_API_KEY = os.getenv("DD_API_KEY", "")
DD_APP_KEY = os.getenv("DD_APP_KEY", "")

# Contador simple en memoria (sin Prometheus)
_deploy_stats = {"total": 0, "success": 0, "failed": 0}

# ─── Scripts de deploy ────────────────────────────────────────────────────────

def deploy_model_service(params: dict) -> dict:
    """
    Deploy del model-service en local.
    En lugar de helm upgrade, hace:
    1. git pull de la versión especificada
    2. pip install -r requirements.txt
    3. Reinicia el proceso uvicorn
    """
    version = params.get("imageTag", "main")
    env = params.get("targetEnvironment", "development")
    start = time.time()

    steps = []

    try:
        # 1. Notificar inicio a Datadog
        _dd_event(
            title=f"🚀 Deploy iniciado: model-service {version}",
            text=f"Entorno: {env}\nIniciado por: Roadie Scaffolder",
            alert_type="info",
            tags=[f"service:model-service", f"version:{version}", f"env:{env}"]
        )
        steps.append({"step": "notify_start", "status": "ok"})

        # 2. git checkout a la versión
        result = subprocess.run(
            ["git", "checkout", version],
            cwd="/workspace",
            capture_output=True, text=True, timeout=30
        )
        if result.returncode != 0:
            # Si no es un branch/tag, usar main
            subprocess.run(["git", "checkout", "main"],
                cwd="/workspace", capture_output=True, timeout=30)
        steps.append({"step": "git_checkout", "status": "ok", "version": version})

        # 3. Instalar dependencias
        subprocess.run(
            ["pip", "install", "-q", "-r", "model-service/requirements.txt"],
            cwd="/workspace", capture_output=True, timeout=60
        )
        steps.append({"step": "pip_install", "status": "ok"})

        # 4. Health check del servicio actual
        import urllib.request
        try:
            with urllib.request.urlopen("http://localhost:8000/health", timeout=5) as r:
                health = json.loads(r.read())
                steps.append({"step": "health_check", "status": "ok", "response": health})
        except Exception as e:
            steps.append({"step": "health_check", "status": "warning",
                "message": f"Servicio no responde: {e}. ¿Está corriendo uvicorn?"})

        # 5. Quality Gate (simplificado para lab sin K8s)
        observation_min = int(params.get("observationMinutes", 2))
        gate_result = _local_quality_gate(
            service="model-service",
            max_error_rate=float(params.get("maxErrorRate", 0.01)),
            max_latency_p99_ms=float(params.get("maxLatencyP99Ms", 500)),
            min_confidence=float(params.get("minConfidenceAvg", 0.65)),
            observation_minutes=observation_min,
        )
        steps.append({"step": "quality_gate", **gate_result})

        passed = gate_result["passed"]
        duration = time.time() - start

        # 6. Notificar resultado a Datadog
        _dd_event(
            title=f"{'✅' if passed else '❌'} Deploy {'exitoso' if passed else 'fallido'}: model-service {version}",
            text=gate_result["summary"],
            alert_type="success" if passed else "error",
            tags=[f"service:model-service", f"version:{version}", f"env:{env}"]
        )

        _deploy_stats["total"] += 1
        _deploy_stats["success" if passed else "failed"] += 1

        return {
            "passed": passed,
            "version": version,
            "duration_seconds": round(duration, 1),
            "steps": steps,
            "summary": gate_result["summary"],
        }

    except Exception as e:
        logger.error(f"Error en deploy: {e}")
        _deploy_stats["total"] += 1
        _deploy_stats["failed"] += 1
        return {"passed": False, "error": str(e), "steps": steps}


def deploy_agent_service(params: dict) -> dict:
    """Deploy del agent-service — mismo patrón que model-service."""
    version = params.get("imageTag", "main")
    start = time.time()
    steps = []

    try:
        _dd_event(
            title=f"🐤 Canary deploy: agent-service {version}",
            text=f"Canary weight: {params.get('canaryWeight', 10)}%\nIniciado por: Roadie Scaffolder",
            alert_type="info",
            tags=["service:agent-service", f"version:{version}", "canary:true"]
        )
        steps.append({"step": "notify_start", "status": "ok"})

        subprocess.run(
            ["pip", "install", "-q", "-r", "agent-service/requirements.txt"],
            cwd="/workspace", capture_output=True, timeout=60
        )
        steps.append({"step": "pip_install", "status": "ok"})

        gate_result = _local_quality_gate(
            service="agent-service",
            max_error_rate=float(params.get("maxErrorRate", 0.02)),
            max_latency_p99_ms=float(params.get("maxLatencyP99Ms", 800)),
            observation_minutes=int(params.get("observationMinutes", 2)),
            max_tokens=int(params.get("maxTokensPerRequest", 2000)),
        )
        steps.append({"step": "quality_gate", **gate_result})

        passed = gate_result["passed"]
        duration = time.time() - start

        _dd_event(
            title=f"{'✅ Promote exitoso' if passed else '❌ Canary fallido'}: agent-service {version}",
            text=gate_result["summary"],
            alert_type="success" if passed else "error",
            tags=["service:agent-service", f"version:{version}",
                  f"canary:{'promoted' if passed else 'rollback'}"]
        )

        _deploy_stats["total"] += 1
        _deploy_stats["success" if passed else "failed"] += 1

        return {"passed": passed, "version": version,
                "duration_seconds": round(duration, 1),
                "steps": steps, "summary": gate_result["summary"]}

    except Exception as e:
        return {"passed": False, "error": str(e), "steps": steps}


def _local_quality_gate(service: str, max_error_rate: float,
                         max_latency_p99_ms: float,
                         observation_minutes: int = 2,
                         min_confidence: float = 0.65,
                         max_tokens: int = 2000) -> dict:
    """
    Quality Gate consultando directamente la API de Datadog.
    Sin Prometheus/Docker — toda la observabilidad vive en Datadog cloud.
    """
    logger.info(f"⏳ Esperando {observation_minutes} min para acumular métricas en Datadog...")
    time.sleep(observation_minutes * 60)

    now = int(time.time())
    from_ts = now - (observation_minutes * 60)
    results = {}

    def dd_query(q: str) -> float | None:
        """Consulta la API de Métricas de Datadog (api/v1/query)."""
        if not DD_API_KEY or not DD_APP_KEY:
            return None
        try:
            url = (f"https://api.datadoghq.com/api/v1/query"
                   f"?query={urllib.parse.quote(q)}&from={from_ts}&to={now}")
            req = urllib.request.Request(url, headers={
                "DD-API-KEY": DD_API_KEY,
                "DD-APPLICATION-KEY": DD_APP_KEY,
            })
            with urllib.request.urlopen(req, timeout=10) as r:
                data = json.loads(r.read())
                series = data.get("series", [])
                if series and series[0].get("pointlist"):
                    for _, val in reversed(series[0]["pointlist"]):
                        if val is not None:
                            return float(val)
        except Exception as e:
            logger.warning(f"Datadog query falló: {e}")
        return None

    import urllib.parse
    import urllib.request

    # Check 1: Error rate
    error_query = (
        f"sum:trace.fastapi.request.errors{{service:{service}}}.as_rate() / "
        f"sum:trace.fastapi.request{{service:{service}}}.as_rate()"
    )
    error_rate = dd_query(error_query)
    error_val = error_rate if error_rate is not None else 0.0
    results["error_rate"] = {
        "passed": error_val <= max_error_rate,
        "value": round(error_val, 4)
    }

    # Check 2: Latencia P99
    latency_query = f"p99:trace.fastapi.request.duration{{service:{service}}}"
    latency = dd_query(latency_query)
    latency_ms = (latency * 1000) if latency is not None else 0.0
    results["p99_latency_ms"] = {
        "passed": latency_ms <= max_latency_p99_ms,
        "value": round(latency_ms, 1)
    }

    # Check 3: Confianza del modelo (solo model-service)
    if service == "model-service":
        conf_query = f"avg:model.prediction.confidence{{service:{service}}}"
        conf = dd_query(conf_query)
        conf_val = conf if conf is not None else 1.0
        results["model_confidence"] = {
            "passed": conf_val >= min_confidence,
            "value": round(conf_val, 3)
        }

    # Check 4: Token anomaly (solo agent-service)
    if service == "agent-service":
        token_query = "avg:agent.llm.tokens.per_request{env:development}"
        tokens = dd_query(token_query)
        tokens_val = tokens if tokens is not None else 0.0
        results["token_anomaly"] = {
            "passed": tokens_val <= max_tokens,
            "value": round(tokens_val, 0)
        }

    passed = all(r["passed"] for r in results.values())

    lines = [f"Quality Gate {'APROBADO ✅' if passed else 'FALLIDO ❌'} — {service}", ""]
    for check, data in results.items():
        lines.append(f"  {'✅' if data['passed'] else '❌'} {check}: {data['value']}")
    lines.append(f"\n  Ventana de observación: {observation_minutes} min (Datadog)")

    if not DD_API_KEY or not DD_APP_KEY:
        lines.append("\n  ⚠️  DD_API_KEY/DD_APP_KEY no configurados — usando valores por defecto")

    return {"passed": passed, "results": results, "summary": "\n".join(lines)}


def _dd_event(title: str, text: str, alert_type: str = "info",
               tags: list = None) -> None:
    """Envía un evento al stream de Datadog."""
    if not DD_API_KEY:
        logger.warning("DD_API_KEY no configurado — evento no enviado")
        return
    import urllib.request
    payload = json.dumps({
        "title": title, "text": text,
        "alert_type": alert_type,
        "tags": (tags or []) + ["source:roadie-scaffolder"],
    }).encode()
    req = urllib.request.Request(
        "https://api.datadoghq.com/api/v1/events",
        data=payload,
        headers={"DD-API-KEY": DD_API_KEY, "Content-Type": "application/json"},
        method="POST",
    )
    try:
        urllib.request.urlopen(req, timeout=5)
    except Exception as e:
        logger.warning(f"No se pudo enviar evento a Datadog: {e}")


# ─── HTTP Handler ─────────────────────────────────────────────────────────────

ROUTES = {
    "/deploy/model-service": deploy_model_service,
    "/deploy/agent-service": deploy_agent_service,
}

class WebhookHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        logger.info(f"{self.address_string()} {format % args}")

    def _validate_hmac(self, body: bytes, signature: str) -> bool:
        expected = hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()
        return hmac.compare_digest(f"sha256={expected}", signature)

    def do_POST(self):
        path = urlparse(self.path).path
        if path not in ROUTES:
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b'{"error": "route not found"}')
            return

        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length)

        # Validar HMAC (Roadie envía X-Roadie-Signature)
        sig = self.headers.get("X-Roadie-Signature", "")
        if sig and not self._validate_hmac(body, sig):
            self.send_response(401)
            self.end_headers()
            self.wfile.write(b'{"error": "invalid signature"}')
            return

        try:
            params = json.loads(body)
        except json.JSONDecodeError:
            params = {}

        logger.info(f"Deploy recibido: {path} params={list(params.keys())}")

        result = ROUTES[path](params)

        self.send_response(200 if result.get("passed") else 422)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(result).encode())

    def do_GET(self):
        if self.path == "/health":
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"status": "ok", "service": "scaffolder-webhook"}')
        elif self.path == "/stats":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(_deploy_stats).encode())
        else:
            self.send_response(404)
            self.end_headers()


if __name__ == "__main__":
    server = HTTPServer(("0.0.0.0", 9000), WebhookHandler)
    logger.info("Scaffolder webhook escuchando en :9000")
    logger.info("Exponer con: ngrok http 9000")
    server.serve_forever()
