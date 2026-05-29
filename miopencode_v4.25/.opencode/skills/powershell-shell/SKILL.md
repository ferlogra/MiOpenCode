---
name: powershell-shell
description: Llamada a comando externo (powershell) mediante tool system_exec (allowlisted).
---

# powershell-shell

Ejecuta PowerShell (Windows).

## Tipo
- **Llamada a comando externo** (tool `system_exec`).

## Descubrir PATH en la instalación actual
El tool `system_exec` devuelve `resolved_path` en su salida JSON. Para verlo explícitamente:

Windows:
```json
{"type":"tool","name":"system_exec","args":{"cmd":"where","args":["powershell"]}}
```

Linux/macOS:
```json
{"type":"tool","name":"system_exec","args":{"cmd":"which","args":["powershell"]}}
```

## Ejemplo de ejecución
```json
{"type":"tool","name":"system_exec","args":{"cmd":"powershell","args":["--version"],"timeout":60}}
```

## Argumentos principales (orientativo)
- `--version` / `-v`: versión
- `--help` / `-h`: ayuda

## Seguridad
- Solo comandos allowlisted.
- No `shell=True`.
- Salida truncada a tamaño máximo.
- Logs/telemetría se mantienen en el runtime.
