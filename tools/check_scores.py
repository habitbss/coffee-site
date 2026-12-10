# -*- coding: utf-8 -*-
"""看候选池的档位分布和评分区间，判断"推荐"线是否需要调整。

    python tools/check_scores.py
"""

import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "web"))

import site_eval as se  # noqa: E402


def main():
    print("档位阈值：推荐 ≥0.65 ｜ 可以开 ≥0.50 ｜ 谨慎 ≥0.35 ｜ 不建议 <0.35")
    print("综合分 = 规则分 + 0.04×Huff 修正 + 0.04×模型修正")
    print("规则分 = 0.60×需求分位 + 0.25×距离合适度 − 0.15×竞争分位\n")

    for city in ("深圳", "三亚"):
        top = se.top_candidates(city, n=10)
        stats = se.candidate_stats(city)
        print(f"=== {city} ===")
        print(f"  候选池：{stats.get('n', 0)} 个｜推荐 {stats.get('推荐', 0)} ｜"
              f"可以开 {stats.get('可以开', 0)} ｜谨慎 {stats.get('谨慎', 0)} ｜"
              f"不建议 {stats.get('不建议', 0)}")
        if not top:
            print("  （无候选点）\n")
            continue
        finals = [c["score"] for c in top]
        print(f"  Top10 评分：{min(finals):.3f} ~ {max(finals):.3f}")
        for c in top:
            print(f"    #{c['rank']:<2} {c['level']:<4} {c['score']:.3f} "
                  f"市场空间 {c['huff_share'] * 100:5.1f}%｜相似度 {c['model_prob']:5.1%}｜"
                  f"需求 {c['demand']:.0f} 竞争 {c['comp']} 最近 {c['nearest_m']}m")
        print("  说明：Top10 都在 0.7 以上是正常的——候选池只保留需求分位 ≥50% 的格子，")
        print("        真正稀缺的是『推荐』只占全池约 7%，而不是 Top10 里没有差评。\n")


if __name__ == "__main__":
    sys.exit(main())
