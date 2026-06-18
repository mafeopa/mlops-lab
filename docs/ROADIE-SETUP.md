# Configurar Roadie (Backstage SaaS) — Trial 30 días

## 1. Crear la cuenta trial

1. Ir a **https://roadie.io/free-trial/**
2. Completar el formulario — usar el email institucional del curso
3. Recibirás acceso a `https://<tu-org>.roadie.so` en ~24 horas
4. Al entrar, el portal ya tiene el Software Catalog y TechDocs preconfigurados

---

## 2. Conectar el repositorio GitHub

En Roadie: **Administration → Integrations → GitHub**

1. Hacer clic en **Add GitHub Integration**
2. Instalar la GitHub App de Roadie en tu organización
3. Seleccionar el repositorio `mlops-lab`
4. Roadie comenzará a indexar el `catalog-info.yaml` automáticamente

Verificar en: **Catalog → All** — deben aparecer los componentes:
- `model-service`
- `agent-service`
- `scaffolder-webhook`
- `mlops-lab` (System)

---

## 3. Registrar los templates del Scaffolder

En Roadie: **Create → Register Existing Component**

Registrar estos archivos uno por uno (usando la URL del repositorio en GitHub):

```
https://github.com/<tu-org>/mlops-lab/blob/main/scaffolder/templates/deploy-model/template.yaml
https://github.com/<tu-org>/mlops-lab/blob/main/scaffolder/templates/deploy-agent/template.yaml
```

Después de registrar, ir a **Create** y verificar que aparecen:
- 🚀 Deploy — ML Model Service
- 🤖 Deploy — AI Agent Service (Canary Simulado)

---

## 4. Configurar el proxy al webhook local

Roadie necesita poder llamar a tu servidor webhook local. Esto se hace en dos pasos:

### 4a. Exponer el webhook con ngrok

```bash
# Instalar ngrok: https://ngrok.com/download
# Iniciar el servidor webhook
python scaffolder/webhook_server.py

# En otra terminal, exponer con ngrok
ngrok http 9000
# Copiar la URL: https://abc123.ngrok.io
```

### 4b. Configurar el proxy en Roadie

En Roadie: **Administration → Proxy**

Agregar:
```yaml
/scaffolder-webhook:
  target: https://abc123.ngrok.io   # ← tu URL de ngrok
  changeOrigin: true
  headers:
    X-Roadie-Source: backstage
```

> **Nota para el laboratorio:** ngrok genera una URL nueva cada vez que se reinicia
> en el plan gratuito. Si el webhook se cae, actualizar la URL en el proxy de Roadie.
> En producción usarías una URL fija (tu propio servidor o un servicio cloud).

---

## 5. Agregar secretos de Datadog

En Roadie: **Administration → Secrets**

Agregar estos secretos (Roadie los inyecta de forma segura en los templates):

| Nombre | Valor |
|--------|-------|
| `DD_API_KEY` | Tu Datadog API Key |
| `DD_APP_KEY` | Tu Datadog App Key |

---

## 6. Configurar TechDocs

TechDocs genera documentación automáticamente desde los archivos `mkdocs.yml` del repositorio.

En Roadie: **Administration → TechDocs**
- Builder: `local` (para el trial)
- El contenido se genera al hacer clic en un componente → pestaña **Docs**

---

## 7. Verificar la instalación completa

### Checklist

- [ ] Portal Roadie accesible en `https://<tu-org>.roadie.so`
- [ ] GitHub conectado — repositorio `mlops-lab` indexado
- [ ] Catalog muestra: model-service, agent-service, scaffolder-webhook
- [ ] Templates registrados: Deploy Model Service, Deploy Agent Service
- [ ] Servicios Python corriendo localmente en :8000 y :8002
- [ ] Docker Compose activo: Prometheus :9090 + Grafana :3000
- [ ] Webhook server corriendo en :9000
- [ ] ngrok expone :9000 con URL actualizada en el proxy de Roadie
- [ ] Secretos DD_API_KEY y DD_APP_KEY configurados en Roadie

### Test rápido

```bash
# 1. Verificar servicios locales
curl http://localhost:8000/health
curl http://localhost:8002/health

# 2. Verificar webhook
curl http://localhost:9000/health

# 3. Verificar Prometheus scraping los servicios
curl "http://localhost:9090/api/v1/targets" | python -m json.tool | grep "model-service"
```

---

## Limitaciones del trial de Roadie

| Límite | Valor trial | Suficiente para el lab |
|--------|------------|------------------------|
| Usuarios | 15 | ✅ Sí |
| Componentes en Catalog | 100 | ✅ Sí |
| Builds del Scaffolder | Sin límite declarado | ✅ Sí |
| Duración | 30 días | ✅ Para el curso |
| TechDocs | ✅ Incluido | ✅ Sí |
| Plugins | 80+ pre-configurados | ✅ Sí |
