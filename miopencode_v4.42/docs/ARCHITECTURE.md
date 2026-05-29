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

**NO implementa streaming.** Todas las peticiones son bloqueantes:

```python
# miopencode/agent/backends.py — método chat()
resp = urlopen(req, timeout=120)       # bloqueante: espera la respuesta completa
raw = resp.read().decode('utf-8')       # lee TODO en memoria de una vez
return json.loads(raw)                  # devuelve el JSON completo
```

El LLM genera la respuesta entera y vuelve completa al usuario.
No hay soporte para:
- Chunks SSE (`data: ...`)
- Iteración parcial de tokens
- Cancelación de generación a mitad
- Tiempo real (cada carácter según se genera)

### Diagrama de flujo

```
Usuario (CLI/REPL)
    │
    ▼
miopencode/cli/main.py
    │  llama a app.agent._call_llm()
    ▼
miopencode/agent/agent.py
    │  _call_llm(scope, prompt)
    │    → construye messages[]
    │    → llama self.backend.chat(messages, model, options)
    ▼
miopencode/agent/backends.py
    │  OpenAICompatibleBackend.chat()
    │    → POST {base_url}/chat/completions
    │    → payload: {model, messages, max_tokens, temperature, ...}
    │    → headers: Authorization: Bearer <api_key>
    ▼
API del proveedor (OpenRouter, OpenAI, etc.)
    │
    ▼  (respuesta JSON completa)
Vuelve a agent.py → extrae content() del JSON → devuelve texto
```

### Archivo clave

| Fichero | Líneas | Propósito |
|---------|--------|-----------|
| `miopencode/agent/backends.py` | 1-74 | Clase `OpenAICompatibleBackend` con `chat()`, `list_models()`, `_headers()`, `_api_key()` |
| `miopencode/agent/agent.py` | 291-298 | `_call_llm()` que invoca `self.backend.chat()` |
| `miopencode/agent/agent.py` | 277-278 | `list_models()` que delega en `self.backend.list_models()` |
