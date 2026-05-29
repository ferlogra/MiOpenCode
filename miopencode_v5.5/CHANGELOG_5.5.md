# CHANGELOG v5.5 — "Fichas de Razonamiento" (Reasoning Tokens)

## Novedad principal

**miopencode ahora muestra las "fichas de razonamiento" que algunos modelos
envian ANTES de la respuesta final**, escritas en color verde oscuro en la
consola.

## ¿Qué son las "fichas de razonamiento"?

Modelos como **DeepSeek-R1**, **DeepSeek Reasoner**, **QwQ** (Qwen) y
**OpenAI o1/o3** generan un bloque de "pensamiento interno" antes de
producir la respuesta final. Este bloque contiene el proceso de
razonamiento del modelo: cómo analiza el problema, qué pasos sigue,
qué alternativas considera, etc.

Estos tokens NO forman parte de la respuesta final. Son transparentes
para el resto del programa — solo se muestran al usuario en tiempo real.

## Formato SSE

Los modelos envian estos tokens en campos separados del delta:

| Modelo | Campo SSE | Ejemplo |
|--------|-----------|---------|
| DeepSeek-R1 | `delta.reasoning_content` | `data: {"choices":[{"delta":{"reasoning_content":"Paso 1: ..."}}]}` |
| DeepSeek Reasoner | `delta.reasoning_content` | mismo formato |
| QwQ (Qwen) | `delta.reasoning_content` | mismo formato |
| OpenAI o1/o3 | `delta.reasoning` | `data: {"choices":[{"delta":{"reasoning":"Step 1: ..."}}]}` |

## Arquitectura

### reasoning_fn callback

El callable se encadena a traves de todas las capas, al igual que write_fn:

```
main.py (REPL/one-shot)
  └─ agent.run(prompt, write_fn=..., reasoning_fn=...)
       └─ SKILL/RESPOND: _call_llm('...', ..., reasoning_fn=reasoning_fn)
            └─ backend.chat(messages, model, options,
                            write_fn=..., reasoning_fn=reasoning_fn)
                 └─ _chat_stream(resp, model, write_fn, reasoning_fn)
                      ├─ write_fn(content_piece)        ← texto normal
                      └─ reasoning_fn(reasoning_piece)  ← razonamiento (verde)
```

### Separación de contenido

En `_chat_stream()`:

```python
# Contenido normal → write_fn → se acumula en full_content
content_piece = delta.get('content', '')
if content_piece:
    full_content += content_piece
    write_fn(content_piece)

# Razonamiento → reasoning_fn → NO se acumula en full_content
reasoning_piece = (delta.get('reasoning_content') or delta.get('reasoning') or '')
if reasoning_piece and reasoning_fn:
    reasoning_fn(reasoning_piece)
```

### Color en consola

El `reasoning_fn` en main.py usa secuencias de escape ANSI:

```python
_DARK_GREEN = '\033[32m'
_RESET = '\033[0m'

def _reasoning_fn(chunk):
    sys.stdout.write(_DARK_GREEN + chunk + _RESET)
    sys.stdout.flush()
```

## Archivos modificados

| Archivo | Cambio |
|---------|--------|
| `miopencode/__init__.py` | Bump a 5.5.0 |
| `miopencode/agent/backends.py` | `chat()` y `_chat_stream()` aceptan `reasoning_fn` |
| `miopencode/agent/agent.py` | `_call_llm()`, `run()`, `run_staged()` aceptan `reasoning_fn` |
| `miopencode/core/stager.py` | `run()` acepta y encadena `reasoning_fn` |
| `miopencode/cli/main.py` | REPL y one-shot crean `_reasoning_fn` con color verde |
| `CHANGELOG_5.5.md` | Nueva entrada |

## Compatibilidad

- **Modelos sin razonamiento**: Si el modelo no envia `reasoning_content`
  ni `reasoning`, el callback simplemente no se llama. Sin impacto.
- **Streaming requerido**: El razonamiento solo se captura en modo streaming
  (con `write_fn`). Sin streaming no hay razonamiento.
- **Sin dependencias nuevas**: Solo ANSI escape codes (soportado en
  Windows 10+, terminales modernos, y PowerShell).
