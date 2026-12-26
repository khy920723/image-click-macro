---
name: public-repo-check
description: image-click-macro는 공개 저장소다. 커밋을 push하거나 PR을 열기 직전에 쓴다. 커밋 작성자가 noreply 주소인지, 바뀐 내용에 개인정보(사용자 이름, PC 이름, 사용자 폴더 경로, 개인 메일)·실행 파일·사용자 자료·다른 프로그램 화면 그림이 없는지 확인한다.
---

# 공개 저장소 올리기 전 확인

무엇을 넣지 않는지는 저장소 `CLAUDE.md`의 '저장소에 넣지 않는 것'이 기준이다. 이 스킬은 **확인 명령과 순서**를 다룬다. 명령은 Git Bash에서, 올릴 브랜치의 맨 위에서 돌린다.

## 1. 커밋 작성자

```bash
git log origin/main..HEAD --format='%ae %ce' | sort -u
```
- `…@users.noreply.github.com`만 나와야 한다.
- 다른 주소가 나오면 push하지 말고 멈춰서 보고한다(기록 고쳐 쓰기는 사람이 정한다).

## 2. 커밋 설명의 메일 주소

```bash
git log origin/main..HEAD --format='%B' | grep -n -E '[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+'
```
- `noreply@anthropic.com`(Co-Authored-By 줄)과 noreply 주소 말고는 나오면 안 된다.

## 3. 바뀐 내용의 개인정보

```bash
: "${USERNAME:?}" "${COMPUTERNAME:?}"   # 둘 다 비어 있지 않은지 먼저 확인
git diff origin/main...HEAD | grep -n -i -E "^\+.*(${USERNAME}|${COMPUTERNAME}|Users[\\/]|@(gmail|naver|daum|hanmail|kakao|outlook|hotmail|icloud)\.)"
```
- 아무것도 나오지 않아야 한다. `.gitignore`의 `desktop.ini` 줄은 괜찮다.
- 문서와 코드의 경로는 `<본 저장소>`, `%LOCALAPPDATA%`, 저장소 기준 상대 경로로 쓴다.

## 4. 넣으면 안 되는 파일

```bash
git diff --name-only origin/main...HEAD | grep -i -E '\.(exe|zip|dll|log|png|jpe?g|bmp)$|settings\.json|appdata/' | grep -v -E '^docs/.*\.png$'
```
- 아무것도 나오지 않아야 한다.
- `docs/` 아래 png가 바뀌었으면 그림을 직접 열어 본다. 시험용 도형(주황 상자·파란 원)만 있어야 하고, 다른 프로그램(게임 등) 화면이나 이름, 바탕화면, 다른 창이 비치면 안 된다.

## 5. 결과

- 넷 모두 깨끗하면 push하고 PR을 연다. PR 본문에 "공개 저장소 확인 통과"를 한 줄 적는다.
- 하나라도 걸리면 고칠 수 있는 것(문서 속 경로 등)은 고치고 다시 1부터 돌린다. 기록을 고쳐 써야 하는 것(작성자 메일 등)은 멈춰서 보고한다.
