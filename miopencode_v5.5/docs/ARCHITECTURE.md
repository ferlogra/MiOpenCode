# Arquitectura de miopencode v4.42

## Comunicación con modelos LLM

### Librerías utilizadas

miopencode **NO usa librerías externas** para la comunicación con modelos.
Todo el tráfico HTTP se realiza con la **stdlib de Python** exclusivamente.

| Componente | Librería | Módulo |
|------------|----------|--------|
| Cliente HTTP (peticiones API) | `urllib.request` (stdlib) | `miopencode/agent/backends.py` |
| Serialización JSON | `json` (stdlib) | `miopencode/agent/backends.py` |
| Variables de entorno (API keys) | `os.environ` (stdlib) | `miopencode/agent/backends.py` |

**No se usan**: `requests`, `httpx`, `aiohttp`, `openai`, `anthropic-sdk`, ni ningún
otro cliente HTTP o SDK externo.

### Endpoint API

Todas las llamadas se hacen contra un endpoint compatible con la API de OpenAI:

```
POST {base_url}/chat/completions
```

El `base_url` se configura en `opencode.json`:

```json
{
  "defaults": {
    "backend": "openrouter",
    "model": "minimax/minimax-m2.5:free"
  },
  "backends": {
    "openrouter": {
      "type": "openai_compatible",
      "base_url": "https://openrouter.ai/api/v1",
      "api_key_env": "OPENROUTER_API_KEY"
    }
  }
}
```

### Streaming

**v5.0: Streaming SSE implementado.** Cuando se proporciona el callable
`write_fn`, `chat()` activa streaming SSE:

```python
# miopencode/agent/backends.py — método chat() con write_fn
payload['stream'] = True
resp = urlopen(req, timeout=120)
for chunk in resp:                            # lee por fragmentos SSE
    if chunk.has_delta:
        write_fn(content_delta)                # imprime en tiempo real
    acumula contenido
return respuesta_completa                     # devuelve dict compatible
```

El streaming se activa automáticamente en:
- **SKILL actions**: cuando el LLM genera la conversión del skill
- **RESPOND actions**: cuando el LLM da la respuesta final
- **No se activa** en PLAN, REFLECT, ORCHESTRATOR (generan JSON interno)

#### write_fn callback chain

```
main.py (REPL/one-shot)
  └─ agent.run(prompt, write_fn=sys.stdout.write)
       ├─ SKILL action: _call_llm('SKILL:...', ..., write_fn=write_fn)
       │    └─ backend.chat(messages, model, options, write_fn=write_fn)
       │         └─ _chat_stream(resp, model, write_fn)
       │              └─ write_fn(content_delta)  ← por cada chunk SSE
       └─ RESPOND: _call_llm('RESPOND', ..., write_fn=write_fn)
```

### Diagrama de flujo (modo streaming)

```
Usuario (CLI/REPL)
    │
    ▼
miopencode/cli/main.py
    │  crea write_fn(lambda c: sys.stdout.write(c); flush())
    │  llama app.agent.run(prompt, write_fn=write_fn)
    ▼
miopencode/agent/agent.py
    │  SKILL action: _call_llm('SKILL:...', ..., write_fn=write_fn)
    │    → construye messages[] + prompt
    │    → llama self.backend.chat(messages, model, options, write_fn)
    ▼
miopencode/agent/backends.py
    │  chat() detecta write_fn → payload['stream'] = True
    │  POST {base_url}/chat/completions  (con stream:true)
    ▼
API del proveedor (OpenRouter, OpenAI, etc.)
    │
    ▼  (SSE chunks: data: {"delta":{"content":"..."}})
Chat() parsea SSE en _chat_stream()
    │  extrae content_delta de cada chunk
    │  llama write_fn(content_delta) → se imprime en consola
    │  acumula full_content
    ▼
Devuelve dict completo {choices: [{message: {content: full_content}}]}
    │
    ▼
agent.py: content(resp) extrae texto → se añade al historial
    │  El usuario YA VIO la respuesta durante el streaming
    │  Solo se añade un newline final
    ▼
REPL muestra prompt otra vez
```

### Fichas de Razonamiento (v5.5)

**v5.5: Captura y visualización de "reasoning tokens".** Algunos modelos
(DeepSeek-R1, QwQ, OpenAI o1/o3) envian tokens de razonamiento separados
de la respuesta final, en campos `delta.reasoning_content` o `delta.reasoning`.

#### Funcionamiento

`chat()` acepta ahora un segundo callable opcional `reasoning_fn`:

```python
chat(messages, model, options, write_fn=..., reasoning_fn=...)
```

En `_chat_stream()`, el razonamiento se extrae y se envia a `reasoning_fn`,
pero **NO se acumula en `full_content`**:

```python
# Contenido normal → write_fn
content_piece = delta.get('content', '')
if content_piece:
    full_content += content_piece
    write_fn(content_piece)

# Razonamiento → reasoning_fn (NO va a full_content)
reasoning_piece = (delta.get('reasoning_content') or delta.get('reasoning') or '')
if reasoning_piece and reasoning_fn:
    reasoning_fn(reasoning_piece)
```

Esto asegura que el resto del código (content(), historial, etc.) solo reciba
la respuesta final, no el proceso de razonamiento.

#### reasoning_fn callback chain

```
main.py (REPL/one-shot)
  └─ agent.run(prompt, write_fn=print, reasoning_fn=verde)
       ├─ SKILL: _call_llm('SKILL:...', ..., reasoning_fn=verde)
       │    └─ backend.chat(..., reasoning_fn=verde)
       │         └─ _chat_stream(..., reasoning_fn=verde)
       │              ├─ write_fn("respuesta")    ← texto normal
       │              └─ reasoning_fn("pienso...") ← verde en consola
       └─ RESPOND: _call_llm('RESPOND', ..., reasoning_fn=verde)
```

#### Modelos soportados

| Modelo | Campo SSE | Campo en respuesta |
|--------|-----------|-------------------|
| DeepSeek-R1 | `delta.reasoning_content` | `message.reasoning_content` |
| DeepSeek Reasoner | `delta.reasoning_content` | `message.reasoning_content` |
| QwQ (Qwen) | `delta.reasoning_content` | `message.reasoning_content` |
| OpenAI o1/o3 | `delta.reasoning` | `message.reasoning` |

#### Salida en consola

En `main.py`, `reasoning_fn` usa ANSI escape codes para color verde:

```python
_DARK_GREEN = '\033[32m'
_RESET = '\033[0m'

def _reasoning_fn(chunk):
    sys.stdout.write(_DARK_GREEN + chunk + _RESET)
    sys.stdout.flush()
```

### Archivo clave

| Fichero | Líneas | Propósito |
|---------|--------|-----------|
| `miopencode/agent/backends.py` | 1-175+ | `chat()` con streaming SSE + reasoning_fn, `_chat_stream()` |
| `miopencode/agent/agent.py` | ~291-301 | `_call_llm()` con write_fn y reasoning_fn |
| `miopencode/agent/agent.py` | ~419-... | `run()` con write_fn y reasoning_fn |
| `miopencode/cli/main.py` | ~896-925 | REPL con write_fn + reasoning_fn (verde ANSI) |
