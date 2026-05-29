# Changelog miopencode v4.14.0

## Añadido
- Tool `webfetch` nativo (requests si existe; fallback urllib) para descargar HTML/texto.
- Skill `web-loader` para descargar HTML real usando `webfetch`.
- Tool `systemfetch` nativo para listar/leer/stat de ficheros y carpetas.

## Seguridad/operación
- Antes de grabar ficheros en la carpeta de trabajo (cwd), `write_file` solicita autorización.
- Si se crean ficheros temporales (`write_file temp=true`), tras la interacción se pide confirmación para borrarlos.