# image-click-macro

등록한 이미지가 PC 화면의 지정 영역 안에 보이면, 보이는 곳을 **왼쪽 위부터 오른쪽 아래 순서로 전부** 마우스로 클릭하는 Windows 매크로 앱. 정한 간격마다 다시 살피며, 멈출 때까지 반복한다.

## 쓰는 법

1. `image-click-macro.exe` 를 켠다.
2. **1. 살필 화면 영역**: `화면에서 드래그로 지정`을 눌러 화면 위를 드래그한다(숫자 칸에서 고쳐도 됨, `전체 화면`도 있음).
3. **2. 찾을 이미지**: `화면에서 잘라 추가`(화면을 드래그해 잘라 등록) 또는 `파일에서 추가`(png/jpg/bmp).
   - 이미지마다 `일치 기준(%)`을 정한다(기본 90). `찾아보기(클릭 없음)`로 이미지별 발견 수와 가장 닮은 정도를 볼 수 있다.
   - 목록에서 두 번 누르거나 `사용 켜기/끄기`로 잠시 뺄 수 있다.
4. **3. 클릭 설정**(밀리초): 살피는 간격 500, 클릭 사이 30, 누름 시간 40, 이동 뒤 대기 10. 클릭이 씹히면 누름 시간·이동 뒤 대기를 늘린다.
5. `시작 (F8)` 또는 **F8**. 시작하면 창이 내려간다(이 창을 누르지 않게). 다시 **F8** 로 멈춘다.

설정과 등록 이미지는 `%LOCALAPPDATA%\image-click-macro\`(settings.json, images\, logs\app.log)에 저장된다.

## 동작 방식

- 화면 캡처: mss. 찾기: OpenCV `matchTemplate`(색 그대로, 상관계수; 단색 이미지는 차이 방식), 겹친 후보는 하나로 합친다.
- 순서: 찾은 것을 위에서부터 줄로 묶고(같은 줄 판단 = 이미지 높이의 절반 이내), 줄 안에서는 왼쪽부터.
- 클릭: 커서를 옮기고(`SetCursorPos`) → 대기 → `SendInput` 누름 → 누름 시간 → 뗌. 대기는 정밀 대기로 15ms 오차가 없다.
- 화면 배율(125% 등)에서도 좌표가 맞도록 DPI 인식 모드로 동작한다.

## 개발

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py          # 소스로 실행
.\build.ps1                                  # ..\builds\dist\image-click-macro\ 에 exe
```

실제 클릭 점검(대상 창을 띄우고 F8 시작/멈춤 뒤 눌린 순서와 누락을 본다):

```powershell
.\.venv\Scripts\python.exe -X utf8 tools\e2e_check.py ..\builds\dist\image-click-macro\image-click-macro.exe
```

`order_ok: true`, `down == up`, `missed_marks: 0` 이면 통과. `GAP`, `HOLD`, `MOVE` 환경 변수로 클릭 설정을 바꿔 볼 수 있다.
