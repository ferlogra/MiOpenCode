# Changelog miopencode v4.11.2

## Cambios
- `/models <nuevo_modelo>` ahora valida que el modelo existe en la lista de modelos disponibles antes de aplicarlo.
- `/models <nuevo_modelo>` ahora hace un probe (ping) para comprobar que el modelo es accesible y responde antes de persistirlo.

## Uso
- Listar modelos: `/models`
- Cambiar modelo (con validación+probe): `/models <nuevo_modelo>`

