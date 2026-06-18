# docs/LAB-GUIDE.md — Laboratorios con GitHub Actions

## Lab 1 — Primer "deploy" validado desde GitHub Actions (30 min)

### Paso 1.1 — Levantar los servicios localmente
```bash
python start_lab.py
```

### Paso 1.2 — Exponer model-service con ngrok
```bash
# En una terminal nueva
ngrok http 8000
```
Copiar la URL que aparece, por ejemplo: `https://a1b2c3d4.ngrok-free.app`

### Paso 1.3 — Generar tráfico de fondo
```bash
# En otra terminal — deja esto corriendo durante el workflow
python scripts/generate_traffic.py --service model --duration 180
```

> **Por qué este paso es necesario:** el Quality Gate consulta métricas reales de Datadog (latencia, error rate). Sin tráfico, no hay métricas que consultar y el gate pasaría trivialmente. Este script simula usuarios reales mientras GitHub Actions observa.

### Paso 1.4 — Disparar el workflow
1. GitHub → tu repo → **Actions** → **CD — model-service (validación remota)**
2. **Run workflow**
3. `service_url`: pegar la URL de ngrok
4. `observation_minutes`: `2` (reducido para el lab)
5. **Run workflow**

### Verificación
Observa los tres jobs ejecutándose: `smoke-test` → `quality-gate`. Si todo pasa, revisa en Datadog → Events que aparezcan los eventos de inicio y resultado.

---

## Lab 2 — Simular data drift (25 min)

### Paso 2.1 — Tráfico normal
```bash
python scripts/generate_traffic.py --service model --duration 60
```

### Paso 2.2 — Tráfico con drift
Editar temporalmente `scripts/generate_traffic.py`, en `NORMAL_FEATURES`, cambiar:
```python
NORMAL_FEATURES = {
    "income": 4500000, "debt_ratio": 0.02, "credit_score": 480,
    "employment_years": 0.1, "num_accounts": 15,
}
```
```bash
python scripts/generate_traffic.py --service model --duration 60
```

### Paso 2.3 — Observar en Datadog
**Datadog → Metrics Explorer** → buscar `model.data_drift.detected`. Debe mostrar un pico durante la ventana del paso 2.2.

Revertir el cambio en `generate_traffic.py` antes de continuar.

---

## Lab 3 — Quality Gate y rollback manual (35 min)

### Paso 3.1 — Introducir una regresión
Editar `model-service/app/model.py`, en `_SimulatedModel.predict_proba`, agregar al inicio:
```python
import time
time.sleep(2.0)  # Regresión intencional
```

### Paso 3.2 — Commit y reiniciar el servicio
```bash
git add .
git commit -m "perf: regresion intencional para el lab"
git push origin main
```
Reiniciar `start_lab.py` (Ctrl+C y volver a ejecutar) para que tome el código nuevo.

### Paso 3.3 — Generar tráfico y disparar el workflow
```bash
python scripts/generate_traffic.py --service model --duration 180
```
Disparar `CD — model-service (validación remota)` con `max_latency_p99_ms: 500`.

### Resultado esperado
El job `quality-gate` debe **fallar** — la latencia P99 superará los 500ms. El workflow imprime instrucciones de rollback manual en los logs (paso "Instrucciones de rollback").

### Paso 3.4 — Revertir
```bash
git revert HEAD
git push origin main
```
Reiniciar el servicio local.

> **Nota pedagógica:** en producción real con Kubernetes, el rollback sería automático (`helm rollback`). Aquí, sin esa infraestructura, el workflow detecta el problema pero **tú ejecutas el rollback manualmente** — el punto de aprendizaje es el mismo: el Quality Gate protege producción independientemente de qué mecanismo ejecute el rollback.

---

## Lab 4 — Agente IA con canary simulado (25 min)

### Paso 4.1 — Exponer agent-service
```bash
ngrok http 8002
```

### Paso 4.2 — Generar tráfico conversacional
```bash
python scripts/generate_traffic.py --service agent --duration 180
```

### Paso 4.3 — Disparar el workflow
GitHub Actions → **CD — agent-service (validación remota)** → pegar la URL de ngrok de 8002.

### Paso 4.4 — Revisar el trace waterfall
Datadog → **LLM Observability** → app `devops-ai-agent`. Revisar los spans anidados: `workflow → retrieve_context → call_llm → post_process`.

---

## Lab 5 — SLO en Datadog (15 min)

1. Datadog → **SLOs** → **New SLO**
2. Tipo: Metric Based
3. Numerator: `sum:trace.fastapi.request{service:model-service,http.status_code:2xx}.as_count()`
4. Denominator: `sum:trace.fastapi.request{service:model-service}.as_count()`
5. Target: 99% en 7 días

---

## Diferencias clave vs. la versión con Backstage/Roadie

| Aspecto | Con Backstage/Roadie | Con GitHub Actions |
|---------|----------------------|---------------------|
| Disparo del deploy | Formulario visual en el portal | `workflow_dispatch` en la pestaña Actions |
| Rollback al fallar Quality Gate | Automático (`helm rollback`) | Manual (`git revert` + reiniciar) |
| Tráfico durante observación | Tráfico real de producción | Generado con `generate_traffic.py` |
| Software Catalog | Sí, visual | No — el README hace ese rol |
| Costo | Trial limitado o pago | Gratuito |
