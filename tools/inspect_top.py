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
    sd, sc, _ = se._pools(base)
    rows = se.load(city)

    for c in top[:k]:
        m = se.point_metrics(city, c["lng"], c["lat"], g=g, sd=sd, sc=sc)
        lng, lat = c["lng"], c["lat"]
        comp1000 = g["coffee"].near(lng, lat, 1000)
        comp2000 = g["coffee"].near(lng, lat, 2000)

        print(f"\n=== #{c['rank']} {c['level']} 评分 {c['score']:.3f}"
              f"（规则分 {c['score_base']:.3f}）===")
        print(f"  坐标 ({lng:.4f}, {lat:.4f})")
        print(f"  800m 内设施：{m['by_cat'] or '无'}（需求分 {m['demand_raw']:.0f}）")
        print(f"  咖啡店数：500m {m['comp_count']} 家 ｜ 1km {len(comp1000)} 家 ｜ "
              f"2km {len(comp2000)} 家")
        print(f"  最近同类 {c['nearest_m']} m")
        print(f"  Huff 份额（市场空间）{c['huff_share'] * 100:.1f}%"
              f"（同类均值 {c['huff_avg'] * 100:.1f}%，"
              f"3km 内 {c['comp_3km']} 家，期望需求 {c['huff_expected']}）")
        print(f"  模型分（相似度）{c['model_prob'] * 100:.1f}%")
        print(f"  构成：需求分位 {m['p_demand']:.2f} ｜ "
              f"距离合适度 {se._dist_fit(m['nearest_km']):.2f}"
              f"（最近 {c['nearest_m']}m）｜ 竞争分位 {m['p_comp']:.2f}")
        print(f"        规则分 = 0.60×{m['p_demand']:.2f} + 0.25×{se._dist_fit(m['nearest_km']):.2f} "
              f"− 0.15×{m['p_comp']:.2f} = {c['score_base']:.3f}")
        detail = c.get("score_detail") or {}
        print(f"        综合分 = {detail.get('base', c['score_base']):.3f} "
              f"＋ Huff {detail.get('huff', 0):+.3f} "
              f"＋ 模型 {detail.get('model', 0):+.3f} = {c['score']:.3f}")

    print(f"\n全城网格 {base['n']} 个；需求**中位数** "
          f"{sorted(base['demand'])[len(base['demand']) // 2]:.0f}，"
          f"75 分位 {sorted(base['demand'])[int(len(base['demand']) * 0.75)]:.0f}")
    print(f"咖啡店总数 {sum(1 for r in rows if r['category'] == '咖啡')}")


if __name__ == "__main__":
    sys.exit(main())
