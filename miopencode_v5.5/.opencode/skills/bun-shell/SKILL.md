---
name: bun-shell
description: Llamada a comando externo (bun) mediante tool system_exec (allowlisted).
---

# bun-shell

Ejecuta Bun (JavaScript runtime).

## Tipo
- **Llamada a comando externo** (tool `system_exec`).

## Descubrir PATH en la instalación actual
El tool `system_exec` devuelve `resolved_path` en su salida JSON. Para verlo explícitamente:

Windows:
```json
{"type":"tool","name":"system_exec","args":{"cmd":"where","args":["bun"]}}
```

Linux/macOS:
```json
{"type":"tool","name":"system_exec","args":{"cmd":"which","args":["bun"]}}
```

## Ejemplo de ejecución
```json
{"type":"tool","name":"system_exec","args":{"cmd":"bun","args":["--version"],"timeout":60}}
```

## Argumentos principales (orientativo)
- `--version` / `-v`: versión
- `--help` / `-h`: ayuda

## Seguridad
- Solo comandos allowlisted.
- No `shell=True`.
- Salida truncada a tamaño máximo.
- Logs/telemetría se mantienen en el runtime.
