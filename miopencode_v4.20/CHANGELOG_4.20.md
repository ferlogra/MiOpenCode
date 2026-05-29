# CHANGELOG v4.20.0 — Trazabilidad Mejorada y Skill Routing Inteligente

## Novedades

### 1. Origen de razonamiento en todos los logs INFO

Cada mensaje `log('info', ...)` ahora indica entre paréntesis su origen:

- `(interno)` — lógica interna del agente/stager (PLAN, REFLECT, decisiones de orquestación)
- `(funcion)` — ejecución de herramientas (webfetch, stage_read, file I/O, limpieza)
- `(externo: nombre)` — ejecución de un skill (web-loader, custom skills)

**Ejemplos:**
```
[Agent:run] PLAN - Generando plan de acciones (rol=web, skills=2) (interno)
[Agent:run] Paso 1: TOOL - webfetch (url=https://...) (funcion)
[Agent:run] Paso 1: SKILL - web-loader (URL: https://...) (externo: web-loader)
[Stager:run] Plan generado con 3 etapas (interno)
[Stager:run] Etapa 1 completada -> [OUTPUT] ... (funcion)
```

### 2. Prefijo `[Clase:metodo]` en todos los logs INFO

Cada `log('info', ...)` incluye ahora la clase y método exacto que lo emite:

| Prefijo | Clase/Módulo | Método |
|---------|-------------|--------|
| `[Agent:run]` | `Agent` | `run()` |
| `[Agent:run_staged]` | `Agent` | `run_staged()` |
| `[Stager:run]` | `Stager` | `run()` |
| `[Stager:cleanup_stale_stages]` | `Stager` | `cleanup_stale_stages()` |
| `[Stager:save_stage_result]` | `Stager` | `save_stage_result()` |
| `[main:run_role]` | `main` | `_run_role()` |
| `[main:newsession]` | `main` | `_newsession()` |
| `[main:restoressession]` | `main` | `_restoressession()` |
| `[main]` | `main` | `main()` |

Ficheros afectados: `agent.py`, `stager.py`, `main.py`.

### 3. Skill Routing Inteligente en `run_staged()`

Antes de descomponer una tarea en etapas, `Agent.run_staged()` consulta el sistema de scoring de skills:

1. Evalúa todos los skills disponibles contra la tarea del usuario usando `combined_score()`
2. Si algún skill supera el **80% de confianza**, se ejecuta directamente sin pasar por stage decomposition
3. Log: `[Agent:run_staged] Skill de alta confianza (95%): nombre - descripción (externo: nombre)`
4. Si falla (error LLM o salida vacía), cae gracefulmente al flujo de etapas normal

**Beneficio:** Tareas con skills especializados (ej: web-loader para descargas, system-loader para FS) se ejecutan directo sin el overhead de planificar etapas.

## Ficheros modificados respecto a v4.18

- `miopencode/__init__.py` — versión 4.20.0
- `miopencode/agent/agent.py` — origin annotations, prefijos `[Agent:*]`, skill routing en `run_staged()`
- `miopencode/core/stager.py` — origin annotations, prefijos `[Stager:*]`
- `miopencode/cli/main.py` — origin annotations, prefijos `[main:*]`
- `CHANGELOG_4.20.md` — este fichero