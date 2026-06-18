#!/usr/bin/env python3
"""
start_lab.py — Inicio rápido del laboratorio MLOps (SIN Docker)
Ejecutar: python start_lab.py

Levanta en orden:
  1. Servidor webhook del Scaffolder
  2. model-service con ddtrace
  3. agent-service con ddtrace
  4. Verifica que todo responde
  5. Imprime el resumen de URLs

Toda la observabilidad vive en Datadog (cloud) — no requiere
Prometheus, Grafana ni Docker.
"""
import os
import subprocess
import sys
import time
import threading
import urllib.request
import json

# ── Cargar .env ───────────────────────────────────────────────────────────────
def load_env(path=".env"):
    if not os.path.exists(path):
        print(f"❌  No se encontró {path}. Copiar .env.example como .env y completarlo.")
        sys.exit(1)
    with open(path) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, _, val = line.partition("=")
                os.environ.setdefault(key.strip(), val.strip())

load_env()

# ── Verificar dependencias ────────────────────────────────────────────────────
def check_command(cmd, name, args=None):
    try:
        subprocess.run([cmd] + (args or ["--version"]),
                        capture_output=True, check=True)
        print(f"  ✅ {name}")
        return True
    except (subprocess.CalledProcessError, FileNotFoundError):
        print(f"  ❌ {name} no encontrado")
        return False

print("\n🔍 Verificando dependencias...")
ok = all([
    check_command("python", "Python"),
    check_command("ddtrace-run", "ddtrace-run (pip install ddtrace)", ["--version"]),
])
if not ok:
    print("\n⚠️  Instalar las dependencias faltantes antes de continuar.")
    print("    pip install ddtrace")
    sys.exit(1)

if not os.getenv("DD_API_KEY"):
    print("\n⚠️  DD_API_KEY no está configurado en .env")
    print("    El Quality Gate y las métricas no funcionarán sin esto.")
    print("    Obtenerlo en: https://app.datadoghq.com/organization-settings/api-keys")

# ── Función para iniciar un servicio en un thread ─────────────────────────────
procs = []

def stream_logs(proc, name):
    for line in proc.stdout:
        print(f"[{name}] {line}", end="")

# ── Iniciar webhook ───────────────────────────────────────────────────────────
print("\n🔗 Iniciando Scaffolder Webhook en :9000...")
proc_webhook = subprocess.Popen(
    [sys.executable, "scaffolder/webhook_server.py"],
    env={**os.environ},
    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
)
procs.append(proc_webhook)
threading.Thread(target=stream_logs, args=(proc_webhook, "webhook"), daemon=True).start()
time.sleep(2)

# ── Iniciar model-service ─────────────────────────────────────────────────────
print("\n🤖 Iniciando model-service en :8000...")
model_env = {
    **os.environ,
    "DD_SERVICE": "model-service",
    "DD_ENV": os.getenv("DD_ENV", "development"),
    "MODEL_VERSION": os.getenv("MODEL_VERSION", "1.0.0"),
}
proc_model = subprocess.Popen(
    ["ddtrace-run", "uvicorn", "app.main:app",
     "--host", "0.0.0.0", "--port", "8000", "--reload"],
    cwd="model-service", env=model_env,
    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
)
procs.append(proc_model)
threading.Thread(target=stream_logs, args=(proc_model, "model-service"), daemon=True).start()
time.sleep(3)

# ── Iniciar agent-service ─────────────────────────────────────────────────────
print("\n🧠 Iniciando agent-service en :8002...")
agent_env = {
    **os.environ,
    "DD_SERVICE": "agent-service",
    "DD_ENV": os.getenv("DD_ENV", "development"),
    "DD_LLMOBS_ENABLED": "true",
    "DD_LLMOBS_ML_APP": "devops-ai-agent",
    "AGENT_VERSION": os.getenv("AGENT_VERSION", "1.0.0"),
}
proc_agent = subprocess.Popen(
    ["ddtrace-run", "uvicorn", "app.main:app",
     "--host", "0.0.0.0", "--port", "8002", "--reload"],
    cwd="agent-service", env=agent_env,
    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
)
procs.append(proc_agent)
threading.Thread(target=stream_logs, args=(proc_agent, "agent-service"), daemon=True).start()
time.sleep(4)

# ── Verificar servicios ───────────────────────────────────────────────────────
print("\n🔍 Verificando servicios...")

def check_url(url, name):
    try:
        with urllib.request.urlopen(url, timeout=5) as r:
            data = json.loads(r.read())
            print(f"  ✅ {name}: {data.get('status', 'ok')}")
            return True
    except Exception as e:
        print(f"  ⚠️  {name}: {e}")
        return False

check_url("http://localhost:8000/health", "model-service")
check_url("http://localhost:8002/health", "agent-service")
check_url("http://localhost:9000/health", "scaffolder-webhook")

# ── Resumen de URLs ───────────────────────────────────────────────────────────
print("""
╔═══════════════════════════════════════════════════════════╗
║          MLOps Lab — Stack local iniciado (sin Docker)    ║
╠═══════════════════════════════════════════════════════════╣
║  model-service API    → http://localhost:8000             ║
║  model-service docs   → http://localhost:8000/docs        ║
║                                                           ║
║  agent-service API    → http://localhost:8002             ║
║  agent-service docs   → http://localhost:8002/docs        ║
║                                                           ║
║  Scaffolder webhook   → http://localhost:9000             ║
║  Webhook stats        → http://localhost:9000/stats       ║
║                                                           ║
║  Datadog (toda la observabilidad)                        ║
║                        → https://app.datadoghq.com        ║
║  Roadie (Backstage)   → https://<tu-org>.roadie.so        ║
╠═══════════════════════════════════════════════════════════╣
║  Próximo paso: exponer el webhook con ngrok               ║
║    ngrok http 9000                                        ║
║    → copiar URL en Roadie Administration → Proxy          ║
╚═══════════════════════════════════════════════════════════╝
""")

print("Presiona Ctrl+C para detener todos los servicios...\n")

try:
    while True:
        time.sleep(1)
        for proc in procs:
            if proc.poll() is not None:
                print(f"\n⚠️  Un servicio terminó inesperadamente (código {proc.returncode})")
except KeyboardInterrupt:
    print("\n🛑 Deteniendo servicios...")
    for proc in procs:
        proc.terminate()
    print("✅  Stack detenido correctamente.")
