# CHANGELOG v4.42 — Corrección: v4.40 rompía la estructura HTML en skills

## Error corregido

**Síntoma**: Al pedir conversión a MoinMoin con web2moinmoin, el resultado
contenía texto plano sin formato wiki (sin `= Title =`, sin `[[url|text]]`,
sin `'''bold'''`), o el LLM devolvía pseudo-MoinMoin inventado.

**Causa raíz**: v4.40 usaba `format='markdown'` en `webfetch()`, que llamaba a
`_html_to_text()`. Esta función:

| # | Problema | Consecuencia |
|---|----------|-------------|
| 1 | Destruía toda la estructura HTML (headings, enlaces, listas, código) | El LLM recibía texto plano. No podía aplicar reglas como `# → =` |
| 2 | Saltaba `<header>` (contiene título/fecha/autor) | Se perdía la metadata esencial del skill |
| 3 | No truncaba el contenido para el límite de contexto del LLM | HTML de 50-200 KB excedía el contexto de gpt-3.5-turbo |
| 4 | No guardaba el fichero `.moin` resultante | El usuario no obtenía un archivo real |

## Solución en v4.42

### 1. `agent.py`: Nueva función `_strip_html_for_llm()`

Reemplaza a `_html_to_text()`. Diferencias clave:

- **PRESERVA** la estructura HTML — solo elimina `<script>`, `<style>`, `<noscript>`, `<iframe>`, `<svg>` y comentarios
- **NO salta** `<header>`, `<nav>`, `<footer>` — el LLM decide qué ignorar siguiendo el skill
- Trunca a **40 KB** (~10K tokens) para respetar el contexto del LLM
- Añade marcador `[... CONTENIDO TRUNCADO ...]` para que el LLM sepa que falta contenido

### 2. `agent.py`: Escritura automática de fichero `.moin`

Después de la llamada LLM, si hay URL, el resultado se guarda automáticamente
en un fichero `.moin` en el directorio actual:

```
<NOMBRE_EXTRAIDO_DE_URL>.moin
```

El nombre se genera desde el slug de la URL. Si ya existe, se añade un contador.
La ruta del fichero se añade al final del output para que el usuario lo vea.

### 3. `default_tools.py`: Limpieza

- Eliminada función `_html_to_text()` (reemplazada por `_strip_html_for_llm()`)
- Eliminada función `_es_html_detect()` (ya no necesaria)
- Eliminado parámetro `format` de `webfetch()` (causaba confusión)
- El User-Agent de Chrome se mantiene (solución de v4.40 para evitar 403)

### 4. Prompt mejorado

El prompt ahora instruye explícitamente al LLM a:
- Extraer el contenido **PRINCIPAL** del HTML (ignorar navegación/menús)
- Aplicar las reglas de conversión del skill sobre el HTML directamente
- Trabajar con contenido truncado si es necesario

## Archivos modificados

| Archivo | Cambio |
|---------|--------|
| `miopencode/__init__.py` | Bump a 4.42.0 |
| `miopencode/agent/agent.py` | Nueva `_strip_html_for_llm()`, rewrite SKILL action (descarga raw HTML, truncado, escritura fichero) |
| `miopencode/core/default_tools.py` | Eliminadas `_html_to_text()`, `_es_html_detect()`, parámetro `format` |
| `CHANGELOG_4.42.md` | Nueva entrada |

## Resumen de flujo v4.42

```
Usuario: "convierte https://ejemplo.com/articulo a moinmoin"

SKILL action detecta URL
    ↓
webfetch(url) → RAW HTML (500 KB)  ← YA NO usa format='markdown'
    ↓
_strip_html_for_llm() → limpio (80 KB, preserva headings/enlaces/listas)
    ↓
Truncado a 40 KB para contexto LLM
    ↓
LLM recibe: SKILL body + HTML truncado + instrucciones
    ↓
LLM aplica reglas del skill sobre el HTML
    ↓
Resultado MoinMoin + fichero .moin guardado
```
