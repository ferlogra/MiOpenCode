# CHANGELOG v4.35 — Fix: skill detectado no se ejecutaba como skill action

## Error corregido

**Síntoma**: Al pedir "descarga en formato wiki de moinmoin **con el skill
web2moinmoin** la pagina de la url=...", el skill se detectaba pero el resultado
era HTML crudo o basura, no la conversión a MoinMoin.

**Log de ejemplo**:
```
[INFO] [Agent:run] Skill detectado: web2moinmoin (7%) - inyectando contexto
[INFO] [Agent:run] PLAN - Generando plan de acciones (rol=web, skills=...)
...
[INFO] [Agent:run] Paso 1: SKILL  - web-loader (URL: ...)
[INFO] [Agent:run] Paso 1: SKILL OK - web-loader (123456 bytes)
```

**Causa raíz**: El skill se inyectaba como texto en `user_prompt`, pero el plan
generado por el LLM con rol='web' priorizaba `web-loader` (o `webfetch` directo),
que SOLO descarga el HTML y lo devuelve sin convertirlo. Las 239 líneas de
instrucciones detalladas del skill (reglas de sintaxis MoinMoin, formato de
tablas, listas, código, etc.) quedaban como "contexto muerto" en el prompt
pero nunca se ejecutaban activamente.

**Diferencia con OpenCode**: En OpenCode, los skills se ejecutan via
`use_skill()` que carga el body completo del skill y llama al LLM con contexto
limpio que incluye TODAS las instrucciones. El LLM ejecuta el pipeline completo
(fetch + convertir) como una unidad autocontenida.

## Solución

Dos cambios en `agent.py`:

### 1. Asegurar skill en `selected` (línea 459-463)
Cuando un skill es detectado por `_find_matching_skill()`, se añade a la lista
`selected` aunque el sistema de selección por keywords no lo haya incluido.
Esto es necesario porque la ejecución de skill actions (línea 598) filtra por
`selected`.

### 2. Forzar `type: skill` action (líneas 534-551)
Después de generar el plan, si `_skill_name` está definido (skill detectado),
se REEMPLAZA el plan completo por una única acción:
```json
{"type": "skill", "name": "web2moinmoin"}
```

Esto hace que el agente:
1. Cargue el body completo del skill via `load_body()` — 239 líneas de reglas
2. Construya un `skill_prompt` limpio con el body + la tarea del usuario
3. Llame al LLM con ese contexto, permitiéndole usar `webfetch`, `write_file`,
   etc. dentro de la ejecución del skill

El web-loader fallback (para prompts con URL pero sin skill) se mantiene,
pero ahora solo se activa cuando `_skill_name is None`.

## Archivos modificados

| Archivo | Cambio |
|---------|--------|
| `miopencode/agent/agent.py` | Añadir skill detectado a `selected` |
| `miopencode/agent/agent.py` | Forzar `type: skill` action reemplazando plan del LLM |
| `miopencode/agent/agent.py` | Web-loader fallback condicional a `_skill_name is None` |
| `miopencode/__init__.py` | Bump a `4.35.0` |
