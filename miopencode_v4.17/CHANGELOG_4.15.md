# Changelog miopencode v4.15.0

## Corregido
- El agente detecta capacidades en código (tools) y ejecuta acciones tool.
- Si hay URL y el plan no trae acciones, fuerza web-loader para usar webfetch.

## Orquestador
- Si existe la skill `opencode-orchestrator`, genera plan inicial, revisa skills disponibles, refina el plan y ejecuta.