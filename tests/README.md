# 시험

모든 명령은 저장소 맨 위에서 가상환경 파이썬(`.\.venv\Scripts\python.exe`)으로 돌립니다.

git worktree에는 `.venv`가 없으니 본 저장소의 `.venv\Scripts\python.exe`를 전체 경로로 씁니다. `e2e_check.py`의 점검 자료는 worktree에서 돌려도 본 저장소 옆 `builds\e2e`에 생기니, 팀마다 나누려면 `CHECK_DIR`을 줍니다.

| 폴더 | 무엇을 보나 | 화면·마우스 | 걸리는 시간 |
|---|---|---|---|
| `unit/` | 엔진 규칙(찾기, 순서, 같은 자리, 위치 고정, 설정 옮기기·세팅) | 안 씀 | 1초 안쪽 |
| `e2e/` | 실제 앱을 켜고 F8로 시작·멈춤해서, 눌린 순서와 누락을 봄 | **진짜 마우스를 움직임** | 판마다 10초 안팎 |
| `bench/` | 세팅별 초당 살핌, CPU, 알아채기 지연 | 화면만 찍음(누르지 않음) | 1~2분 |

## 단위 시험

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests\unit -t .
```

합성 그림만 쓰고, 설정은 임시 폴더에 씁니다. 코드를 고칠 때마다 돌립니다.

## 실제 클릭 점검 (`e2e/`)

1. `click_target.py`가 늘 위에 뜨는 시험 창을 띄웁니다. 시험 창에는 주황 상자 6개와 파란 원 3개가 있습니다.
2. `e2e_check.py`가 그 표식을 잘라 등록한 설정을 만들고, 앱을 켠 뒤 F8로 시작·멈춤합니다.
3. 시험 창이 받은 누름·뗌을 기록해 판정합니다.

```powershell
# exe
.\.venv\Scripts\python.exe -X utf8 tests\e2e\e2e_check.py ..\builds\dist\image-click-macro\image-click-macro.exe
# 소스
.\.venv\Scripts\python.exe -X utf8 tests\e2e\e2e_check.py .\.venv\Scripts\python.exe src\main.py
```

**통과 조건:** `order_ok: true`, `down == up`, `missed_marks: 0`. 순서가 맞지 않으면 `first_round`를 보세요. 기대하는 순서는 `[1, 2, 0, 3, 5, 4, 6, 7, 8]`입니다.

**환경 변수로 바꿀 수 있는 것:**

| 변수 | 뜻 | 기본 |
|---|---|---|
| `CHECK_DIR` | 점검 자료 폴더(그 안의 `appdata`를 `LOCALAPPDATA`로 씀) | `<본 저장소>\..\builds\e2e`(worktree에서도 같음) |
| `BOOT_SEC` / `RUN_SEC` | 앱이 뜨기를 기다리는 초 / F8 사이 초 | 4 / 3 |
| `GAP` `HOLD` `MOVE` | 누르기 사이·누르고 있는 시간·옮긴 뒤 기다림(ms) | 30 / 40 / 10 |
| `PRESET` | `custom` `light` `balanced` `fast` `veryfast` | `custom` |
| `SAME` / `SAME_B` | 주황 / 파랑 같은 자리 반복 누름(0 = 계속) | 1 |
| `STOP_B` | 1이면 파랑을 '매크로 멈추기'로(누름 0이고 멈춰야 통과) | 0 |
| `FIX_A` `FIX_N` `FIX_SEC` `FIX_EXC` | 주황의 위치 고정(`off`/`count`/`max`), 횟수, 연타 초, 이 자리만(1) | off / 1 / 1 / 1 |

**주의:**
- 점검하는 동안 마우스를 건드리지 마세요.
- 이 앱이 이미 켜져 있으면 F8을 그쪽이 가져가니, 먼저 끄세요.
- 시험 창이 다른 창에 가려지면 결과가 틀어집니다.

## 속도 실측 (`bench/`)

```powershell
# 초당 살핌, CPU, 알아채기 최대(계산값). 그림 폴더의 png 를 모두 등록 이미지로 씀
.\.venv\Scripts\python.exe -X utf8 tests\bench\bench_speed.py <그림 폴더> 8
# 표식이 나타난 뒤 처음 찾기까지 실제 지연(세팅마다 30번)
.\.venv\Scripts\python.exe -X utf8 tests\bench\bench_latency.py 30
```

- 두 도구 모두 범위 `(100, 110, 590, 305)`에 늘 위에 뜨는 창을 띄워, 화면이 계속 바뀌게 합니다.
- 결과는 [사양서 7절](../docs/planning/spec.md#7-속도-세팅-r15-r16)에 옮겨 적습니다.
