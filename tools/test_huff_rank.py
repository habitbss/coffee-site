# -*- coding: utf-8 -*-
"""Huff 重排自测：候选点是否带 Huff 份额、排序是否被 Huff 影响、性能是否可接受。

    python tools/test_huff_rank.py
"""

import sys
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "web"))

import site_eval as se  # noqa: E402


def main():
    ok = True
    for city in ("深圳", "三亚"):
        t0 = time.time()
        pts = se.huff_baseline(city)
        t_base = time.time() - t0
        print(f"\n=== {city} ===")
        print(f"需求点 {len(pts)} 个，Huff 基线构建 {t_base:.2f}s")

        t0 = time.time()
        top = se.top_candidates(city, n=10)
        t_top = time.time() - t0
        print(f"候选点 {len(top)} 个，Top10 计算 {t_top:.2f}s（含 Huff 重排）")

        if not top:
            print("  ❌ 没有候选点")
            ok = False
            continue

        # 1) 每个候选点都要有 Huff 字段
        miss = [c["rank"] for c in top if c.get("huff_share") is None]
        print(f"  带 Huff 份额：{len(top) - len(miss)}/{len(top)}",
              "✅" if not miss else f"❌ 缺 {miss}")
        ok &= not miss

        # 2) 份额必须在 0~1
        bad = [c for c in top if not (0 <= (c.get("huff_share") or 0) <= 1)]
        print("  份额范围 0~1：", "✅" if not bad else f"❌ {bad[:2]}")
        ok &= not bad

        # 3) 最终分与原分的差异（说明 Huff 真的参与了排序）
        diffs = [abs(c["score"] - c.get("score_base", c["score"])) for c in top]
        moved = sum(1 for d in diffs if d > 0.01)
        print(f"  Huff 改变了 {moved}/{len(top)} 个点的分数"
              f"（最大 {max(diffs):.2f}）：", "✅" if moved else "❌ 没生效")
        ok &= moved > 0

        # 4) 候选点之间仍满足 800m 间隔
        gaps = []
        for i, a in enumerate(top):
            for b in top[i + 1:]:
                gaps.append(se._dist_km(a["lng"], a["lat"], b["lng"], b["lat"]) * 1000)
        good_gap = all(g >= 790 for g in gaps)
        print(f"  最小间距 {min(gaps):.0f} m（要求 ≥800）：", "✅" if good_gap else "❌")
        ok &= good_gap

        print("  Top5：")
        for c in top[:5]:
            print(f"    #{c['rank']} {c['level']:<4} 分 {c['score']:.2f}"
                  f"（原 {c.get('score_base', c['score']):.2f}）"
                  f" Huff 份额 {c['huff_share'] * 100:.0f}%"
                  f" 期望需求 {c.get('huff_expected')}")

    # 5) 单点评估里也要有 Huff
    r = se.evaluate("深圳", 114.06, 22.54)
    has = bool(r.get("huff"))
    print("\n单点评估带 Huff：", "✅" if has else "❌")
    if has:
        print(f"  份额 {r['huff']['share'] * 100:.0f}%，期望需求 {r['huff']['expected']}，"
              f"β={r['huff']['beta']}，A={r['huff']['a_new']}")
    ok &= has

    print("\n结论：", "Huff 重排正常" if ok else "有未通过项")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
