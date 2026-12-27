# goal-memory

대화에서 나온 생각과 프로젝트에서 한 일을 노트로 저장하고 연결하는 장기기억이다. 개발 추적은 DevGraph가 따로 한다.
사용자에게는 한국어로, 짧고 직접적으로 답한다. 근거 없는 칭찬을 하지 않고, 확인하지 않은 것은 확인하지 않았다고 말한다.

## 명령

- 전체 테스트: `python -m pytest -q`
- 화면 테스트만: `python -m pytest -q artifact`
- 검색 정확도: `python bench/search_eval.py`
- 읽는 양: `python bench/tokens.py && node bench/count.js` (`npm i gpt-tokenizer` 필요)

## 작업 순서

1. `docs/SPEC.md`에서 지금 할 작업과 그 요구사항을 읽는다. 구조를 바꿀 때는 `docs/DESIGN.md`도 읽는다.
2. DevGraph가 연결되어 있으면 작업을 그것으로 추적한다. `dev-task begin`으로 시작하고, 실패하는 테스트를 먼저 쓴 뒤 `dev-task red`로 실패를 기록한다.
3. 구현한다. 기록한 뒤에는 테스트를 고치지 않는다. 테스트가 틀렸으면 멈추고 사용자에게 말한다.
4. 보고서와 함께 커밋하고 `dev-task finish`로 끝낸다. `--confirm`은 사용자만 쓴다. 측정값이 바뀌었으면 `docs/TESTING.md`도 고친다.

## 지킬 것

- 명세에 없는 기능을 넣지 않는다. 필요해 보이면 물어본다.
- 공개 저장소다. 사용자가 한 말의 원문, 실제 노트, 개인 메일과 주소는 파일에도 커밋 메시지에도 넣지 않는다. 원문은 git이 무시하는 `private/`에만 두고, 문서에는 뜻만 적는다.
- 커밋은 작업별로 나눈다. 메시지는 영어로, Conventional Commits 형식(`feat(store): ...`, `fix(artifact): ...`, `docs: ...`)으로 쓰고 본문에 무엇을 왜 바꿨는지 적는다. AI 도구 이름이나 공동 작성자 줄은 넣지 않는다.
- 마크다운 파일이 원본이고 `.index.db`는 지워도 되는 색인이다. 색인에만 있는 정보를 만들지 않는다.
- 노트 저장은 `Store.save`와 `Store._write`를 거친다. 번호 배정은 잠금 안에서만 한다.
- 가져오기(`transfer.py import`)는 사람이 터미널에서 실행한다. MCP 도구로 만들지 않는다.
- 새 의존성은 이유를 말하고 허락받은 뒤 추가한다.
- `~/goal-memory-vault`는 실제 기록이다. 테스트는 임시 폴더에서만 한다.
- 노트를 합치는 규칙은 `transfer.py`와 `artifact/index.html`에 똑같이 있다. 한쪽을 고치면 다른 쪽도 고친다.
- `artifact/index.html`은 한 파일로 유지한다. 외부 요청은 막혀 있고, 저장은 `claude.use("db")`, 정리는 `claude.use("sample")`만 쓴다. 노트 내용은 `esc()`를 거쳐 화면에 넣는다.
