# -*- coding: utf-8 -*-
"""权重敏感性分析：规则分 0.60/0.25/0.15 各扰动 ±20%，看排名和 Top10 稳不稳。

用法：
    python tools/weight_sensitivity.py

答辩口径：权重本身是启发式（没有开店成败标签可拟合），但结果对权重不敏感——
±20% 扰动下全体候选的 Spearman 仍 >0.97、Top10 重合 8~10 个；只有把三项
改成均等权重时才明显变化（Spearman 0.64/0.73），说明"需求为主、竞争扣分"
这个方向是有数据支撑的。
"""

import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "web"))

import site_eval as se  # noqa: E402


def rankdata(xs):
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1
        for k in range(i, j + 1):
            r[order[k]] = avg
        i = j + 1
    return r


def spearman(a, b):
    ra, rb = rankdata(a), rankdata(b)
    n = len(a)
    ma, mb = sum(ra) / n, sum(rb) / n
    num = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    da = sum((x - ma) ** 2 for x in ra) ** 0.5
    db = sum((y - mb) ** 2 for y in rb) ** 0.5
    return num / (da * db)


def top10(items, w, adj=True):
    scored = []
    for m in items:
        base = w[0] * m["p_d"] + w[1] * m["fit"] - w[2] * m["p_c"]
        if m["demand_raw"] <= 0:
            base = 0.05
        elif m["nearest_km"] > 3:
            base = min(base, 0.34)
        elif m["nearest_km"] > 1.5:
            base = min(base, 0.45)
        score = base
        if adj:
            score += se.huff_adjust(m["share"], m["avg"])
            score += se.model_adjust(m["prob"])
        if m["demand_raw"] <= 0:
            score = 0.05
        elif m["nearest_km"] > 3:
            score = min(score, 0.34)
        elif m["nearest_km"] > 1.5:
            score = min(score, 0.45)
        scored.append((round(max(0.0, min(1.0, score)), 3), m))
    scored.sort(key=lambda x: -x[0])
    picked = []
    for s, m in scored:
        if all(se._dist_km(m["lng"], m["lat"], p[1]["lng"], p[1]["lat"]) * 1000 >= 800
               for p in picked):
            picked.append((s, m))
        if len(picked) >= 10:
            break
    score_map = {m["key"]: s for s, m in scored}
    return [p[1]["key"] for p in picked], score_map


def main():
    for city in ("深圳", "三亚"):
        cands, _ = se._scored(city)
        items = []
        for c in cands:
            m = se.point_metrics(city, c["lng"], c["lat"])
            items.append({
                "key": (c["lng"], c["lat"]),
                "lng": c["lng"],
                "lat": c["lat"],
                "p_d": m["p_demand"],
                "fit": se._dist_fit(m["nearest_km"]),
                "p_c": m["p_comp"],
                "demand_raw": m["demand_raw"],
                "nearest_km": m["nearest_km"],
                "share": c.get("huff_share") or 0.0,
                "avg": c.get("huff_avg") or 0.0,
                "prob": c.get("model_prob"),
            })
        base_w = (0.60, 0.25, 0.15)
        base_keys, base_map = top10(items, base_w)
        base_scores = [base_map[x["key"]] for x in items]
        variants = {
            "需求+20%": (0.72, 0.25, 0.15),
            "需求−20%": (0.48, 0.25, 0.15),
            "距离+20%": (0.60, 0.30, 0.15),
            "距离−20%": (0.60, 0.20, 0.15),
            "竞争+20%": (0.60, 0.25, 0.18),
            "竞争−20%": (0.60, 0.25, 0.12),
            "均等权重": (1 / 3, 1 / 3, 1 / 3),
        }
        print(f"\n=== {city}（候选 {len(items)} 个）===")
        for name, w in variants.items():
            keys, smap = top10(items, w)
            scores = [smap[x["key"]] for x in items]
            overlap = len(set(keys) & set(base_keys))
            rho = spearman(base_scores, scores)
            print(f"  {name:<8} Top10 重合 {overlap}/10 ｜ 全体 Spearman {rho:.3f}")
        # 规则分与模型分的排序相关性
        rho = spearman([x["p_d"] for x in items], [x["prob"] or 0 for x in items])
        print(f"  需求分位 vs 模型分 Spearman: {rho:.3f}")


if __name__ == "__main__":
    main()
