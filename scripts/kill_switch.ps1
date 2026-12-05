# kill_switch.ps1 - 자동화 폐기 (1겹)
#
# "자동화 폐기해줘" 한마디에 해당하는 스크립트.
#   1) 브라우저 프로필 폴더 삭제  -> 로그인 능력 무효화
#   2) 등록된 예약 작업 전부 삭제
#   3) 삭제 결과 보고
#
# 남은 2겹은 사람이 한다 (rules/안전장치.md):
#   2겹) 네이버 > 내정보 > 로그인 관리 에서 해당 세션 끊기
#   3겹) 비밀번호 변경 (모든 기기의 모든 세션 즉시 무효화)
#
# 사용:  powershell -ExecutionPolicy Bypass -File scripts\kill_switch.ps1
#        powershell -ExecutionPolicy Bypass -File scripts\kill_switch.ps1 -Force

param([switch]$Force)

$ErrorActionPreference = 'Continue'
$root = Split-Path -Parent $PSScriptRoot

# .env 에서 프로필 경로 읽기
$profileDir = ''
$envFile = Join-Path $root '.env'
if (Test-Path $envFile) {
  foreach ($line in Get-Content $envFile) {
    if ($line -match '^\s*NAVER_PROFILE_DIR\s*=\s*(.+)$') { $profileDir = $Matches[1].Trim().Trim('"').Trim("'") }
  }
}
if ([string]::IsNullOrWhiteSpace($profileDir)) {
  $profileDir = Join-Path $env:LOCALAPPDATA 'naver-blog-auto\profile'
}

Write-Output ''
Write-Output '=== 자동화 폐기 ==='
Write-Output ("프로필 경로 : " + $profileDir)

$tasks = @('NaverBlog-Stats-2330', 'NaverBlog-Humanize-0030', 'NaverBlog-Weekly-Sun2000', 'NaverBlog-Telegram-Bridge')
Write-Output ("삭제할 작업 : " + ($tasks -join ', '))
Write-Output ''

if (-not $Force) {
  $ans = Read-Host '정말 폐기합니까? 로그인 세션과 예약 작업이 사라집니다 (yes 입력)'
  if ($ans -ne 'yes') { Write-Output '취소했습니다.'; exit 0 }
}

# 1) 프로필 삭제
if (Test-Path $profileDir) {
  try {
    Remove-Item -Recurse -Force $profileDir -Confirm:$false
    Write-Output '[삭제] 브라우저 프로필 폴더 -> 로그인 능력 무효화'
  } catch {
    Write-Output ('[실패] 프로필 삭제: ' + $_.Exception.Message)
    Write-Output '       브라우저 창이 열려 있으면 닫고 다시 실행하세요.'
  }
} else {
  Write-Output '[없음] 프로필 폴더가 이미 없습니다'
}

# 2) 예약 작업 삭제
foreach ($t in $tasks) {
  $existing = Get-ScheduledTask -TaskName $t -ErrorAction SilentlyContinue
  if ($existing) {
    try {
      Unregister-ScheduledTask -TaskName $t -Confirm:$false
      Write-Output ('[삭제] 예약 작업 ' + $t)
    } catch {
      Write-Output ('[실패] 예약 작업 ' + $t + ': ' + $_.Exception.Message)
    }
  } else {
    Write-Output ('[없음] 예약 작업 ' + $t)
  }
}

Write-Output ''
Write-Output '=== 남은 2겹은 직접 하세요 ==='
Write-Output '2겹) https://nid.naver.com/user2/help/myInfoV2 > 로그인 관리 에서 세션 끊기'
Write-Output '3겹) 비밀번호 변경 - 모든 기기의 모든 세션이 즉시 무효화됩니다'
Write-Output ''
Write-Output '텔레그램 봇 자체는 남아 있습니다. 완전히 없애려면 @BotFather 에서 /deletebot 하세요.'
Write-Output '규칙 문서와 원고(rules/, vault/)는 지우지 않았습니다.'
Write-Output '그것까지 지우려면 폴더를 직접 삭제하세요.'
Write-Output ''
