# register_tasks.ps1 - 자동 루프를 Windows 작업 스케줄러에 등록
#
#   로그온 시  텔레그램 브리지 (소재를 말로 던지면 받아 쌓는다)
#   밤 23:30  성과 측정기   naver_stats.py
#   새벽 00:30 말투 학습기   humanize_diff.py --all
#   일 20:00  주간 분석 알림 (사람이 브리핑을 읽고 승인)
#
# 사용:  powershell -ExecutionPolicy Bypass -File scripts\register_tasks.ps1
#        powershell -ExecutionPolicy Bypass -File scripts\register_tasks.ps1 -Remove
#
# 참고: 컴퓨터가 켜져 있어야 돈다. 노트북을 24시간 켜두거나,
#       Tailscale + Orca 같은 원격 접속으로 폰에서 직접 시켜도 된다 (사용법.md 참고).

param([switch]$Remove)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$py = Join-Path $root 'scripts\.venv\Scripts\python.exe'
if (-not (Test-Path $py)) {
  $py = (Get-Command python -ErrorAction SilentlyContinue).Source
}
if (-not $py) { Write-Output 'python 을 찾을 수 없습니다.'; exit 1 }

$jobs = @(
  @{ Name = 'NaverBlog-Stats-2330';      Kind = 'Daily';  Time = '23:30'; Args = 'scripts\naver_stats.py --headless' },
  @{ Name = 'NaverBlog-Humanize-0030';   Kind = 'Daily';  Time = '00:30'; Args = 'scripts\humanize_diff.py --all' },
  @{ Name = 'NaverBlog-Weekly-Sun2000';  Kind = 'Weekly'; Time = '20:00'; Args = 'scripts\weekly_brief.py' },
  @{ Name = 'NaverBlog-KeepAlive-2h';    Kind = 'Repeat'; Time = '';      Args = 'scripts\naver_keepalive.py --quiet' },
  @{ Name = 'NaverBlog-ClaudeAlive-6h';  Kind = 'Repeat6'; Time = '';     Args = 'scripts\claude_keepalive.py --조용히' },
  @{ Name = 'NaverBlog-Telegram-Auto';   Kind = 'Logon';  Time = '';      Args = 'scripts\auto_start.ps1'; Shell = 'powershell' }
)

if ($Remove) {
  foreach ($j in $jobs) {
    if (Get-ScheduledTask -TaskName $j.Name -ErrorAction SilentlyContinue) {
      Unregister-ScheduledTask -TaskName $j.Name -Confirm:$false
      Write-Output ('[삭제] ' + $j.Name)
    }
  }
  exit 0
}

Write-Output ''
Write-Output ('python : ' + $py)
Write-Output ('작업 폴더 : ' + $root)
Write-Output ''

foreach ($j in $jobs) {
  if ($j.Shell -eq 'powershell') {
    $exe = 'powershell.exe'
    $arg = '-ExecutionPolicy Bypass -WindowStyle Hidden -NonInteractive -File "' + (Join-Path $root $j.Args) + '"'
  } else {
    $exe = $py
    $arg = $j.Args
  }
  $action = New-ScheduledTaskAction -Execute $exe -Argument $arg -WorkingDirectory $root
  if ($j.Kind -eq 'Daily') {
    $trigger = New-ScheduledTaskTrigger -Daily -At $j.Time
    $limit = New-TimeSpan -Hours 1
  } elseif ($j.Kind -eq 'Weekly') {
    $trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Sunday -At $j.Time
    $limit = New-TimeSpan -Hours 1
  } elseif ($j.Kind -eq 'Repeat') {
    # 2시간마다 네이버에 들러 로그인이 식지 않게 한다
    $trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(5) -RepetitionInterval (New-TimeSpan -Hours 2)
    $limit = New-TimeSpan -Minutes 10
  } elseif ($j.Kind -eq 'Repeat6') {
    # 2026-11-24 신설. 6시간마다 클로드 코드를 한 번 깨워 OAuth 토큰을 새로 받는다.
    # 11/17 에 풀린 걸 11/24 에야 알았다. 풀리면 그 자리에서 텔레그램으로 알린다.
    $trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(10) -RepetitionInterval (New-TimeSpan -Hours 6)
    $limit = New-TimeSpan -Minutes 10
  } else {
    # 내 계정으로만 건다. -User 없이 걸면 '모든 사용자' 라 관리자 권한을 요구한다
    $me = $env:USERDOMAIN + '\' + $env:USERNAME
    $trigger = @(
      (New-ScheduledTaskTrigger -AtLogOn -User $me),
      # 자다 깨거나 죽었을 때 스스로 돌아오게 한다. 이미 돌고 있으면 auto_start.ps1 이 그냥 빠져나간다
      (New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(3) -RepetitionInterval (New-TimeSpan -Minutes 10))
    )
    $limit = New-TimeSpan -Seconds 0   # 상시 실행 (시간 제한 없음)
  }
  $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -DontStopIfGoingOnBatteries -AllowStartIfOnBatteries -ExecutionTimeLimit $limit -RestartCount 99 -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew

  if (Get-ScheduledTask -TaskName $j.Name -ErrorAction SilentlyContinue) {
    Unregister-ScheduledTask -TaskName $j.Name -Confirm:$false
  }
  Register-ScheduledTask -TaskName $j.Name -Action $action -Trigger $trigger -Settings $settings -Description 'naver blog automation' | Out-Null
  Write-Output ('[등록] ' + $j.Name + '  ' + $j.Kind + ' ' + $j.Time + '  ' + $j.Args)
}

Write-Output ''
Write-Output '확인 : Get-ScheduledTask -TaskName NaverBlog-*'
Write-Output '해제 : powershell -ExecutionPolicy Bypass -File scripts\register_tasks.ps1 -Remove'
Write-Output '폐기 : powershell -ExecutionPolicy Bypass -File scripts\kill_switch.ps1'
Write-Output ''
