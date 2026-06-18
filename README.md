# 🚀 MLOps Lab — Sin Docker ni Kubernetes

> **Curso:** DevOps & Deployment | **Stack:** Python local · Roadie (Backstage SaaS) · Datadog

---

## Arquitectura

```
Tu PC (solo necesita Python)
│
├── model-service/  → ddtrace-run uvicorn :8000  (inferencia ML)
├── agent-service/  → ddtrace-run uvicorn :8002  (agente IA RAG)
└── scaffolder/      → webhook_server.py :9000   (recibe deploys de Roadie)

ngrok → expone :9000 públicamente

Roadie (cloud, trial 30 días)
├── Software Catalog  → catalog-info.yaml del repo en GitHub
└── Scaffolder        → templates que llaman al webhook via ngrok

Datadog (cloud)
├── APM            → trazas de ambos servicios
├── ML Observability → drift del model-service
├── LLM Observability → trazas del agente IA
└── Quality Gate    → consultado por el webhook antes de aprobar el deploy
```

**No se requiere Docker ni Kubernetes.** Toda la observabilidad vive en Datadog.

---

## Setup rápido

```bash
# 1. Clonar
git clone https://github.com/<tu-org>/mlops-lab.git
cd mlops-lab

# 2. Entorno virtual
python -m venv venv
venv\Scripts\activate

# 3. Dependencias
pip install -r model-service/requirements.txt
pip install -r agent-service/requirements.txt
pip install ddtrace requests

# 4. Configurar .env
copy .env.example .env
# Editar con DD_API_KEY, DD_APP_KEY, ANTHROPIC_API_KEY

# 5. Iniciar todo
python start_lab.py

# 6. En otra terminal — exponer el webhook
ngrok http 9000
```

Ver la guía completa paso a paso en el documento Word adjunto, o `docs/ROADIE-SETUP.md` para la configuración detallada de Roadie.

---

## URLs del laboratorio

| Servicio | URL |
|---------|-----|
| model-service API | http://localhost:8000 |
| model-service docs | http://localhost:8000/docs |
| agent-service API | http://localhost:8002 |
| agent-service docs | http://localhost:8002/docs |
| Scaffolder webhook | http://localhost:9000 |
| Datadog | https://app.datadoghq.com |
| Roadie (Backstage) | https://<tu-org>.roadie.so |
