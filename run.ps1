$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $projectRoot
if (Get-Command py -ErrorAction SilentlyContinue) {
  & py -3 app.py
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
  & python app.py
} else {
  throw "Python 3.11+ is required."
}

