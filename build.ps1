# exe 빌드: ..\builds\dist\image-click-macro\image-click-macro.exe
# 처음 한 번: python -m venv .venv; .\.venv\Scripts\python.exe -m pip install -r requirements.txt
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
& .\.venv\Scripts\pyinstaller.exe --noconfirm --clean --windowed --onedir --name image-click-macro `
    --distpath ..\builds\dist --workpath ..\builds\work --specpath ..\builds main.py
# 동영상 기능은 쓰지 않으므로 OpenCV 의 ffmpeg 라이브러리(약 40MB)를 뺀다.
Get-ChildItem ..\builds\dist\image-click-macro\_internal\cv2 -Filter 'opencv_videoio_ffmpeg*.dll' | Remove-Item
Write-Host "빌드 끝: ..\builds\dist\image-click-macro"
