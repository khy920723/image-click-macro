# exe 빌드: <본 저장소>\..\builds\dist\image-click-macro\image-click-macro.exe (산출물은 저장소 밖에 둔다)
# 처음 한 번(저장소 맨 위에서): python -m venv .venv; .\.venv\Scripts\python.exe -m pip install -r requirements.txt
#
# 매개변수(모두 생략 가능, 생략하면 본 저장소에서 돌릴 때와 같다):
#   -Venv <경로>    가상환경 폴더. 생략하면 저장소 맨 위의 .venv, 없으면 본 저장소의 .venv
#                   (git worktree 에는 .venv 가 없으므로 본 저장소 것을 쓴다)
#   -OutDir <경로>  산출물 폴더. 생략하면 본 저장소의 부모 아래 builds
#   -ShowPaths      빌드하지 않고 정한 경로만 보여 준다
param(
    [string]$Venv = '',
    [string]$OutDir = '',
    [switch]$ShowPaths
)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent          # 저장소 맨 위(worktree 면 그 worktree)

# 본 저장소: worktree 에서도 .git 공용 폴더의 부모. git 이 없거나 실패하면 저장소 맨 위로 본다.
$mainRoot = $root
try {
    $common = (& git -C $root rev-parse --path-format=absolute --git-common-dir 2>$null)
    if ($LASTEXITCODE -eq 0 -and $common) {
        $mainRoot = Split-Path ([System.IO.Path]::GetFullPath($common.Trim())) -Parent
    }
} catch { }

if (-not $Venv) {
    $Venv = Join-Path $root '.venv'
    if (-not (Test-Path (Join-Path $Venv 'Scripts'))) { $Venv = Join-Path $mainRoot '.venv' }
}
if (-not $OutDir) { $OutDir = Join-Path (Split-Path $mainRoot -Parent) 'builds' }
# 상대 경로는 이 스크립트를 부른 PowerShell 의 현재 위치를 기준으로 푼다.
$Venv = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Venv)
$out = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutDir)
$pyinstaller = Join-Path $Venv 'Scripts\pyinstaller.exe'

if ($ShowPaths) {
    Write-Host "저장소 맨 위: $root"
    Write-Host "본 저장소:   $mainRoot"
    Write-Host "가상환경:    $Venv"
    Write-Host "산출물:      $out"
    return
}
if (-not (Test-Path $pyinstaller)) { throw "pyinstaller 를 찾지 못했습니다: $pyinstaller (-Venv 로 가상환경을 주세요)" }

Set-Location $root
& $pyinstaller --noconfirm --clean --windowed --onedir --name image-click-macro `
    --collect-data sv_ttk --paths src --distpath "$out\dist" --workpath "$out\work" --specpath $out src\main.py
if ($LASTEXITCODE -ne 0) { throw "pyinstaller 가 실패했습니다(종료 코드 $LASTEXITCODE)" }
# 동영상 기능은 쓰지 않으므로 OpenCV 의 ffmpeg 라이브러리(약 40MB)를 뺀다.
Get-ChildItem "$out\dist\image-click-macro\_internal\cv2" -Filter 'opencv_videoio_ffmpeg*.dll' | Remove-Item
# sv-ttk(MIT) 고지를 배포 폴더에 함께 둔다(원문 그대로).
$license = Get-ChildItem (Join-Path $Venv 'Lib\site-packages\sv_ttk-*.dist-info\licenses\LICENSE') | Select-Object -First 1
if (-not $license) { throw "sv-ttk 라이선스 파일을 찾지 못했습니다" }
New-Item -ItemType Directory -Force "$out\dist\image-click-macro\licenses" | Out-Null
Copy-Item $license.FullName "$out\dist\image-click-macro\licenses\sv-ttk-LICENSE.txt"
Write-Host "빌드 끝: $out\dist\image-click-macro"
