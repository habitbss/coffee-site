# -*- coding: utf-8 -*-
"""测试 Top10 候选点：速度 + 结果合理性。

    python tools/test_top_candidates.py           默认深圳
    python tools/test_top_candidates.py 三亚
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "web"))

import site_eval   # noqa: E402

CITY = sys.argv[1] if len(sys.argv) > 1 else "深圳"

t0 = time.time()
cands = site_eval.top_candidates(CITY, 10)
cost = time.time() - t0
print(f"{CITY}：算出 {len(cands)} 个候选点，耗时 {cost:.2f} 秒")
for c in cands:
    print(f"  #{c['rank']:>2}  ({c['lng']:.4f}, {c['lat']:.4f})  {c['score']:.2f} {c['level']}"
          f"   需求 {c['demand']:>5}  竞争 {c['comp']:>3}  最近 {c['nearest_m']} m")

t1 = time.time()
site_eval.top_candidates(CITY, 10)
print(f"第二次（缓存）：{time.time() - t1:.3f} 秒")

if cands:
    # 候选点之间应保持最小间距
    import math
    def dist(a, b):
        kx = 111.0 * math.cos(math.radians((a['lat'] + b['lat']) / 2))
        return math.hypot((a['lng'] - b['lng']) * kx, (a['lat'] - b['lat']) * 111.0) * 1000
    gaps = [dist(cands[i], cands[j]) for i in range(len(cands)) for j in range(i + 1, len(cands))]
    print(f"最近两点间距：{min(gaps):.0f} 米（要求 >= 800）",
          "OK" if min(gaps) >= 800 else "FAIL")
