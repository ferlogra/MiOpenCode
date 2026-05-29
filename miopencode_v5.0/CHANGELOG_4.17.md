# Changelog miopencode v4.17.0

## 1) Nuevos comandos de rol en CLI
Se añaden comandos:
- `/web <texto>`: ejecuta el agente forzando `selected_override=['web-loader']`.
- `/fs <texto>`: ejecuta el agente forzando `selected_override=['system-loader']`.
- `/orquestador <texto>`: ejecuta el agente forzando `selected_override=['opencode-orchestrator']`.

**Registro en CLI**: en `miopencode/cli/main.py` se añaden los handlers `_web`, `_fs`, `_orquestador_cmd` y se registran con `commands.register()`.

## 2) loop.py v4.17
- `plan_prompt()` ahora admite `role` y `tools_brief`, manteniendo compatibilidad hacia atrás.

## 3) Ejecución segura de comandos del S.O.
Se añade el tool `system_exec` en `miopencode/core/default_tools.py`:
- Allowlist: python, pip, 7zip, go, npm, bun, bash, powershell, where, which.
- Resolución de ejecutable mediante PATH (incluye PATHEXT en Windows).
- No usa `shell=True`.
- Timeout y truncado de salida.

### Cómo registrar `system_exec`
En `build_app()` (CLI), se registra:
`tools.register('system_exec', default_tools.system_exec, 'Ejecuta comandos externos allowlisted (seguro)')`

### Cómo probar ejecución segura
1. Mostrar ruta real del ejecutable (Windows):
   `/orquestador {"type":"tool","name":"system_exec","args":{"cmd":"where","args":["python"]}}`
2. Version de Python:
   `/orquestador {"type":"tool","name":"system_exec","args":{"cmd":"python","args":["--version"]}}`

> Nota: los skills `*-shell` incluyen ejemplos de llamadas a `system_exec`.

## 4) Nuevos skills
- `system-loader`: wrapper de `systemfetch`.
- `python-shell`, `pip-shell`, `7zip-shell`, `go-shell`, `npm-shell`, `bun-shell`, `bash-shell`, `powershell-shell`.
