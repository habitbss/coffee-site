# -*- coding: utf-8 -*-
"""拆开看 Top3 候选点的分数构成：每个点周边到底有什么。

    python tools/inspect_top.py
    python tools/inspect_top.py 三亚 5
"""

import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "web"))

import site_eval as se  # noqa: E402


def main():
    city = sys.argv[1] if len(sys.argv) > 1 else "深圳"
    k = int(sys.argv[2]) if len(sys.argv) > 2 else 3

    top = se.top_candidates(city, n=10)
    g = se.grids(city)
    base = se.city_baseline(city)
    rows = se.load(city)

    for c in top[:k]:
        lng, lat = c["lng"], c["lat"]
        near = g["demand"].near(lng, lat, se.R_DEMAND)
        by_cat = {}
        for r in near:
            by_cat[r["category"]] = by_cat.get(r["category"], 0) + 1
        comp500 = g["coffee"].near(lng, lat, 500)
        comp1000 = g["coffee"].near(lng, lat, 1000)
        comp2000 = g["coffee"].near(lng, lat, 2000)

        print(f"\n=== #{c['rank']} {c['level']} 综合 {c['score']:.3f} "
              f"（原 {c.get('score_base', 0):.3f}）===")
        print(f"  坐标 ({lng:.4f}, {lat:.4f})")
        print(f"  800m 内设施：{by_cat or '无'}（需求权重 {c['demand']:.0f}）")
        print(f"  咖啡店数：500m {len(comp500)} 家 ｜ 1km {len(comp1000)} 家 ｜ 2km {len(comp2000)} 家")
        print(f"  最近同类 {c['nearest_m']} m")
        print(f"  Huff 份额 {c['huff_share'] * 100:.1f}%（同类均值 {c['huff_avg'] * 100:.1f}%，"
              f"3km 内 {c['comp_3km']} 家）")
        # 分数构成（与 site_eval 当前公式一致）
        p_d = se._percentile(se._pools(base)[0], c["demand"])
        p_c = se._percentile(se._pools(base)[1], c["comp"])
        fit = se._dist_fit(c["nearest_m"] / 1000)
        print(f"  构成：需求分位 {p_d:.2f} ｜ 距离合适度 {fit:.2f}"
              f"（最近 {c['nearest_m']}m）｜ 竞争分位 {p_c:.2f}")
        print(f"        = 0.60×{p_d:.2f} + 0.25×{fit:.2f} − 0.15×{p_c:.2f} "
              f"= {0.60 * p_d + 0.25 * fit - 0.15 * p_c:.3f}")

    print(f"\n全城网格 {base['n']} 个；需求**中位数** {sorted(base['demand'])[len(base['demand']) // 2]:.0f}，"
          f"75 分位 {sorted(base['demand'])[int(len(base['demand']) * 0.75)]:.0f}")
    print(f"咖啡店总数 {sum(1 for r in rows if r['category'] == '咖啡')}")


if __name__ == "__main__":
    sys.exit(main())
