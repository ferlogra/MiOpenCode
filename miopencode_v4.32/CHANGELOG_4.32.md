# CHANGELOG v4.32 — Correcciones: stage_save + Stager ignora skills

## Error 1: `stage_save()` missing 1 required positional argument: 'name'

**Síntoma**: Al ejecutar tareas multi-etapa, la etapa 1 fallaba con:
```
[INFO] [Agent:run] Paso 1: TOOL ERROR - stage_save: stage_save() missing
1 required positional argument: 'name' (funcion)
```

**Causa raíz**: En v4.31 se introdujo `tool_args.pop('name', None)` en el bucle de
ejecución de tools (`agent.py:573`) para evitar que el parámetro `name` que el LLM
generaba en `args` colisionara con el parámetro posicional `name` de
`ToolRegistry.call(self, name, **kwargs)`.

El `pop()` era **ciego**: eliminaba `name` de TODAS las tools, pero
`stage_save(name, content)` lo usa como parámetro legítimo.

**Solución**: Se renombró el parámetro `name` → `tool_name` en
`ToolRegistry.call(self, tool_name, **kwargs)`, eliminando el conflicto de raíz.
Ya no es necesario el `pop()` en agent.py, y `stage_save` recibe `name` correctamente.

**Archivos**:
- `miopencode/core/tool_registry.py` — `call(self, tool_name, ...)`
- `miopencode/agent/agent.py` — elimina `tool_args.pop('name', None)`

## Error 2: Stager ignoraba el skill web2moinmoin

**Síntoma**: Al pedir "descarga en formato wiki de moinmoin **con el skill
web2moinmoin** la pagina de la url=...":
```
[INFO] [Agent:run] Skill detectado: web2moinmoin (7%) - inyectando contexto
[INFO] [Agent:run] Auto-detectada tarea multi-etapa (URL + transformacion). Usando run_staged()
```

El skill se detectaba pero inmediatamente el Stager tomaba el control con un plan
genérico (descargar→extraer→convertir), ignorando las 239 líneas de instrucciones
detalladas del skill y produciendo basura (35 bytes, luego "Contenido convertido a
formato MoinMoin." literal).

**Causa raíz**: La auto-detección multi-etapa en `agent.run()` (v4.18) se disparaba
incluso cuando ya se había detectado un skill. El Stager sobre-escribía el contexto
del skill con su plan genérico.

**Solución**: En `agent.run()`, si ya se detectó un skill (`_skill_name is not None`),
NO delegar al Stager. El skill ya contiene instrucciones completas (incluyendo
webfetch y conversión). El flujo normal plan→execute→reflect las ejecuta correctamente.

Como seguridad adicional, en `stager.run()` si el prompt contiene `SKILL:`, se pasa
el prompt completo a TODAS las etapas (no truncado), para que las instrucciones
del skill estén disponibles aunque el Stager se use.

**Archivos**:
- `miopencode/agent/agent.py` — condición `_skill_name is None` antes de Stager
- `miopencode/core/stager.py` — pasa prompt completo si contiene `SKILL:`

## Lista completa de cambios

| Archivo | Cambio |
|---------|--------|
| `miopencode/core/tool_registry.py` | `call(self, tool_name, ...)` renombra `name→tool_name` |
| `miopencode/agent/agent.py` | Elimina `tool_args.pop('name', None)` |
| `miopencode/agent/agent.py` | Añade `_skill_name is None` en condición de Stager |
| `miopencode/core/stager.py` | Pasa prompt completo si contiene `SKILL:` |
| `miopencode/__init__.py` | Bump a `4.32.0` |
