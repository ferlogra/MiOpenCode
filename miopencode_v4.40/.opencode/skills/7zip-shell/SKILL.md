---
name: 7zip-shell
description: Llamada a comando externo (7zip) mediante tool system_exec (allowlisted).
---

# 7zip-shell

Ejecuta 7zip/7z para compresión/descompresión.

## Tipo
- **Llamada a comando externo** (tool `system_exec`).

## Descubrir PATH en la instalación actual
El tool `system_exec` devuelve `resolved_path` en su salida JSON. Para verlo explícitamente:

Windows:
```json
{"type":"tool","name":"system_exec","args":{"cmd":"where","args":["7zip"]}}
```

Linux/macOS:
```json
{"type":"tool","name":"system_exec","args":{"cmd":"which","args":["7zip"]}}
```

## Ejemplo de ejecución
```json
{"type":"tool","name":"system_exec","args":{"cmd":"7zip","args":["--version"],"timeout":60}}
```

## Argumentos principales (orientativo)
- `--version` / `-v`: versión
- `--help` / `-h`: ayuda

## Seguridad
- Solo comandos allowlisted.
- No `shell=True`.
- Salida truncada a tamaño máximo.
- Logs/telemetría se mantienen en el runtime.
