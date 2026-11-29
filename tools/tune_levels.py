# -*- coding: utf-8 -*-
"""调档位：看不同筛选门槛下，Top10 里"推荐/可以开/谨慎"各几个。

    python tools/tune_levels.py

思路：
  现在 Top10 全是推荐/可以开，是因为候选池只保留"分数 ≥0.3、需求分位 ≥0.5"的好点。
  把门槛放宽，Top10 里自然会混进"谨慎"的点，档位才有区分度。
"""

import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "web"))

import site_eval as se  # noqa: E402

COMBOS = [
    (0.50, 0.30),   # 当前默认：只留好的
    (0.40, 0.25),
    (0.30, 0.20),   # 放宽
    (0.20, 0.15),   # 大幅放宽
]


def main():
    for city in ("深圳", "三亚"):
        print(f"\n=== {city} ===")
        print(f"{'需求分位门槛':<10}{'分数门槛':<10}{'候选数':>6}  档位分布（Top10）")
        print("-" * 62)
        for demand_pct, score_floor in COMBOS:
            top = se.top_candidates(city, n=10, min_demand_pct=demand_pct,
                                    min_score=score_floor)
            dist = {}
            for c in top:
                dist[c["level"]] = dist.get(c["level"], 0) + 1
            # 候选池大小（不套 800m 间距时的数量无法直接拿，这里只报 Top10 档位）
            label = "← 当前" if (demand_pct, score_floor) == (0.50, 0.30) else ""
            print(f"{demand_pct:<10.2f}{score_floor:<10.2f}{len(top):>6}  "
                  f"{dist} {label}")

    print("\n建议：如果想要 Top10 里出现 2–3 个『谨慎』，用 (0.30, 0.20) 这一组试试。")


if __name__ == "__main__":
    sys.exit(main())
