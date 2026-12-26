---
name: e2e-click-check
description: image-click-macro의 실제 클릭 점검(tests/e2e/e2e_check.py)을 돌릴 때 쓴다. 진짜 마우스를 움직이므로 시작 전 안전 확인, 팀별 점검 폴더, 기본·멈춤 조합, 통과 기준, 실패 읽는 법을 따른다. exe 빌드 뒤 확인, 클릭 동작을 고친 PR의 병합 전 확인, 출시 전 점검에서 쓴다.
---

# 실제 클릭 점검

`tests/README.md`의 '실제 클릭 점검' 절이 변수 표와 원리를 설명한다. 이 스킬은 **돌리는 순서와 안전 확인**만 다룬다.

## 누가, 언제

- 점검은 **진짜 마우스를 몇 초 움직인다.** 같은 PC에서 사용자의 다른 프로그램이 돌 수 있다.
  - 점검을 맡은 세션 하나만 돌린다.
  - 일을 맡긴 쪽(Sub)이 과제에서 허락했을 때만 돌린다.
  - 한 번에 한 점검만 돌린다.
- 점검 시험 창 밖(다른 프로그램 창)을 누르는 조작은 하지 않는다.

## 순서

1. **이 앱이 켜져 있지 않은지 본다.**
   - 명령: `tasklist //FI "IMAGENAME eq image-click-macro.exe"`(Git Bash). 켜져 있으면 F8을 그쪽이 가져가 점검이 틀어진다.
   - 사용자가 켠 앱이면 **끄지 말고** 멈춰서 보고한다.
2. **가상환경 파이썬을 잡는다.** git worktree에는 `.venv`가 없다.
   ```bash
   MAIN=$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")   # 본 저장소
   PY="$MAIN/.venv/Scripts/python.exe"
   ```
3. **점검할 exe를 만든다.** 소스로 점검할 때는 건너뛴다.
   ```bash
   powershell -ExecutionPolicy Bypass -File release/build.ps1 -OutDir "$MAIN/../builds/<팀>"
   ```
4. **기본 조합(같은 자리 계속 누름)을 돌린다.**
   ```bash
   CHECK_DIR="$MAIN/../builds/<팀>-e2e" SAME=0 "$PY" -X utf8 tests/e2e/e2e_check.py "$MAIN/../builds/<팀>/dist/image-click-macro/image-click-macro.exe"
   ```
   - 소스로 점검할 때는 exe 경로 자리에 `"$PY" src/main.py`를 준다.
5. **멈춤 이미지 조합을 돌린다:** 같은 명령에서 `SAME=0` 대신 `STOP_B=1`을 준다.
6. **고친 곳에 맞는 조합을 더 돌린다.**
   - 속도 세팅을 고쳤으면 `PRESET=light|balanced|fast|veryfast`
   - 위치 고정을 고쳤으면 `FIX_A=count|max`(+ `FIX_N`, `FIX_SEC`, `FIX_EXC`)

## 통과 기준

| 조합 | 통과 |
|---|---|
| 기본(`SAME=0`) | `order_ok: true`, `down == up`, `missed_marks: 0` |
| 멈춤(`STOP_B=1`) | `down: 0`, 앱 기록 끝에 "보여서 매크로를 멈췄습니다" |
| 나머지 | 기본과 같음(위치 고정 `max`는 `down`이 크게 늘어나는 것이 정상) |

## 실패를 읽는 법

- 앱 기록에 "F8 키를 쓸 수 없습니다"가 나왔다: 다른 프로그램이나 이 앱의 다른 창이 F8을 쥐고 있다. 1단계로 돌아가 원인을 보고한다.
- `order_ok: false`: 출력의 `first_round`(실제 순서)와 기대 순서 `[1, 2, 0, 3, 5, 4, 6, 7, 8]`을 함께 보고한다. **통과할 때까지 다시 돌려 통과로 적지 않는다.**
- `missed_marks`가 0보다 크다: 시험 창이 다른 창에 가려졌는지 먼저 본다. 가려지지 않았는데 놓쳤으면 그대로 보고한다.

## 보고

- 조합마다 `down`, `up`, `missed_marks`, `order_ok`(멈춤 조합은 기록 문구)를 적는다.
- 빌드 크기, 걸린 시간, 점검 폴더 위치도 적는다.
- 점검 폴더(`builds/<팀>`, `builds/<팀>-e2e`)는 지우지 않고 둔다.
