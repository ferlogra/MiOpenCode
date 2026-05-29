# Windows 11 + PowerShell 7.5

## Descomprimir
```powershell
mkdir C:\Temp\miopencode_v48
Expand-Archive .\miopencode_v4.8.zip C:\Temp\miopencode_v48
cd C:\Temp\miopencode_v48
```

## Configurar API key
```powershell
$env:OPENROUTER_API_KEY = "TU_KEY"
```

## Ejecutar
```powershell
python -m miopencode.cli.main
```

## Depuración de configuración
- `/config`  (tabla con origen+valor de TODAS las claves)
