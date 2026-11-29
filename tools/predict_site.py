# -*- coding: utf-8 -*-
"""用训练好的小模型给任意一个位置打分（顺便和规则分对比）。

    python tools/predict_site.py 114.11 22.544
    python tools/predict_site.py 114.11 22.544 深圳

模型分 vs 规则分：
  模型分  = 用 data/site_model_<城市>.json 里学到的权重算出来的"像不像该开店的地方"
  规则分  = 页面现在用的手写公式
"""

import json
import sys
from pathlib import Path

import numpy as np

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "web"))

import site_eval as se  # noqa: E402

DATA = BASE / "data"
CATS = ["地铁站", "写字楼", "商场", "酒店", "景区"]


def features(city: str, lng: float, lat: float) -> list[float]:
    g = se.grids(city)
    near = g["demand"].near(lng, lat, 800)
    cnt = {c: 0 for c in CATS}
    w800 = 0.0
    for r in near:
        c = r["category"]
        if c in cnt:
            cnt[c] += 1
            w800 += se.DEMAND_WEIGHT[c]
    w1500 = sum(se.DEMAND_WEIGHT[r["category"]]
                for r in g["demand"].near(lng, lat, 1500)
                if r["category"] in se.DEMAND_WEIGHT)
    cluster, nearest = 0, 3.0
    for s in g["coffee"].near(lng, lat, 1500):
        d = se._dist_km(lng, lat, s["lng_f"], s["lat_f"])
        if d > 0.15:
            if d <= 0.8:
                cluster += 1
            nearest = min(nearest, d)
    return [cnt["地铁站"], cnt["写字楼"], cnt["商场"], cnt["酒店"], cnt["景区"],
            w800, w1500, cluster, round(nearest, 3)]


def main():
    if len(sys.argv) < 3:
        print("用法：python tools/predict_site.py <经度> <纬度> [城市]")
        return 1
    lng, lat = float(sys.argv[1]), float(sys.argv[2])
    city = sys.argv[3] if len(sys.argv) > 3 else "深圳"

    path = DATA / f"site_model_{city}.json"
    if not path.exists():
        print(f"还没有训练好的模型：{path.name}")
        print(f"先运行：python tools\\train_site_model.py {city}")
        return 1
    model = json.loads(path.read_text(encoding="utf-8"))

    f = features(city, lng, lat)
    mu = np.array(model["mean"])
    sd = np.array(model["std"])
    w = np.array(model["weights"])
    z = float(((np.array(f) - mu) / sd) @ w + model["bias"])
    p = 1 / (1 + np.exp(-z))

    rule = se.evaluate(city, lng, lat)

    print(f"位置 ({lng}, {lat}) ｜ {city}")
    print(f"  模型分（像该开店的地方）：{p:.1%}   阈值参考：≥60% 值得看，≥80% 很典型")
    print(f"  规则分（页面现在用的）  ：{rule.get('score', 0) * 100:.0f} 分 → {rule.get('level')}")
    print(f"  周边 800m：{f[0]} 地铁 / {f[1]} 写字楼 / {f[2]} 商场 / {f[3]} 酒店 / {f[4]} 景区")
    print(f"  1.5km 需求强度 {f[6]:.0f} ｜ 800m 内竞品 {f[7]} 家 ｜ 最近同类 {f[8] * 1000:.0f} m")

    if p >= 0.6:
        print("\n  解读：特征组合很接近已有门店的分布，值得实地去看。")
    elif p >= 0.35:
        print("\n  解读：中等。可能缺某一类人流设施，或者离同类太近/太远。")
    else:
        print("\n  解读：明显不像开店的地方（人流设施不足）。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
