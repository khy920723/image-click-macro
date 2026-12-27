# image-click-macro (이미지 클릭 매크로)

등록한 이미지가 PC 화면의 정한 범위 안에 보이면, 보이는 곳을 **왼쪽 위부터 오른쪽 아래 순서로 전부** 마우스로 누르는 Windows 데스크톱 앱입니다. 멈출 때까지 화면을 계속 살피며 되풀이합니다. 시작과 멈춤은 **F8** 키로 합니다.

![본 화면](docs/design/screenshots/main-window.png)

## 할 수 있는 것

- **찾을 범위 정하기:** 화면 위에 마우스로 네모를 그리거나 모니터 전체를 고릅니다.
- **누를 이미지 등록:** 화면에서 바로 잘라 등록하거나 그림 파일을 불러옵니다.
  - 이미지마다 닮음 기준(%)을 따로 정합니다.
- **찾았을 때 할 일:** 이미지마다 '그 자리를 누르기'와 '매크로 멈추기' 중에서 고릅니다.
  - '매크로 멈추기'는 예를 들어 끝 화면의 버튼이 보이면 멈추게 할 때 씁니다.
- **누르는 방식:** 이미지마다 정합니다.
  - 같은 자리 반복 누름: 한 자리에 계속 보이는 동안 몇 번까지 누를지
  - 찾은 자리 고정해서 누르기: 정한 횟수만큼 누르거나, 정한 시간 동안 연타
- **속도 세팅:** 직접 입력 / 가벼움 / 균형 / 빠름 / 매우 빠름. 실측값은 [사양서](docs/planning/spec.md#7-속도-세팅-r15-r16)에 있습니다.
- 화면 배율(125% 등)에서도 좌표가 맞습니다.
- 클릭이 씹히지 않도록 누르고 있는 시간을 둡니다.
- 밝게·어둡게 화면(Windows 설정을 따르거나 직접 고름). 화면 테마는 [sv-ttk](https://github.com/rdbende/Sun-Valley-ttk-theme)(MIT)입니다.

## 빠른 시작

사용하는 법은 [사용 안내](docs/user-guide.md)에 있습니다. 소스로 실행하려면 다음과 같이 합니다.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe src\main.py
```

필요한 것: Windows 10/11, Python 3.12.

## 폴더 구조

작업 구분(기획 → 화면 설계 → 개발(프론트·백) → 시험 → 빌드·출시)별로 나눴습니다.

```
image-click-macro/
├─ README.md               이 문서: 개요, 폴더 구조, 시작하는 법
├─ CHANGELOG.md            판별 변경 기록
├─ CLAUDE.md               저장소 작업 규칙(사람·Claude Code 공통)
├─ requirements.txt        파이썬 패키지(버전 고정)
├─ .claude/skills/         되풀이 일 순서(Claude Code 스킬): 실제 클릭 점검, 공개 저장소 올리기 전 확인
├─ docs/
│  ├─ planning/            기획
│  │  ├─ requirements.md   요구사항: 사용자가 요청한 것과 정한 것(날짜별)
│  │  ├─ spec.md           기능 사양: 찾기·순서·누르기 규칙, 설정 파일 형식, 속도 세팅 실측
│  │  └─ decisions.md      기술 결정 기록: 고른 것과 시험 뒤 버린 것, 그 근거
│  ├─ design/              화면 설계
│  │  ├─ ui-guide.md       화면 구성, 이름 짓는 원칙, 칸·버튼 설명
│  │  └─ screenshots/      화면 그림
│  └─ user-guide.md        사용 안내(처음 쓰는 사람용), 문제 해결
├─ src/                    개발
│  ├─ main.py              실행 진입점
│  └─ image_click_macro/
│     ├─ __init__.py       판 번호(__version__)
│     ├─ frontend/         프론트엔드: tkinter 화면
│     │  ├─ main_window.py 본 창, 이미지 설정 창, 고급 설정 창, 범위·자르기 덮개
│     │  ├─ theme.py       색·글꼴·여백·상태색(밝게/어둡게), 아이콘
│     │  └─ widgets.py     그림 변환, 마우스 설명 풍선, 알림·이름 입력 창
│     └─ backend/          백엔드: 화면과 무관한 엔진
│        ├─ capture.py     화면 배율(DPI) 맞추기, 화면 영역 찍기
│        ├─ matcher.py     이미지 찾기(OpenCV), 누를 순서 정하기
│        ├─ mouse.py       마우스 옮기기·누르기(SendInput), 정밀 대기
│        ├─ runner.py      감시 반복(찍기 → 찾기 → 누르기), 같은 자리·위치 고정·멈춤 규칙
│        ├─ config.py      설정 저장·불러오기, 속도 세팅, 옛 설정 옮기기
│        ├─ hotkey.py      F8 전역 단축키
│        └─ imageio.py     이미지 파일 읽기·쓰기(한글 경로)
├─ tests/                  시험(무엇을 어떻게 보는지는 tests/README.md)
│  ├─ unit/                엔진 단위 시험(합성 그림, 마우스 안 씀)
│  ├─ e2e/                 실제 클릭 점검(시험 창을 띄우고 F8로 켜서 눌린 순서·누락 확인)
│  └─ bench/               속도 실측(초당 살핌, CPU, 알아채기 지연)
└─ release/                빌드·출시
   ├─ build.ps1            PyInstaller로 exe 만들기
   └─ README.md            빌드와 출시 절차, 점검 목록
```

**넣지 않는 것**(`.gitignore`로 막음):
- 가상환경 `.venv\`
- 빌드 산출물: 저장소 밖 `..\builds\`
- exe와 zip
- 사용자 자료 `%LOCALAPPDATA%\image-click-macro\`(설정, 등록 이미지, 기록)
- 다른 프로그램 화면을 잘라 만든 그림

## 개발

| 할 일 | 명령(저장소 맨 위에서) |
|---|---|
| 소스로 실행 | `.\.venv\Scripts\python.exe src\main.py` |
| 단위 시험 | `.\.venv\Scripts\python.exe -m unittest discover -s tests\unit -t .` |
| 실제 클릭 점검 | `.\.venv\Scripts\python.exe -X utf8 tests\e2e\e2e_check.py <exe 경로>` |
| exe 빌드 | `.\release\build.ps1` → `..\builds\dist\image-click-macro\` |

자세한 내용은 [tests/README.md](tests/README.md)와 [release/README.md](release/README.md)에 있습니다.

## 동작 방식(요약)

1. 정한 범위를 찍습니다(GDI, `mss`).
2. 켜진 이미지를 OpenCV `matchTemplate`로 동시에 찾습니다.
   - 큰 이미지는 반으로 줄인 화면에서 후보를 먼저 찾고, 원래 크기로 확인합니다.
3. '매크로 멈추기' 이미지가 보이면 누르지 않고 멈춥니다.
4. 찾은 곳을 위에서부터 줄로 묶고, 줄 안에서는 왼쪽부터 누릅니다.
5. 같은 자리·위치 고정 규칙으로 누를 것을 거릅니다.
6. 쉬는 간격만큼 기다렸다가 1로 돌아갑니다.

규칙의 정확한 정의는 [사양서](docs/planning/spec.md)에 있습니다.
