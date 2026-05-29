# CHANGELOG v4.25.0 — Skill Routing por Coincidencia Semántica + Control de Usuario

## Novedades

### 1. Skill Matching Ponderado con Palabras Exactas

Reemplazada la intersección simple de palabras y el matching por
substring por un sistema de scoring ponderado con palabras exactas:

| Tipo | Puntos | Ejemplo |
|------|--------|---------|
| Palabra en **nombre** del skill | +3 | "moinmoin" → "web2moinmoin" |
| Palabra en **descripción** del skill | +1 | "formato" → descripción |

Características:
- **Matching por palabra exacta** (no substring): "wiki" NO coincide
  con "wikipedia", evitando falsos positivos
- **División semántica del nombre del skill**: "web2moinmoin" →
  ["web", "moinmoin"]; "download-from-wikipedia" → ["download",
  "from", "wikipedia"]
- **Normalización de acentos** vía `unicodedata`: "página" →
  "pagina", "páginas" → "paginas"
- **División de tokens de URL**: la URL del usuario se divide por
  `/`, `=`, `.`, `-` para extraer palabras significativas

### 2. Sugerencia de Comando en Lugar de Auto-Ejecución

Cuando `run()` detecta un skill existente, ya NO ejecuta el skill
automáticamente. En su lugar, muestra un mensaje al usuario:

```
[SKILL] Skill recomendado para esta tarea: 'web2moinmoin'
Descripcion: Convierte contenido de páginas web al formato de marcado MoinMoin.
Coincidencia: 33%

Ejecuta: /skill web2moinmoin descarga en formato wiki de moinmoin ...
```

El usuario conserva el control y decide si ejecuta el comando sugerido.

### 3. Nuevo Comando `/skill`

```
/skill <nombre> <prompt>
```

Carga el skill por nombre, inyecta sus instrucciones al LLM vía
`_call_llm_fresh()` y devuelve el resultado. Ejemplo:

```
/skill web2moinmoin descarga en formato wiki de moinmoin la pagina de la url=...
```

### 4. Separación de Concerns

| Punto de entrada | Responsabilidad |
|-----------------|-----------------|
| `Agent.run()` | Detección de skills + sugerencia |
| `Agent.run_staged()` | Ejecución multi-etapa (sin matching) |
| `/skill` comando | Ejecución directa de skill por nombre |

Esto elimina posibles bucles donde detectar un skill llevaba a sugerir
un comando que a su vez volvía a detectar el mismo skill.

## Comportamiento

Antes (v4.20):
1. `run()` detecta URL + transformación → `run_staged()`
2. `run_staged()` detecta skill por substring matching → elige
   `download-from-wikipedia` (falso positivo por "wiki" en "wikipedia")
3. Auto-ejecuta el skill sin preguntar al usuario

Ahora (v4.25):
1. `run()` detecta skill por palabras exactas → encuentra
   `web2moinmoin` (gana 5-3 sobre download-from-wikipedia)
2. Muestra sugerencia: "Ejecuta: /skill web2moinmoin ..."
3. El usuario ejecuta `/skill` manualmente si lo desea

## Ficheros modificados respecto a v4.20

- `miopencode/__init__.py` — versión 4.25.0
- `miopencode/agent/agent.py` — nuevo `_find_matching_skill()` con
  scoring ponderado y matching por palabras exactas; `run()` detecta
  y sugiere skills; `run_staged()` sin matching
- `miopencode/cli/main.py` — nuevo comando `/skill`; import `load_body`
- `CHANGELOG_4.25.md` — este fichero
