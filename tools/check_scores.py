# -*- coding: utf-8 -*-
"""看候选点分数分布，判断"推荐"档位是不是定得太高。

    python tools/check_scores.py
"""

import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "web"))

import site_eval as se  # noqa: E402


def pct(vals, q):
    if not vals:
        return 0.0
    s = sorted(vals)
    i = min(len(s) - 1, max(0, int(round(q * (len(s) - 1)))))
    return s[i]


def main():
    print(f"档位阈值：推荐 ≥0.65 ｜ 可以开 ≥0.50 ｜ 谨慎 ≥0.35 ｜ 不建议 <0.35")
    print(f"Huff 权重：{se.HUFF_WEIGHT}，短名单 {se.HUFF_SHORTLIST}\n")

    for city in ("深圳", "三亚"):
        top = se.top_candidates(city, n=10)
        if not top:
            print(f"{city}: 无候选点")
            continue
        finals = [c["score"] for c in top]
        bases = [c.get("score_base", c["score"]) for c in top]
        lv = {}
        for c in top:
            lv[c["level"]] = lv.get(c["level"], 0) + 1

        print(f"=== {city} ===")
        print(f"  Top10 综合分：最高 {max(finals):.2f} 最低 {min(finals):.2f} "
              f"中位 {pct(finals, 0.5):.2f}")
        print(f"  Top10 原分  ：最高 {max(bases):.2f} 最低 {min(bases):.2f}")
        print(f"  档位分布：{lv}")
        print("  逐条：")
        for c in top:
            print(f"    #{c['rank']:<2} {c['level']:<4} 综合 {c['score']:.2f} "
                  f"原 {c.get('score_base', 0):.2f} "
                  f"Huff {c['huff_share'] * 100:.1f}%"
                  f"（均值 {c['huff_avg'] * 100:.1f}%）"
                  f" 需求 {c['demand']:.0f} 竞争 {c['comp']} 最近 {c['nearest_m']}m")

        # 档位若按"相对排名"划，会是什么样
        print(f"  → 若改成相对分档（前10%推荐/前35%可以开）：")
        print(f"     Top1 综合 {max(finals):.2f} 依然只有它最高，"
              f"说明分数集中在 {min(finals):.2f}–{max(finals):.2f} 这个窄区间")
        print()

    print("判断依据：")
    print("  如果 Top10 综合分都挤在 0.55–0.65，说明 0.65 的『推荐』线基本摸不到，")
    print("  这不是分析错了，而是档位阈值没跟着新分数校准。")


if __name__ == "__main__":
    sys.exit(main())
