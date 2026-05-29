# CHANGELOG v4.40 — Skills con acceso real a herramientas + webfetch mejorado

## Error corregido: Skills detectados no ejecutaban correctamente el pipeline

**Síntoma**: Al pedir "descarga en formato wiki de moinmoin con el skill
web2moinmoin la pagina de la url=...":
```
[SKILL:web2moinmoin] → 225 bytes (texto diciendo lo que HARIA)
[REFLECT] → webfetch(url, format=markdown) → ERROR: no soporta format
[REFLECT] → webfetch(url) → 403 Forbidden (User-Agent bloqueado)
[RESPOND] → "No se puede completar: URL bloqueada"
```

**Causa raíz**: El SKILL action (tipo `type: skill`) llamaba al LLM mediante
`_call_llm()` que es una llamada de texto simple SIN acceso a herramientas.
El LLM generaba texto descriptivo ("usaría webfetch para descargar...") pero
NO podía ejecutar realmente webfetch, write_file, etc.

Adicionalmente, `webfetch()` tenía dos problemas:
1. User-Agent por defecto `miopencode/4.18` → bloqueado por sitios como Red Hat (403)
2. No soportaba el parámetro `format=markdown` que el skill web2moinmoin requiere

## Solución

### 1. SKILL action: auto-descarga URL antes de llamar al LLM (agent.py)

Cuando un skill action se ejecuta y la tarea contiene una URL, el agente ahora:

1. **Descarga el contenido ANTES** de llamar al LLM, usando `webfetch(url, format='markdown')`
2. **Construye un prompt completo** con:
   - Body del skill (instrucciones detalladas)
   - Contenido descargado (texto real de la página)
   - Tarea del usuario
3. **Llama al LLM** con todo el contexto: instrucciones + contenido real
4. El LLM produce directamente el resultado transformado

Esto replica el comportamiento de OpenCode: el skill recibe el contenido real
y puede transformarlo siguiendo todas sus reglas de formato.

Además, al forzar la skill action se marca `plan_obj['done'] = True` para que
el bucle termine después de ejecutar el skill, evitando que REFLECT genere
acciones incorrectas (como web-loader o webfetch duplicados).

### 2. webfetch mejorado (default_tools.py)

| Cambio | Antes | Ahora |
|--------|-------|-------|
| User-Agent | `miopencode/4.18` (bloqueable) | Chrome 124 (`Mozilla/5.0 ...`) |
| Formato | No soportado | `format='markdown'/'text'` extrae texto limpio del HTML |
| Headers HTTP | Solo User-Agent | User-Agent + Accept + Accept-Language |
| HTML cleanup | No | `_html_to_text()` extrae contenido ignorando scripts, nav, etc. |

### 3. HTML-to-text extractor (default_tools.py)

Nueva función `_html_to_text(html)` que usa `HTMLParser` de la stdlib para
extraer texto legible del HTML, ignorando scripts, estilos, navegación, etc.
Similar a la función homónima en `stager.py`.

## Archivos modificados

| Archivo | Cambio |
|---------|--------|
| `miopencode/agent/agent.py` | SKILL action descarga URL antes de LLM call |
| `miopencode/agent/agent.py` | `plan_obj['done'] = True` al forzar skill |
| `miopencode/core/default_tools.py` | webfetch: User-Agent Chrome, formato, headers |
| `miopencode/core/default_tools.py` | Nueva: `_html_to_text()` |
| `miopencode/core/default_tools.py` | Añadido `import re` |
| `miopencode/__init__.py` | Bump a `4.40.0` |
