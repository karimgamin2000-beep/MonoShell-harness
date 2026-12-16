$ErrorActionPreference = "Stop"

$RepoUrl = "git+https://github.com/karimgamin2000-beep/MonoShell-harness"

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "Installing uv..." -ForegroundColor Cyan
    irm https://astral.sh/uv/install.ps1 | iex
    $env:PATH = "$env:USERPROFILE\.local\bin;$env:USERPROFILE\.cargo\bin;$env:PATH"
}

Write-Host "Installing MonoShell-harness (monoshell / msh)..." -ForegroundColor Cyan
uv tool install --force $RepoUrl

Write-Host "Done! Run 'monoshell' (or 'msh') in any project directory." -ForegroundColor Green
