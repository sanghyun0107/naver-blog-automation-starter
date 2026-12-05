# auto_stop.ps1 - 텔레그램 오토 브리지를 끈다
#
#   powershell -ExecutionPolicy Bypass -File scripts\auto_stop.ps1
#
# 로그온할 때 다시 켜지는 것까지 막으려면 작업도 끈다:
#   Disable-ScheduledTask -TaskName NaverBlog-Telegram-Auto
# 다시 켜기:
#   Enable-ScheduledTask -TaskName NaverBlog-Telegram-Auto

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$lock = Join-Path $root 'data\telegram.lock'

$killed = 0
if (Test-Path $lock) {
  $old = (Get-Content $lock -Raw).Trim()
  if ($old -match '^\d+$') {
    $p = Get-Process -Id ([int]$old) -ErrorAction SilentlyContinue
    if ($p) { Stop-Process -Id ([int]$old) -Force; $killed = 1; Write-Output ('껐습니다 (pid ' + $old + ')') }
  }
  Remove-Item $lock -Force -ErrorAction SilentlyContinue
}
if (-not $killed) { Write-Output '돌고 있는 브리지가 없습니다.' }
