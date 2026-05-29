# Changelog miopencode v4.10.0

## Nuevas funcionalidades

### 1. Activacion de agent_trace por CLI (`--trace-agent`)
- Nuevo flag `--trace-agent` en la linea de comandos
- Activa el logging estructurado del agente
- Incluye nivel TRACE en el logger

### 2. Volcado JSON estructurado del razonamiento
- `agent_trace.py` ahora exporta datos como JSON estructurado
- Registra: skill_selection, plan, reflect, actions
- Funcion `dump_json()` para exportar el trace

### 3. Nivel TRACE separado de INFO
- Nuevo nivel `trace` en `logger.py` (entre debug e info)
- Salida diferenciada con color celeste
- Escritura automatica a fichero de sesion

### 4. Mapeo explicito skill -> accion -> resultado
- `agent_trace.action()` registra cada skill ejecutada
- Incluye timestamp, skill, tipo de accion y resultado
- Trazabilidad completa del flujo

### 5. Evidencias ENS (que decision, cuando, por que)
- `_ens_log()` en `agent.py` registra cada decision del agente
- Formato: timestamp, decision, contexto, razon
- Visible con log level trace

### 6. Log de sesion unico con fecha y hora
- Al iniciar REPL con `--trace-agent`, se crea `session_YYYYMMDD_HHMMSS.log`
- Ubicacion: directorio por defecto (`state_dir`)
- Todas las trazas de la sesion se escriben en este fichero

### 7. Nuevos comandos
- `/newsession`: Crea una nueva sesion (cierra log actual y abre uno nuevo)
- `/restoressession <file> [available-skills]`: Restaura estado desde fichero de sesion

## Compatibilidad
- Compatible con Python 2.7 (verificacion estatica + estilo de codigo)
- Compatible con Python 3.X

## Ficheros modificados
- `miopencode/__init__.py`: version -> 4.10.0
- `miopencode/core/logger.py`: nivel trace, funciones de trace file
- `miopencode/agent_trace.py`: funciones de trace estructurado
- `miopencode/cli/main.py`: --trace-agent, /newsession, /restoressession
- `miopencode/agent/agent.py`: logging ENS, llamadas a agent_trace
