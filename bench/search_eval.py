"""질문마다 맞는 노트가 상위 3개, 8개, 연결된 노트까지 합친 안에 드는지 센다. queries.json을 실제 질문으로 바꿔 쓴다."""
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import transfer  # noqa: E402
from store import Store  # noqa: E402

data = json.loads((ROOT / "docs/data/notes.json").read_text(encoding="utf-8"))
queries = json.loads((ROOT / "bench/queries.json").read_text(encoding="utf-8"))
s = Store(tempfile.mkdtemp())
transfer.load(s, data)                  # 빈 폴더라 번호가 그대로고, 연결도 함께 들어간다
for group, items in queries.items():
    top3 = top8 = linked = 0
    for q, want in items:
        found = s.search(q)
        got, near = [r[0] for r in found], [r[0] for r in s.nearby(found)]
        top3 += want in got[:3]
        top8 += want in got
        linked += want in got + near
        if want not in got[:3]:
            print(f"  not in top 3: {q} → {want}{' (in top 8)' if want in got else ' (as a linked note)' if want in near else ' (not found)'}")
    print(f"{group}: top 3 {top3}/{len(items)}, top 8 {top8}/{len(items)}, with linked notes {linked}/{len(items)}")
