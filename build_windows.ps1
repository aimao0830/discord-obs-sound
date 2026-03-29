$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $projectRoot

uv sync --group dev

uv run pyinstaller `
  --noconfirm `
  --clean `
  --windowed `
  --name "discord-obs-sound" `
  --add-data "templates;templates" `
  main.py

Write-Host ""
Write-Host "Build complete:"
Write-Host "  dist\discord-obs-sound\discord-obs-sound.exe"
Write-Host ""
Write-Host "First run will auto-create:"
Write-Host "  config.yml, rules.json, media\ (next to the exe)"
Write-Host "Please edit config.yml and fill discord_token."
