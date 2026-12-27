"""Measure how much a model reads as notes grow. python bench/tokens.py && node bench/count.js"""
import json
import os
import random
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["GOAL_MEMORY_DIR"] = tempfile.mkdtemp()
import server  # noqa: E402

random.seed(1)
TOPIC = "로그인 결제 검색 알림 그래프 동기화 권한 배포 캐시 로그".split()
ACT = ["속도 개선", "오류 처리", "화면 구성", "데이터 구조", "테스트 방법", "보안 점검", "비용 절감", "재시도 규칙"]
SENT = ["사용자가 채팅으로 말한 내용을 기준으로 처리 방식을 정했다.", "실패하면 세 번까지 다시 시도하고 기록을 남긴다.",
        "모바일 화면에서도 같은 결과가 보여야 한다.", "관련 결정은 이전 회의 내용을 근거로 한다.",
        "응답은 2초 안에 돌아와야 하고 넘으면 안내를 띄운다.", "데이터는 마크다운 원본에 남기고 색인은 다시 만든다."]
s, n, out = server.store, 0, {}
pick, made = random.Random(2), []         # link each note to 0-2 earlier notes
sync, s.sync = s.sync, lambda: None      # no scan per note while generating many
for target in (100, 1000, 5000):
    while n < target:
        t, a = random.choice(TOPIC), random.choice(ACT)
        made.append(s.save(random.choice(["idea", "decision", "mechanism", "log"]), f"{t} {a} {n}", f"{t}의 {a}에 대한 내용 {n}",
               " ".join(random.choices(SENT, k=8)), f"프로젝트{n % 10}",
                           pick.sample(made, min(len(made), pick.randint(0, 2)))))
        n += 1
    index = "\n".join(f"{i} [{k}] {t}: {m}" for i, k, t, m in s.db.execute("select id,type,title,summary from notes"))
    found = server.search_notes("결제 재시도 규칙")
    out[target] = {"read everything": index + "\n".join(p.read_text(encoding="utf-8") for p in s.root.rglob("*.md")),
                   "index only": index,
                   "search": found,
                   "search, then open two": found + "".join(server.open_note(line.split()[0]) for line in found.splitlines()[:2])}
(ROOT / "bench" / "out.json").write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
