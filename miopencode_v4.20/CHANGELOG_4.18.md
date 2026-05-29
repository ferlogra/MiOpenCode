# CHANGELOG v4.18.0 — Ejecución Multi-Etapa con Ficheros Temporales

## Novedades

### 1. Motor de Etapas (Stager)

Nuevo módulo `miopencode/core/stager.py` que implementa un orquestador
multi-etapa con persistencia en ficheros temporales.

**Flujo de ejecución:**
1. El LLM descompone la tarea del usuario en etapas secuenciales (2-5).
2. Cada etapa se ejecuta secuencialmente:
   - Lee contexto acumulado de ficheros temporales de etapas anteriores.
   - Ejecuta la etapa (llamada LLM con contexto enfocado).
   - Guarda resultado en fichero temporal para etapas posteriores.
3. Síntesis final con todo el contexto acumulado.

**Beneficio clave:** Tareas largas (ej: descargar URL + transformar a
MoinMoin) se dividen en fragmentos manejables. Cada etapa opera con
contexto enfocado, y los resultados parciales se preservan en ficheros
temporales persistentes.

### 2. Nuevo comando `/staged`

```
/staged descarga https://ejemplo.com y conviertelo a formato wiki moinmoin
```

Activa automáticamente el modo multi-etapa. El agente:
- Etapa 1: Descarga el HTML
- Etapa 2: Extrae el contenido relevante
- Etapa 3: Convierte al formato solicitado

### 3. Herramientas de etapa (stage tools)

Registradas en el ToolRegistry para uso por skills y LLM:

- `stage_save(name, content)` — Guarda contenido en fichero temporal
- `stage_read(name, stage_number)` — Lee contenido de fichero temporal
- `stage_list()` — Lista etapas completadas
- `stage_status()` — Estado completo de la sesión

### 4. Nuevos comandos

- `/staged <prompt>` — Ejecuta en modo multi-etapa con ficheros temporales
- `/stage-status` — Muestra estado de la sesión de etapas
- `/stage-reset` — Reinicia la sesión de etapas

### 5. Detección automática de tareas multi-etapa

`Agent.run_staged()` detecta cuándo una tarea se beneficia del
modo etapas (URL + transformación) y activa el Stager automáticamente.
Tareas simples siguen usando el flujo clásico PLAN → EXECUTE → REFLECT.

## Problema resuelto

**v4.17:** Con modelos de contexto limitado (ej: gpt-3.5-turbo, 16K tokens),
descargar una URL grande y transformarla saturaba el contexto. El HTML crudo
(~500KB / 125K+ tokens) se devolvía sin procesar porque no cabía en la
ventana de contexto junto con las instrucciones de transformación.

**v4.18 (version final):**

1. **Auto-detección en `run()`**: Al detectar URL + palabra clave de
   transformación (formato, wiki, moinmoin, convertir, etc.), `Agent.run()`
   delega automáticamente a `run_staged()` sin necesidad de `/staged`.

2. **Extracción de HTML por código**: La función `_html_to_text()` usa el
   parser HTML de la stdlib para extraer texto legible. Reduce ~500KB de HTML
   a ~5-10KB de texto plano. Se ejecuta automáticamente cuando `save_stage_result()`
   detecta contenido HTML.

3. **Referencias a ficheros temp en lugar de contenido**: El contexto acumulado
   entre etapas NO incluye el contenido completo de etapas anteriores. En su
   lugar, lista los ficheros disponibles y su tamaño, permitiendo que la etapa
   actual lea bajo demanda via `stage_read(stage_number=N)`.

4. **Ciclo completo PLAN→EXECUTE→REFLECT por etapa**: Cada etapa ejecuta
   `agent.run()` con su prompt enfocado, heredando el ciclo completo de
   planificación, ejecución de tools y reflexión. El historial de mensajes
   se restaura entre etapas para evitar acumulación.

**Flujo final para web → MoinMoin:**

```
Prompt: "descarga en formato wiki de moinmoin la url=https://..."
  │
  ▼ Agent.run() detecta URL + transform → run_staged()
  │
  ▼ Stager.generate_plan() → LLM descompone en etapas
  │
  ▼ Stage 1 (role=web): agent.run() descarga HTML via webfetch
  │   → stager.save_stage_result() detecta HTML
  │   → _html_to_text() extrae texto (500KB → 5KB)
  │   → Guarda texto extraído en stage_0001_*.txt
  │
  ▼ Stage 2 (role=default): agent.run() lee stage_0001 via stage_read
  │   → Extrae/convierte contenido a MoinMoin
  │   → Guarda resultado en stage_0002_*.txt
  │
  ▼ Stage 3 (role=default): agent.run() lee stage_0002
  │   → Síntesis final y formateo
  │
  ▼ Devuelve resultado final en formato MoinMoin
```

## Ficheros modificados

- `miopencode/__init__.py` — versión 4.18.0
- `miopencode/agent/agent.py` — nuevo método `run_staged()`, importa Stager
- `miopencode/cli/main.py` — comandos `/staged`, `/stage-status`, `/stage-reset`;
  registro de tools stage_*
- `miopencode/core/default_tools.py` — nuevas tools stage_save/read/list/status
- `CHANGELOG_4.18.md` — este fichero

## Ficheros nuevos

- `miopencode/core/stager.py` — Motor de etapas: StagePlan, Stage, Stager
