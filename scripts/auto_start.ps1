# auto_start.ps1 - 노트북을 켜면 텔레그램 오토 브리지를 띄운다
#
#   로그온하면 작업 스케줄러가 이 파일을 부른다 (register_tasks.ps1 의 Logon 작업).
#   화면에 창이 뜨지 않고, 나온 말은 logs\telegram.log 에 쌓인다.
#
#   손으로 켤 때  : powershell -ExecutionPolicy Bypass -File scripts\auto_start.ps1
#   돌고 있나 보기: Get-Content logs\telegram.log -Tail 20
#   끄기          : powershell -ExecutionPolicy Bypass -File scripts\auto_stop.ps1
#
# 브리지는 한 번에 하나만 돈다 (telegram_bridge.py 의 single_instance).
# 두 개가 돌면 텔레그램 메시지를 서로 뺏어가서 소재가 샌다.

param([int]$Quiet = 180)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$py = Join-Path $root 'scripts\.venv\Scripts\python.exe'
if (-not (Test-Path $py)) {
  $py = (Get-Command python -ErrorAction SilentlyContinue).Source
}
if (-not $py) { Write-Output 'python 을 찾을 수 없습니다.'; exit 1 }

$logdir = Join-Path $root 'logs'
if (-not (Test-Path $logdir)) { New-Item -ItemType Directory -Path $logdir | Out-Null }
$log = Join-Path $logdir 'telegram.log'
$errlog = Join-Path $logdir 'telegram.err.log'

# 이미 돌고 있으면 두 번 켜지 않는다
$lock = Join-Path $root 'data\telegram.lock'
if (Test-Path $lock) {
  $old = (Get-Content $lock -Raw).Trim()
  if ($old -match '^\d+$') {
    if (Get-Process -Id ([int]$old) -ErrorAction SilentlyContinue) {
      Write-Output ('이미 돌고 있습니다 (pid ' + $old + '). 그대로 둡니다.')
      exit 0
    }
  }
}

# 지난번 기록은 .1 로 밀어두고 새로 쓴다 (한 세대만 남긴다)
foreach ($f in @($log, $errlog)) {
  if (Test-Path $f) { Move-Item $f ($f + '.1') -Force }
}

$pyargs = @('-u', (Join-Path $root 'scripts\telegram_bridge.py'), '--오토', '--대기', "$Quiet")
$proc = Start-Process -FilePath $py -ArgumentList $pyargs -WorkingDirectory $root `
        -NoNewWindow -PassThru -RedirectStandardOutput $log -RedirectStandardError $errlog
Write-Output ((Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + '  오토 브리지 시작 (pid ' + $proc.Id + ')')
$proc.WaitForExit()
