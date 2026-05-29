param([string]$Prompt = "")
if ($Prompt -ne "") { python -m miopencode.cli.main $Prompt } else { python -m miopencode.cli.main }
