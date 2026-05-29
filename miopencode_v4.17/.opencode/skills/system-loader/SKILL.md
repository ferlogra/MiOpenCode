---
name: system-loader
description: Accede al sistema de ficheros usando la herramienta systemfetch (list/read/stat).
---

# System Loader

Este skill permite listar, leer y consultar metadata de ficheros/directorios.

## Herramienta
- Tool: `systemfetch`

## Ejemplos

Listar:
```json
{"type":"tool","name":"systemfetch","args":{"action":"list","path":".","recursive":false}}
```

Leer:
```json
{"type":"tool","name":"systemfetch","args":{"action":"read","path":"README.md"}}
```

Stat:
```json
{"type":"tool","name":"systemfetch","args":{"action":"stat","path":"README.md"}}
```
