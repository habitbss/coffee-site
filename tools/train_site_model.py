# -*- coding: utf-8 -*-
"""训练"选址小模型"：用已有门店当正样本，学一套特征权重。

    python tools/train_site_model.py            # 默认深圳
    python tools/train_site_model.py 三亚

它做四件事（一条命令跑完）：
  1. 造样本：正样本 = 已有的咖啡店；负样本 = 全城随机格子（离店 >300m）
  2. 算特征：周边地铁/写字楼/商场/酒店/景区数量、需求强度、竞品聚簇、距离
  3. 训练：numpy 手写逻辑回归（零第三方依赖），5×5 空间分块交叉验证
  4. 报告：AUC、各特征权重（谁最影响"这里有没有店"）、与现有规则分对比

产出的文件：
  data/site_samples.csv   样本表（可以直接用 Excel 看）
  data/site_model.json    模型参数（页面以后可以加载它打分）

为什么要"空间分块"验证：
  相邻格子高度相似，随机切训练/测试会让分数虚高。按 5×5 网格留一块出来测，
  才是"去一个没见过的片区，模型还准不准"。
"""

import csv
import json
import math
import sys
import time
from pathlib import Path

import numpy as np

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "web"))

import site_eval as se  # noqa: E402

DATA = BASE / "data"
CATS = ["地铁站", "写字楼", "商场", "酒店", "景区"]
FEATS = ["地铁800", "写字楼800", "商场800", "酒店800", "景区800",
         "需求强度800", "需求强度1500", "竞品聚簇800", "最近同类km"]
GRID = 0.004          # 负样本采样格子（约 400m）
NEG_RATIO = 2         # 负样本 = 正样本的 2 倍
NEG_MIN_M = 50        # 负样本只要不跟已有店重叠就行（距离特征不能当筛选条件，否则数据泄漏）


# ---------------------------------------------------------------- 1. 造样本
def build_samples(city: str) -> list[dict]:
    rows = se.load(city)
    bbox = se.BBOX[city]
    g = se.grids(city)
    coffee = [r for r in rows if r.get("category") == "咖啡"]
    if not coffee:
        return []

    def feats(lng, lat, self_lng=None, self_lat=None):
        """算一个位置的 9 个特征；self_* 用来排除样本自己的店。"""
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

        # 竞品聚簇：800m 内的咖啡店，但排除"样本自己那家"（150m 内的不算）
        cluster = 0
        nearest = 3.0
        for s in g["coffee"].near(lng, lat, 1500):
            d = se._dist_km(lng, lat, s["lng_f"], s["lat_f"])
            if self_lng is not None and se._dist_km(
                    self_lng, self_lat, s["lng_f"], s["lat_f"]) < 0.05:
                continue                      # 就是样本自己这家
            if d > 0.15:
                if d <= 0.8:
                    cluster += 1
                nearest = min(nearest, d)
        if self_lng is not None:              # 正样本：最近距离重新算（不含自己）
            pass

        return [cnt["地铁站"], cnt["写字楼"], cnt["商场"], cnt["酒店"], cnt["景区"],
                w800, w1500, cluster, round(nearest, 3)]

    samples = []
    for r in coffee:                          # 正样本
        f = feats(r["lng_f"], r["lat_f"], r["lng_f"], r["lat_f"])
        samples.append({"y": 1, "lng": r["lng_f"], "lat": r["lat_f"],
                        "name": r.get("name", ""), "rating": r.get("rating", ""),
                        **dict(zip(FEATS, f))})

    # 负样本：网格随机采，排除离店 <300m 的格子
    rng = np.random.default_rng(42)
    max_neg = len(coffee) * NEG_RATIO
    tried = 0
    while sum(1 for s in samples if s["y"] == 0) < max_neg and tried < max_neg * 40:
        tried += 1
        lng = rng.uniform(bbox["lng_min"], bbox["lng_max"])
        lat = rng.uniform(bbox["lat_min"], bbox["lat_max"])
        # 必须有人流（否则负样本全是郊野，模型学不到东西）
        if not g["demand"].near(lng, lat, 800):
            continue
        if g["coffee"].nearest_km(lng, lat) * 1000 < NEG_MIN_M:
            continue
        f = feats(lng, lat)
        samples.append({"y": 0, "lng": round(lng, 6), "lat": round(lat, 6),
                        "name": "", "rating": "", **dict(zip(FEATS, f))})

    return samples


def save_samples(samples: list[dict], city: str) -> Path:
    path = DATA / f"site_samples_{city}.csv"
    cols = ["y", "lng", "lat", "name", "rating"] + FEATS
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(samples)
    return path


# ---------------------------------------------------------------- 2. 模型
def auc(y: np.ndarray, s: np.ndarray) -> float:
    """AUC = 随机取一个正样本和一个负样本，正样本得分更高的概率。"""
    pos = s[y == 1]
    neg = s[y == 0]
    if len(pos) == 0 or len(neg) == 0:
        return 0.5
    order = np.argsort(np.concatenate([pos, neg]))
    ranks = np.empty(len(order), float)
    ranks[order] = np.arange(1, len(order) + 1)
    r_pos = ranks[:len(pos)].sum()
    return float((r_pos - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


def fit_logreg(X: np.ndarray, y: np.ndarray, l2: float = 1.0,
               iters: int = 400, lr: float = 0.3) -> tuple[np.ndarray, float]:
    """逻辑回归（梯度下降 + L2）。X 已标准化。"""
    n, d = X.shape
    w = np.zeros(d)
    b = 0.0
    for _ in range(iters):
        z = X @ w + b
        p = 1 / (1 + np.exp(-np.clip(z, -30, 30)))
        grad = X.T @ (p - y) / n + l2 * w / n
        gb = float(np.mean(p - y))
        w -= lr * grad
        b -= lr * gb
    return w, b


def spatial_blocks(samples: list[dict], bbox: dict, k: int = 5) -> np.ndarray:
    """把城市切成 k×k 块，返回每个样本的块编号（用于留一块做测试）。"""
    dx = (bbox["lng_max"] - bbox["lng_min"]) / k
    dy = (bbox["lat_max"] - bbox["lat_min"]) / k
    out = []
    for s in samples:
        i = min(k - 1, int((s["lng"] - bbox["lng_min"]) / dx))
        j = min(k - 1, int((s["lat"] - bbox["lat_min"]) / dy))
        out.append(i * k + j)
    return np.array(out)


def main():
    city = sys.argv[1] if len(sys.argv) > 1 else "深圳"
    t0 = time.time()
    print(f"=== {city} 选址小模型 ===")

    samples = build_samples(city)
    if not samples:
        print("没有样本（数据缺失？）")
        return 1
    path = save_samples(samples, city)
    n_pos = sum(1 for s in samples if s["y"] == 1)
    n_neg = len(samples) - n_pos
    print(f"\n[1] 样本：正 {n_pos} / 负 {n_neg}（合计 {len(samples)}）→ {path.name}")

    X = np.array([[s[f] for f in FEATS] for s in samples], float)
    y = np.array([s["y"] for s in samples], float)
    blocks = spatial_blocks(samples, se.BBOX[city], k=5)

    mu, sd = X.mean(0), X.std(0)
    sd[sd == 0] = 1.0
    Xs = (X - mu) / sd

    # ---- 空间分块交叉验证 ----
    aucs = []
    for b in np.unique(blocks):
        test = blocks == b
        if test.sum() < 30 or y[test].sum() < 3:
            continue
        w, bias = fit_logreg(Xs[~test], y[~test])
        s = Xs[test] @ w + bias
        a = auc(y[test], s)
        aucs.append(a)
    base_auc = auc(y, Xs @ fit_logreg(Xs, y)[0] + fit_logreg(Xs, y)[1])
    print(f"[2] 空间分块交叉验证：{len(aucs)} 块，AUC 平均 {np.mean(aucs):.3f} "
          f"（最低 {min(aucs):.3f}，最高 {max(aucs):.3f}）")

    # ---- 全量训练 ----
    w, bias = fit_logreg(Xs, y)
    full_auc = auc(y, Xs @ w + bias)
    print(f"[3] 全量训练 AUC：{full_auc:.3f}（0.5 = 瞎猜，1.0 = 完美）")

    print("\n[4] 特征权重（正 = 这个因素越强，越像该开店的地方）：")
    order = np.argsort(-np.abs(w))
    for i in order:
        print(f"    {FEATS[i]:<12} {w[i]:+.3f}")

    # ---- 和现有规则分对比 ----
    print("\n[5] 与现有规则分对比（同一批样本）：")
    base = se.city_baseline(city)
    sd_pool, sc_pool, _ = se._pools(base)
    rule = []
    for s in samples:
        p_d = se._percentile(sd_pool, s["需求强度800"])
        p_c = se._percentile(sc_pool, s["竞品聚簇800"])
        fit = se._dist_fit(s["最近同类km"])
        rule.append(0.60 * p_d + 0.25 * fit - 0.15 * p_c)
    rule = np.array(rule)
    print(f"    规则分 AUC      ：{auc(y, rule):.3f}")
    print(f"    训练模型 AUC    ：{full_auc:.3f}")

    # Top20 精度
    k = 20
    top = np.argsort(-(Xs @ w + bias))[:k]
    hit = int(y[top].sum())
    print(f"    模型 Top{k} 里真正有店：{hit}/{k}")
    top_rule = np.argsort(-rule)[:k]
    print(f"    规则 Top{k} 里真正有店：{int(y[top_rule].sum())}/{k}")

    model = {
        "city": city, "features": FEATS,
        "mean": mu.tolist(), "std": sd.tolist(),
        "weights": w.tolist(), "bias": float(bias),
        "auc_full": round(full_auc, 4),
        "auc_spatial_cv": round(float(np.mean(aucs)), 4),
        "n_pos": n_pos, "n_neg": n_neg,
        "trained_at": time.strftime("%Y-%m-%d %H:%M"),
    }
    out = DATA / f"site_model_{city}.json"
    for cand in (out, BASE / "site_model.json"):
        try:
            cand.write_text(json.dumps(model, ensure_ascii=False, indent=2),
                            encoding="utf-8")
            out = cand
            break
        except OSError:
            continue
    print(f"\n[6] 模型参数已保存：{out}")
    print(f"     特征 {len(FEATS)} 个，参数 {len(FEATS) + 1} 个，"
          f"耗时 {time.time() - t0:.1f}s")
    print("\n怎么看这些数字：")
    print("  · AUC 0.5 等于抛硬币；0.75 以上说明'这套特征真能区分该不该开'")
    print("  · 权重为正的特征，值越大越可能是门店所在位置")
    print("  · 模型 AUC 明显高于规则分，就说明'学出来的权重'比'人定的权重'好")
    return 0


if __name__ == "__main__":
    sys.exit(main())
