param(
  [string]$ServiceName = "miopencode",
  [string]$DisplayName = "miopencode v4.8 daemon",
  [string]$PythonExe = "C:\Python312\python.exe",
  [int]$Port = 8088
)
$bin = "`"$PythonExe`" -m miopencode.cli.main daemon --host 0.0.0.0 --port $Port"
New-Service -Name $ServiceName -BinaryPathName $bin -DisplayName $DisplayName -StartupType Automatic
Start-Service -Name $ServiceName
Get-Service -Name $ServiceName
