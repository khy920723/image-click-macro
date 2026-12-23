# image-click-macro 저장소 규칙

- 사용자에게 보이는 글(화면 문구, 문서, 커밋 설명)은 한국어. 코드·식별자는 영어.
- 브랜치는 `main`만 쓴다. 원격 저장소는 아직 없다(로컬 git만).
- 구조: `image_click_macro\core.py`(캡처·찾기·순서·클릭), `runner.py`(감시 반복 스레드), `hotkey.py`(F8 전역 단축키), `config.py`(설정 저장), `gui.py`(tkinter 화면). 진입점 `main.py`.
- 빌드는 `build.ps1`(PyInstaller onedir, ffmpeg dll 제외). 결과는 저장소 밖 `..\builds\dist\`.
- 고친 뒤에는 `tools\e2e_check.py`로 실제 클릭 점검을 돌려 `order_ok: true`, `down == up`, `missed_marks: 0`을 확인한다. 이 점검은 진짜 마우스를 몇 초 움직인다.
- 사용자 결정(2026-12-23): Python + OpenCV, 일치 기준 기본 90%·이미지마다 조절, 보이는 것을 왼쪽 위부터 오른쪽 아래로 전부 클릭(빠르고 씹힘 없이), 시작/멈춤 F8.
