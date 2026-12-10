# -*- coding: utf-8 -*-
"""评分一致性回归测试：列表里的分数必须等于点击后 /api/site 的分数。

    python tools/test_scores.py

为什么需要它：候选点列表和单点评估曾经是两套打分公式（列表还按候选池
最大值归一化 Huff），导致同一坐标出现两个分数。这个测试把它们锁在一起。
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
        top = se.top_candidates(city, n=10)
        dt = time.time() - t0
        print(f"\n=== {city} === 候选 {len(top)} 个，计算 {dt:.2f}s")
        if not top:
            print("  ❌ 没有候选点")
            ok = False
            continue

        # 1) 每个候选点都要有 Huff / 模型字段（只对最终 n 个算）
        miss = [c["rank"] for c in top
                if c.get("huff_share") is None or c.get("model_prob") is None]
        print(f"  Huff/模型字段齐全：{len(top) - len(miss)}/{len(top)}",
              "OK" if not miss else f"FAIL 缺 {miss}")
        ok &= not miss

        # 2) 列表分数 == 单点评分（本次修复的核心）
        bad = []
        for c in top:
            e = se.evaluate(city, c["lng"], c["lat"])
            if e.get("score") != c["score"] or e.get("level") != c["level"]:
                bad.append((c["rank"], c["score"], e.get("score"),
                            c["level"], e.get("level")))
        print(f"  列表分 == 点击分：{len(top) - len(bad)}/{len(top)}",
              "OK" if not bad else f"FAIL {bad[:2]}")
        ok &= not bad

        # 2b) 综合分必须等于"规则分 + Huff 修正 + 模型修正"
        bad_detail = []
        for c in top:
            d = c.get("score_detail") or {}
            parts = d.get("base", 0) + d.get("huff", 0) + d.get("model", 0)
            if abs(parts - c["score"]) > 1e-9:
                bad_detail.append((c["rank"], parts, c["score"]))
        print(f"  综合分拆解一致：{len(top) - len(bad_detail)}/{len(top)}",
              "OK" if not bad_detail else f"FAIL {bad_detail[:2]}")
        ok &= not bad_detail

        # 3) 候选点之间仍满足 800m 间隔
        gaps = []
        for i, a in enumerate(top):
            for b in top[i + 1:]:
                gaps.append(se._dist_km(a["lng"], a["lat"], b["lng"], b["lat"]) * 1000)
        good_gap = all(g >= 790 for g in gaps)
        print(f"  最小间距 {min(gaps):.0f} m（要求 ≥800）：", "OK" if good_gap else "FAIL")
        ok &= good_gap

        # 4) 硬规则在列表和单点都要生效（1.5km 内无同类 → 不允许"推荐"）
        over = []
        for c in top:
            e = se.evaluate(city, c["lng"], c["lat"])
            if e["competition"]["nearest_m"] > 1500 and c["level"] == "推荐":
                over.append(c["rank"])
        print("  1.5km 硬上限：", "OK" if not over else f"FAIL {over}")
        ok &= not over

        for c in top[:5]:
            print(f"    #{c['rank']} {c['level']} {c['score']:.3f} | "
                  f"市场空间 {c['huff_share'] * 100:.1f}% | 相似度 {c['model_prob']:.0%} | "
                  f"需求 {c['demand']:.0f} 竞争 {c['comp']} 最近 {c['nearest_m']}m")

    r = se.evaluate("深圳", 114.06, 22.54)
    has = bool(r.get("huff")) and r.get("model") is not None
    print("\n单点评估带 Huff + 模型元信息：", "OK" if has else "FAIL")
    ok &= has

    print("\n结论：", "通过" if ok else "有未通过项")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
