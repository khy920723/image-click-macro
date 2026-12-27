# 빌드·출시

## 빌드

```powershell
# 처음 한 번(저장소 맨 위에서)
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
# exe 만들기
.\release\build.ps1
```

- **결과:** `<저장소>\..\builds\dist\image-click-macro\image-click-macro.exe`(onedir)
  - 산출물과 PyInstaller 작업 폴더·spec 파일은 저장소 밖 `..\builds\`에 둡니다.
- **git worktree에서:** 그대로 `.\release\build.ps1`을 돌리면 본 저장소의 `.venv`와 본 저장소 옆 `builds\`를 씁니다.
  - 팀끼리 산출물이 겹치지 않게 하려면 `-OutDir ..\..\..\..\builds\<팀>`처럼 따로 줍니다. 가상환경은 `-Venv <경로>`로 바꿀 수 있습니다.
  - `-ShowPaths`를 붙이면 빌드하지 않고 정한 경로만 보여 줍니다.
- **화면 테마:** sv-ttk의 테마 파일을 `--collect-data sv_ttk`로 넣고, 그 MIT 고지를 배포 폴더 `licenses\sv-ttk-LICENSE.txt`에 둡니다.
- **크기:** OpenCV의 동영상 라이브러리(`opencv_videoio_ffmpeg*.dll`)는 쓰지 않아 빌드 뒤에 지웁니다. 그래서 전체가 약 140MB입니다.
- **인코딩:** `build.ps1`은 Windows PowerShell 5.1에서 한글이 깨지지 않도록 UTF-8 BOM으로 저장합니다.

## 출시 절차

1. `src/image_click_macro/__init__.py`의 `__version__`을 올립니다. 창 제목에 이 판 번호가 나옵니다.
2. `CHANGELOG.md`의 `[미출시]`를 `vX.Y.Z — 날짜`로 바꿉니다.
3. 점검 목록을 모두 통과시킵니다(아래).
4. `.\release\build.ps1`로 빌드합니다.
5. `image-click-macro\` 폴더를 zip으로 묶습니다. 이름은 `image-click-macro-vX.Y.Z.zip`입니다.
6. 커밋하고 `main`에 올립니다.

exe와 zip은 저장소에 넣지 않습니다(`.gitignore`). 지금은 GitHub Releases에도 올리지 않습니다.

## 점검 목록

- [ ] 단위 시험 통과: `.\.venv\Scripts\python.exe -m unittest discover -s tests\unit -t .`
- [ ] exe로 실제 클릭 점검 통과(`order_ok: true`, `down == up`, `missed_marks: 0`). 아래 조합으로 봅니다.
  - [ ] 기본: `SAME=0`
  - [ ] 멈춤 이미지: `STOP_B=1` → 누름 0, 기록에 "보여서 매크로를 멈췄어요"
  - [ ] 고친 곳이 속도·누르는 방식이면 해당 `PRESET`, `FIX_A`
- [ ] 배포 폴더에 `licenses\sv-ttk-LICENSE.txt`가 있고, exe를 켜면 Windows 11 모양으로 보입니다.
- [ ] 화면을 고쳤으면, 밝게·어둡게 모두 1024×768 화면에서 본 창·대화 창이 잘리지 않는지 봅니다. `docs/design/screenshots`도 다시 찍습니다.
- [ ] `docs/planning/spec.md`, `CHANGELOG.md`가 바뀐 동작과 맞는지 봅니다.
