# CHANGELOG v4.31 — Tool params: correccion de llamadas LLM erroneas

## Errores detectados en v4.30

### Error 1: `ToolRegistry.call() got multiple values for argument 'name'`

```
TOOL - write_file (name=stage_0003..., content=...) (funcion)
TOOL ERROR - write_file: ToolRegistry.call() got multiple values for argument 'name'
```

**Causa**: El plan LLM contiene `{"type":"tool","name":"write_file","args":{"name":"...","content":"..."}}`.
Al hacer `tools.call('write_file', **{'name':'...', 'content':'...'})`, Python recibe `name` dos veces:
una como posicional (`'write_file'`) y otra como keyword (`'name':'...'`).

**Solucion**: En `_tools_brief()` se muestran ahora los nombres de los parametros reales de cada
funcion (via `inspect.signature`), por ejemplo `write_file(path, content, overwrite=False, temp=False)`.
Esto evita que el LLM invente nombres como `name`. Como respaldo, en el bucle de ejecucion se elimina
`name` de `args` antes de llamar a `call()`

### Error 2: `webfetch() got an unexpected keyword argument 'output'`

```
TOOL - webfetch (url=URL_del_Sitio_Web, output=stage_0002_contenido_moinmoin.txt) (funcion)
TOOL ERROR - webfetch: webfetch() got an unexpected keyword argument 'output'
```

**Causa**: El LLM no conoce los parametros reales de `webfetch(url, max_bytes, timeout, user_agent)` e
inventa `output`.

**Solucion**: La misma mejora en `_tools_brief()` — ahora el LLM ve los parametros reales de cada
tool y no necesita adivinar.

## Cambios

### agent.py
- `_tools_brief()` ahora incluye la signature completa via `inspect.signature()`:
  `- write_file(path, content, overwrite=False, temp=False) :: Escribe un fichero`
- Bucle de ejecucion: `args.pop('name', None)` antes de `tools.call()` para evitar conflicto
  con el parametro posicional de `ToolRegistry.call()`.

### tool_registry.py
- `ToolRegistry._PARAM_ALIASES`: diccionario de alias de parametros para compatibilidad.
  Actual: `write_file: name→path`.
- `call()` aplica los alias automáticamente antes de invocar la funcion.
