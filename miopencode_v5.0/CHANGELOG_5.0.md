# CHANGELOG v5.0 — Streaming SSE para respuestas del LLM

## Novedad principal

**miopencode ahora muestra las respuestas del LLM en tiempo real**
mientras se generan, en lugar de esperar a que termine la respuesta completa.

## ¿Cómo funciona?

1. `backends.chat()` ahora acepta un parámetro `write_fn` (callable).
2. Si se proporciona, añade `"stream": true` al payload de la API.
3. El backend parsea la respuesta SSE (Server-Sent Events) y llama a
   `write_fn(content_delta)` por cada fragmento de texto recibido.
4. Al final, reconstruye un dict JSON compatible con la respuesta completa
   no-streaming, para que el resto del código (content(), _add_tokens_from_resp())
   funcione sin cambios.

## Formato SSE

La API de OpenAI/OpenRouter con `stream=true` devuelve:

```
data: {"id":"...","choices":[{"delta":{"content":"Hello"}}]}

data: {"id":"...","choices":[{"delta":{"content":" world"}}]}

data: [DONE]
```

El parser acumula los deltas de contenido hasta recibir `[DONE]` o
el fin de la conexión.

## Arquitectura

### write_fn callback

El callable se encadena a través de todas las capas:

```
main.py (REPL/one-shot)
  └─ agent.run(prompt, write_fn=...)
       ├─ SKILL action: _call_llm('SKILL:...', ..., write_fn=write_fn)
       │    └─ backend.chat(messages, model, options, write_fn=write_fn)
       │         └─ _chat_stream(resp, model, write_fn)
       │              └─ write_fn(content_delta)  ← para cada chunk SSE
       └─ RESPOND: _call_llm('RESPOND', ..., write_fn=write_fn)
            └─ (mismo flujo)
```

Las llamadas internas (PLAN, REFLECT, ORCHESTRATOR) NO reciben write_fn
porque generan JSON que se consume internamente, no se muestra al usuario.

### Stager (multi-etapa)

`stager.run()` y `run_staged()` también aceptan y encadenan `write_fn`,
para que el streaming funcione también en ejecución por etapas.

## Archivos modificados

| Archivo | Cambio |
|---------|--------|
| `miopencode/__init__.py` | Bump a 5.0.0 |
| `miopencode/agent/backends.py` | `chat()` acepta `write_fn`; nuevo `_chat_stream()` para SSE |
| `miopencode/agent/agent.py` | `_call_llm()`, `_call_llm_fresh()`, `run()`, `run_staged()` aceptan `write_fn` |
| `miopencode/core/stager.py` | `run()` acepta y encadena `write_fn` |
| `miopencode/cli/main.py` | REPL y one-shot pasan `write_fn` con impresión en tiempo real |
| `CHANGELOG_5.0.md` | Nueva entrada |

## Compatibilidad

- **Backward compatible**: si no se pasa `write_fn`, el comportamiento es
  exactamente el mismo que en v4.x (llamada bloqueante).
- **Todos los modelos**: cualquier modelo compatible con la API OpenAI
  que soporte `stream=true` funcionará.
- **Sin dependencias nuevas**: sigue usando exclusivamente `urllib.request`
  de la stdlib. No se ha añadido `requests`, `httpx`, ni ningún SDK.
