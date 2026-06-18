# 🚀 MLOps Lab — GitHub Actions + Servicios Locales + Datadog

> **Curso:** DevOps & Deployment | **Stack:** Python local · GitHub Actions (gratuito) · Datadog · ngrok

---

## ¿Por qué esta arquitectura?

Sin Kubernetes, sin Docker, y sin trial de Roadie disponible, **GitHub Actions** es la pieza de orquestación: es gratuito (2,000 minutos/mes en repos privados, ilimitado en públicos), no requiere instalación, y ya conoces el repositorio.

El reto técnico es que **GitHub Actions corre en la nube** y tus servicios corren **en tu PC**. La solución es **ngrok**: expone tu `localhost` con una URL pública que el workflow puede alcanzar.

```
Tu PC                              GitHub (cloud)                  Datadog (cloud)
│                                   │                                │
├── model-service :8000            │                                │
├── agent-service :8002            │                                │
│         │                        │                                │
│         └── ngrok ───────────────┼──► workflow_dispatch           │
│             (URL pública)        │    (tú pegas la URL)           │
│                                   │         │                      │
│                                   │         ├── smoke test ────────┤
│                                   │         └── quality gate ──────┤
│                                   │              (consulta métricas)
```

---

## Setup rápido

```bash
# 1. Clonar
git clone https://github.com/<tu-usuario>/mlops-lab.git
cd mlops-lab

# 2. Entorno virtual
python -m venv venv
venv\Scripts\activate

# 3. Dependencias
pip install -r requirements-base.txt
pip install -r model-service/requirements.txt
pip install -r agent-service/requirements.txt

# 4. Configurar .env
copy .env.example .env
# Editar con DD_API_KEY, DD_APP_KEY, ANTHROPIC_API_KEY

# 5. Iniciar los servicios
python start_lab.py
```

### Configurar GitHub Secrets

En tu repositorio en GitHub: **Settings → Secrets and variables → Actions → New repository secret**

| Secret | Valor |
|--------|-------|
| `DD_API_KEY` | Tu Datadog API Key |
| `DD_APP_KEY` | Tu Datadog Application Key |

### Exponer tus servicios con ngrok

```bash
# Terminal aparte — uno por servicio que quieras validar
ngrok http 8000   # para model-service
ngrok http 8002   # para agent-service
```

### Disparar un deploy

1. Ir a tu repositorio en GitHub → pestaña **Actions**
2. Seleccionar el workflow **CD — model-service (validación remota)**
3. Clic en **Run workflow**
4. Pegar la URL de ngrok en `service_url`
5. Ejecutar y observar el resultado en tiempo real

---

## URLs del laboratorio

| Servicio | URL |
|---------|-----|
| model-service API | http://localhost:8000 |
| model-service docs | http://localhost:8000/docs |
| agent-service API | http://localhost:8002 |
| agent-service docs | http://localhost:8002/docs |
| GitHub Actions | https://github.com/\<tu-usuario\>/mlops-lab/actions |
| Datadog | https://app.datadoghq.com |
