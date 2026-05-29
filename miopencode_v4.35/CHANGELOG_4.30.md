# CHANGELOG v4.30 — Auto-ejecucion de skills con herramientas reales

## Cambios respecto a v4.25

### Agent (agent.py)

**Skill detection en `run()` — ahora inyecta contexto + herramientas**

Anteriormente (v4.25): `run()` detectaba el skill y sugeria `/skill web2moinmoin ...`.

Inicialmente (v4.30-alpha): `run()` detectaba el skill y llamaba `_call_llm_fresh()` que NO tiene herramientas (no puede ejecutar `webfetch`, `stage_*`, etc.). El LLM solo devolvia texto teorico.

Ahora (v4.30):
1. `_find_matching_skill()` detecta el skill por nombre/palabras clave.
2. `load_body()` carga el cuerpo completo del skill.
3. El `user_prompt` se **envuelve** con `"SKILL: <nombre>\n\n<body>\n\nTAREA DEL USUARIO\n<prompt>"`.
4. NO se retorna temprano — el flujo **continua** al codigo existente:
   - URL+transform detection → `run_staged()` (etapas con herramientas)
   - O bien plan→execute→reflect normal con herramientas
5. El LLM dentro de cada etapa o accion tiene acceso total a: `webfetch`, `stage_save`, `stage_read`, etc.

**Nuevo metodo `_validate_skill_output(output, skill_name)`**

Se llama en cada return point de `run()`:
- Salida vacia → `[ERROR] Skill <nombre> no produjo resultado`
- Salida que empieza con `[ERROR` o `ERROR` → se retorna tal cual
- Sin skill activo (`skill_name=None`) → pasa inalterado

**Prompt de instrucciones al LLM**

El prompt envuelto incluye:
- "Si NO puedes completar la tarea, responde exactamente: `[ERROR] No se puede completar: <razon>`"
- "Usa las herramientas disponibles para completar la tarea."

### main.py

**`_run_skill()` ahora usa `agent.run()` con herramientas**

Anteriormente usaba `_call_llm_fresh()` que no tiene acceso a herramientas como `webfetch`. Cambiado para que construya el mismo prompt envuelto con SKILL+cuerpo+TAREA y llame a `agent.run()` con `_running_stage=True` (para evitar re-deteccion recursiva del skill). En `finally` restaura `_running_stage=False`.

## Comportamiento esperado

1. Usuario escribe prompt con URL + peticion de conversion a formato wiki.
2. `run()` detecta `web2moinmoin` → inyecta cuerpo del skill en el prompt.
3. URL+transform detection → `run_staged()` → descarga HTML via `webfetch`, extrae texto, convierte a MoinMoin.
4. Resultado final devuelto al usuario.
5. `/skill web2moinmoin <prompt>` tambien funciona con herramientas.

### Mensajes de consola

Todos los mensajes visibles (`log('info', ...`) y cadenas de retorno al usuario estan en castellano.
