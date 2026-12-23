# exe 빌드: <저장소>\..\builds\dist\image-click-macro\image-click-macro.exe (산출물은 저장소 밖에 둔다)
# 처음 한 번(저장소 맨 위에서): python -m venv .venv; .\.venv\Scripts\python.exe -m pip install -r requirements.txt
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent          # 저장소 맨 위
$out = Join-Path (Split-Path $root -Parent) 'builds'
Set-Location $root
& .\.venv\Scripts\pyinstaller.exe --noconfirm --clean --windowed --onedir --name image-click-macro `
    --paths src --distpath "$out\dist" --workpath "$out\work" --specpath $out src\main.py
# 동영상 기능은 쓰지 않으므로 OpenCV 의 ffmpeg 라이브러리(약 40MB)를 뺀다.
Get-ChildItem "$out\dist\image-click-macro\_internal\cv2" -Filter 'opencv_videoio_ffmpeg*.dll' | Remove-Item
Write-Host "빌드 끝: $out\dist\image-click-macro"
