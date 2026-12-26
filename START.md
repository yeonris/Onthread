# 시작하기

## 쓰기

Python 3.11 이상과 git이 필요하다.

```bash
git clone https://github.com/yeonris/Onthread.git
cd Onthread
python -m venv venv
venv/bin/pip install -r requirements.txt
venv/bin/python setup_project.py --repo /개발할/프로젝트 --project "프로젝트 이름"
```

Windows에서는 `venv/bin/python` 대신 `venv\Scripts\python`을 쓴다. Windows 11에서 자동 테스트는 통과했지만 이 설치 순서를 그대로 따라 해 보지는 않았다.

개발할 프로젝트 폴더에서 `claude`를 실행하고 `goal-memory` 서버를 승인한다.

## 이 도구를 고치기

쓰는 복사본과 고치는 폴더를 나눈다. 같은 폴더를 쓰면 고치다 서버가 깨졌을 때 기억도 멈춘다.

```bash
pip install -r requirements.txt pytest playwright
python -m pytest -q
```

화면 테스트에는 크롬이 필요하다. 없으면 건너뛴다. 먼저 `CLAUDE.md`와 `docs/SPEC.md`를 읽는다.
노트나 대화 내보내기 파일에는 개인 정보가 들어 있을 수 있으니 커밋하지 않는다. `private/`는 git이 무시한다.
