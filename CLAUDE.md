# image-click-macro 저장소 규칙

사람과 Claude Code가 함께 따르는 작업 규칙입니다. 폴더 구조와 각 폴더 설명은 `README.md`에 있습니다.

## 글

- 사용자에게 보이는 글(화면 문구, 문서, 커밋 설명)은 한국어로 씁니다. 코드와 식별자는 영어로 씁니다.
- 화면 문구는 `docs/design/ui-guide.md`의 원칙(하는 일 그대로 이름 짓기, 설명은 가까이)을 따릅니다.

## 구조

- **기획:** `docs/planning/`(requirements, spec, decisions)
- **화면 설계:** `docs/design/`
- **사용 안내:** `docs/user-guide.md`
- **프론트엔드:** `src/image_click_macro/frontend/`(tkinter). 백엔드만 부릅니다.
- **백엔드:** `src/image_click_macro/backend/`
  - `capture`(찍기), `matcher`(찾기·순서), `mouse`(누르기), `runner`(감시 반복), `config`(설정), `hotkey`(F8), `imageio`(그림 파일)
  - 화면 코드(tkinter)를 import 하지 않습니다.
- **진입점:** `src/main.py`. 판 번호는 `src/image_click_macro/__init__.py`의 `__version__` 하나에만 둡니다.
- **시험:** `tests/`(unit · e2e · bench). **빌드·출시:** `release/`.

## 고칠 때

- 동작을 바꾸면 `docs/planning/spec.md`와 `CHANGELOG.md`의 `[미출시]`를 같이 고칩니다. 기술 선택이 바뀌면 `docs/planning/decisions.md`에 이어 적습니다.
- 고친 뒤에는 아래를 확인합니다.
  - 단위 시험: `python -m unittest discover -s tests\unit -t .`
  - 실제 클릭 점검: `tests\e2e\e2e_check.py`. `order_ok: true`, `down == up`, `missed_marks: 0`이어야 합니다. 이 점검은 진짜 마우스를 몇 초 움직입니다.
- 고정 속도 세팅의 '누르고 있는 시간'은 30ms 아래로 내리지 않습니다(게임이 클릭을 놓침).

## 저장소에 넣지 않는 것

- `.venv`, 빌드 산출물(`..\builds\`), exe, zip
- 사용자 자료(`%LOCALAPPDATA%\image-click-macro\`의 설정·등록 이미지·기록)
- 다른 프로그램 화면을 잘라 만든 그림(저작권). 문서 그림은 시험용 도형만 씁니다.
- 개인정보: PC 이름, 사용자 이름, 사용자 폴더 경로, 개인 이메일
- 커밋 작성자는 GitHub noreply 주소를 씁니다.

## git

- 브랜치는 `main` 하나만 씁니다.
- 원격 저장소: `https://github.com/khy920723/image-click-macro`(공개)
