# -*- coding: utf-8 -*-
"""选址评估：给一个经纬度，判断"这里适不适合开咖啡店"，并给出理由。

只用已有的 stores.csv（咖啡 + 地铁站/写字楼/商场/酒店/景区），不依赖外部服务。

评分（0~1，唯一的排序口径）：
  评分 = 0.60×需求分位 + 0.25×距离合适度 − 0.15×竞争分位
  再套硬规则：800m 内没有任何需求设施 → 0.05；离最近咖啡店 >1.5km → ≤0.45；
  >3km → ≤0.34。分档：≥0.65 推荐 / ≥0.50 可以开 / ≥0.35 谨慎 / 否则不建议。

另外两个指标只做参考、不混进评分（不同量纲硬加权既不可比，也容易埋 bug）：
  - Huff 市场空间：3km 内能覆盖多少需求、新店能抢到的份额、期望需求
  - 模型分：9 个特征经逻辑回归，输出"这个位置有多像已有门店"

"分位"只在**有人流的格子**里算（郊区和空地的需求是 0，混进来会让分位失去区分度）。
候选点扫描和单点评估都调用 point_metrics() / rule_score()，同一坐标的评分必然相同。
"""

import bisect
import csv
import math
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / "data"

BBOX = {
    "深圳": {"lng_min": 113.85, "lng_max": 114.35, "lat_min": 22.48, "lat_max": 22.80},
    "三亚": {"lng_min": 109.40, "lng_max": 109.72, "lat_min": 18.18, "lat_max": 18.36},
}

DEMAND_WEIGHT = {"地铁站": 3.0, "写字楼": 1.0, "商场": 2.0, "酒店": 1.5, "景区": 2.0}
CHAIN_WORDS = ["星巴克", "瑞幸", "luckin", "Manner", "Cotti", "库迪", "Tims",
               "Peet", "Seesaw", "M Stand", "Nowwa", "挪瓦", "Costa", "太平洋",
               "McCafe", "麦咖啡", "KFC", "肯德基", "幸运咖"]

R_DEMAND = 800      # 米：需求统计半径
R_COMP = 500        # 米：竞争统计半径

_cache: dict[str, tuple[float, list[dict]]] = {}
_base_cache: dict[str, tuple[float, dict]] = {}


# ---------------------------------------------------------------- 数据
def load(city: str) -> list[dict]:
    """按文件修改时间缓存：CSV 一更新，下次请求自动重读（保持"实时"）。"""
    path = DATA / f"{city}_stores.csv"
    mtime = path.stat().st_mtime if path.exists() else 0.0
    hit = _cache.get(city)
    if hit and hit[0] == mtime:
        return hit[1]

    rows = []
    if path.exists():
        with path.open(encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                try:
                    r["lng_f"] = float(r["lng"])
                    r["lat_f"] = float(r["lat"])
                except (TypeError, ValueError):
                    continue
                rows.append(r)
    _cache[city] = (mtime, rows)
    return rows


def clear_cache():
    _cache.clear()
    _base_cache.clear()
    _grids.clear()
    _scored_cache.clear()


def _dist_km(lng1, lat1, lng2, lat2) -> float:
    kx = 111.0 * math.cos(math.radians((lat1 + lat2) / 2))
    dx = (lng1 - lng2) * kx
    dy = (lat1 - lat2) * 111.0
    return math.hypot(dx, dy)


class Grid:
    """把点按 0.005° 分桶，查"附近 N 米"时只扫邻近几桶。

    不这么做的话：1 万多个点 × 1600 个网格 = 上千万次距离计算，点一次要等半分钟。
    """

    CELL = 0.005

    def __init__(self, rows):
        self.buckets: dict[tuple[int, int], list] = {}
        for r in rows:
            self.buckets.setdefault(self._key(r["lng_f"], r["lat_f"]), []).append(r)

    def _key(self, lng, lat):
        return (int(math.floor(lng / self.CELL)), int(math.floor(lat / self.CELL)))

    def near(self, lng, lat, radius_m):
        dlat = radius_m / 111000.0
        dlng = radius_m / (111000.0 * max(0.2, math.cos(math.radians(lat))))
        i0, i1 = self._key(lng - dlng, lat)[0], self._key(lng + dlng, lat)[0]
        j0, j1 = self._key(lng, lat - dlat)[1], self._key(lng, lat + dlat)[1]
        out = []
        for i in range(i0, i1 + 1):
            for j in range(j0, j1 + 1):
                for r in self.buckets.get((i, j), ()):
                    if _dist_km(lng, lat, r["lng_f"], r["lat_f"]) * 1000 <= radius_m:
                        out.append(r)
        return out

    def nearest_km(self, lng, lat, max_ring: int = 12):
        """一圈圈往外找最近点：找到后还要再扫一圈才能停。

        外环边角的点可能比内环边角的点更近，所以判停条件是
        best <= ring × 0.5km（0.5km 是网格边长，未扫的环至少再远 0.5km/环）。
        """
        if not self.buckets:
            return 5.0
        ci, cj = self._key(lng, lat)
        best = None
        for ring in range(0, max_ring + 1):
            for i in range(ci - ring, ci + ring + 1):
                for j in range(cj - ring, cj + ring + 1):
                    if max(abs(i - ci), abs(j - cj)) != ring:
                        continue          # 只看这一圈的边框
                    for r in self.buckets.get((i, j), ()):
                        d = _dist_km(lng, lat, r["lng_f"], r["lat_f"])
                        if best is None or d < best:
                            best = d
            if best is not None and best <= ring * 0.5:
                return best
        return best if best is not None else 5.0


_grids: dict[str, tuple[float, dict]] = {}


def grids(city: str) -> dict:
    """三类索引：全部、咖啡、需求设施（按数据时间缓存）。"""
    path = DATA / f"{city}_stores.csv"
    mtime = path.stat().st_mtime if path.exists() else 0.0
    hit = _grids.get(city)
    if hit and hit[0] == mtime:
        return hit[1]

    rows = load(city)
    coffee = [r for r in rows if r.get("category") == "咖啡"]
    demand = [r for r in rows if r.get("category") in DEMAND_WEIGHT]
    g = {"all": Grid(rows), "coffee": Grid(coffee), "demand": Grid(demand),
         "n_all": len(rows), "n_coffee": len(coffee), "n_demand": len(demand)}
    _grids[city] = (mtime, g)
    return g


def _percentile(values, v):
    """中位秩分位：大量相同值时不会被算成高分（0 需求不会变成 65 分位）。"""
    if not values:
        return 0.5
    less = sum(1 for x in values if x < v)
    equal = sum(1 for x in values if x == v)
    return (less + 0.5 * equal) / len(values)


def _pct_sorted(values, v):
    """同 _percentile，但要求 values 已排序；全城扫描时用它避免 O(n²)。"""
    if not values:
        return 0.5
    lo = bisect.bisect_left(values, v)
    hi = bisect.bisect_right(values, v)
    return (lo + 0.5 * (hi - lo)) / len(values)


def _level(score: float):
    if score >= 0.65:
        return "推荐", "#16a34a"
    if score >= 0.5:
        return "可以开", "#ca8a04"
    if score >= 0.35:
        return "谨慎", "#ea580c"
    return "不建议", "#dc2626"


# ---------------------------------------------------------------- 实时 Top 候选点
_scored_cache: dict[str, tuple[tuple, list, dict]] = {}

# ---------------------------------------------------------------- Huff 模型
# P_ij = (A_j / d_ij^β) / Σ_k (A_k / d_ik^β)
# 候选点能抢到多少需求，用它来重排 Top 候选点。
HUFF_BETA = 1.8          # 距离衰减：越大 = 越不愿意走远
HUFF_R_KM = 3.0          # 只看 3km 内的需求点和竞品（截断，控制计算量）
A_NEW = 4.0              # 新店吸引力代理（4.0 ≈ 评分 4 分的店）
A_DEFAULT = 4.0          # 已有店没有评分时的默认吸引力
A_CHAIN_BONUS = 1.15     # 连锁品牌吸引力加成
H_ADJ = 0.04             # 综合分里"市场空间"最多加减多少分
M_ADJ = 0.04             # 综合分里"相似度"最多加减多少分
CELL = 0.004             # 候选点扫描网格（约 440m）

_huff_cache: dict[str, tuple[float, list]] = {}


def _attractiveness(row) -> float:
    """吸引力 A_j：优先用评分，没有评分用默认值；连锁品牌加成。"""
    a = A_DEFAULT
    txt = (row.get("rating") or "").strip()
    try:
        val = float(txt)
        if 1.0 <= val <= 5.0:
            a = val
    except ValueError:
        pass
    name = (row.get("name") or "").lower()
    if any(w.lower() in name for w in CHAIN_WORDS):
        a *= A_CHAIN_BONUS
    return a


def huff_baseline(city: str) -> list[dict]:
    """每个需求点：坐标、权重 D_i、3km 内现有竞品的 Σ A_k/d^β。

    这是公式的分母。预先算好并按数据时间缓存，后面每个候选点只算自己的分子。
    """
    path = DATA / f"{city}_stores.csv"
    mtime = path.stat().st_mtime if path.exists() else 0.0
    hit = _huff_cache.get(city)
    if hit and hit[0] == mtime:
        return hit[1]

    rows = load(city)
    g = grids(city)
    pts = []
    for r in rows:
        cat = r.get("category")
        if cat not in DEMAND_WEIGHT:
            continue
        denom = 0.0
        for s in g["coffee"].near(r["lng_f"], r["lat_f"], HUFF_R_KM * 1000):
            d = max(_dist_km(r["lng_f"], r["lat_f"], s["lng_f"], s["lat_f"]), 0.05)
            denom += _attractiveness(s) / d ** HUFF_BETA
        pts.append({"lng": r["lng_f"], "lat": r["lat_f"],
                    "w": float(DEMAND_WEIGHT[cat]), "denom": denom})
    _huff_cache[city] = (mtime, pts)
    return pts


def huff_share(city: str, lng: float, lat: float,
               beta: float = HUFF_BETA, a_new: float = A_NEW) -> dict | None:
    """候选点开一家新店的 Huff 结果。

    share    = 能抢到"覆盖范围内需求"的百分比（0~1）
    expected = 期望抢到的需求单位（Σ D_i × P_i，绝对值，越大市场越大）
    """
    pts = huff_baseline(city)
    if not pts:
        return None
    cap = covered = 0.0
    for p in pts:
        d = max(_dist_km(lng, lat, p["lng"], p["lat"]), 0.05)
        if d > HUFF_R_KM:
            continue
        covered += p["w"]
        num = a_new / d ** beta
        cap += p["w"] * (num / (p["denom"] + num))
    if covered <= 0:
        return None
    # 同类店铺数量：用来给份额一个"参照值"（均值 ≈ 1/(N+1)）
    n_comp = len(grids(city)["coffee"].near(lng, lat, HUFF_R_KM * 1000))
    return {"share": cap / covered, "expected": cap, "covered": covered,
            "n_comp_3km": n_comp, "avg_share": 1.0 / (n_comp + 1),
            "beta": beta, "a_new": a_new}


def _dist_fit(km: float) -> float:
    """离最近同类店多远算合适（0~1）。

    原来用"空档分位"：越远越好。这会把候选点推向城市边缘的空白地——
    实际开店不是越偏越好：
      < 150m  正面对打，不推荐
      150-800m 最理想（既有客流聚集，又不至于贴身竞争）
      800m-2km 可接受，越远越可能是没需求的片区
      > 3km   基本没人流
    """
    if km < 0.15:
        return 0.20
    if km <= 0.8:
        return 0.70 + 0.30 * (km - 0.15) / 0.65
    if km <= 2.0:
        return 1.00 - 0.45 * (km - 0.8) / 1.2
    if km <= 3.0:
        return 0.55 - 0.35 * (km - 2.0) / 1.0
    return 0.15


def _pools(base: dict) -> tuple[list, list, list]:
    """分位数的参照集：只用"有人流"的格子。

    为什么：整个 bbox 里大部分格子需求是 0（郊区/海面/山地），
    拿它们当参照，会让"需求分位 0.97"这种值失去区分度，
    所有候选点的分数挤在 0.45 左右，『推荐』档位永远摸不到。
    """
    demands = base.get("demand") or [0]
    zeros = [i for i, d in enumerate(demands) if d > 0]
    if len(zeros) >= 20:
        sd = sorted(demands[i] for i in zeros)
        sc = sorted(base["comp"][i] for i in zeros) or sorted(base["comp"])
        sn = sorted(base["nearest"][i] for i in zeros) or sorted(base["nearest"])
        return sd, sc, sn
    return sorted(demands), sorted(base["comp"]), sorted(base["nearest"])


FEATS = ["地铁800", "写字楼800", "商场800", "酒店800", "景区800",
         "需求强度800", "需求强度1500", "竞品聚簇800", "最近同类km"]

_model_cache: dict[str, tuple[float, dict]] = {}


def load_model(city: str) -> dict | None:
    """读训练好的模型参数（data/site_model_<城市>.json）；文件变了自动重读。"""
    path = DATA / f"site_model_{city}.json"
    if not path.exists():
        return None
    mtime = path.stat().st_mtime
    hit = _model_cache.get(city)
    if hit and hit[0] == mtime:
        return hit[1]
    try:
        import json
        model = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if model.get("features") != FEATS:
        return None                     # 特征对不上（老模型），宁可不给分
    _model_cache[city] = (mtime, model)
    return model


def site_features(city: str, lng: float, lat: float,
                  exclude_near_m: float | None = None) -> list[float]:
    """9 个特征，与训练时完全同一套算法（避免"训练和上线不一致"）。"""
    g = grids(city)
    cnt = {c: 0 for c in DEMAND_WEIGHT}
    w800 = 0.0
    for r in g["demand"].near(lng, lat, 800):
        c = r["category"]
        if c in cnt:
            cnt[c] += 1
            w800 += DEMAND_WEIGHT[c]
    w1500 = sum(DEMAND_WEIGHT[r["category"]]
                for r in g["demand"].near(lng, lat, 1500)
                if r["category"] in DEMAND_WEIGHT)

    cluster, nearest = 0, 3.0
    for s in g["coffee"].near(lng, lat, 1500):
        d = _dist_km(lng, lat, s["lng_f"], s["lat_f"])
        if exclude_near_m is not None and d * 1000 <= exclude_near_m:
            continue                    # 这家就是样本自己（正样本），不算竞品
        if d <= 0.8:
            cluster += 1
        nearest = min(nearest, d)
    return [cnt["地铁站"], cnt["写字楼"], cnt["商场"], cnt["酒店"], cnt["景区"],
            w800, w1500, cluster, round(nearest, 3)]


def model_prob(city: str, lng: float, lat: float) -> float | None:
    """模型给出"这个位置像不像该开店的地方"（0~1）；没有模型时返回 None。"""
    model = load_model(city)
    if not model:
        return None
    f = site_features(city, lng, lat)
    z = float(model["bias"])
    for i, v in enumerate(f):
        sd = model["std"][i] or 1.0
        z += model["weights"][i] * ((v - model["mean"][i]) / sd)
    return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, z))))


# ---------------------------------------------------------------- 评分（唯一口径）
def point_metrics(city: str, lng: float, lat: float, g: dict | None = None,
                  sd: list | None = None, sc: list | None = None) -> dict:
    """一个坐标的全部规则指标；候选点扫描和单点评估共用，保证口径一致。"""
    if g is None:
        g = grids(city)
    if sd is None or sc is None:
        sd, sc, _ = _pools(city_baseline(city))
    near_d = g["demand"].near(lng, lat, R_DEMAND)
    by_cat: dict[str, int] = {}
    for r in near_d:
        c = r["category"]
        by_cat[c] = by_cat.get(c, 0) + 1
    demand_raw = sum(DEMAND_WEIGHT[c] * n for c, n in by_cat.items())
    near_c = g["coffee"].near(lng, lat, R_COMP)
    nearest_km = g["coffee"].nearest_km(lng, lat)
    return {
        "by_cat": by_cat,
        "demand_raw": demand_raw,
        "demand_count": len(near_d),
        "comp_count": len(near_c),
        "near_comp": near_c,
        "nearest_km": nearest_km,
        "p_demand": _pct_sorted(sd, demand_raw) if demand_raw > 0 else 0.0,
        "p_comp": _pct_sorted(sc, len(near_c)),
    }


def rule_score(p_demand: float, p_comp: float, nearest_km: float,
               demand_raw: float) -> tuple[float, float]:
    """评分公式（唯一实现）。返回 (最终分, 未加硬规则的规则分)。"""
    rule = 0.60 * p_demand + 0.25 * _dist_fit(nearest_km) - 0.15 * p_comp
    score = rule
    if demand_raw <= 0:
        score = 0.05                      # 一个人流设施都没有，不能靠分位糊过去
    elif nearest_km > 3:
        score = min(score, 0.34)          # 3km 内没有同类：多半是没需求
    elif nearest_km > 1.5:
        score = min(score, 0.45)          # 1.5km 内没有同类：先确认人流
    return max(0.0, min(1.0, score)), max(0.0, min(1.0, rule))


def huff_adjust(share: float, avg_share: float) -> float:
    """市场空间修正：新店份额相对"周边同行平均份额"的差距，折成 ±H_ADJ。

    share/avg - 1 > 0：这家新店比同行更能抢客（3km 内供给没饱和），加分；
    < 0：3km 内店多、抢不过平均，减分。只做小幅修正，不让它盖过基础分。
    """
    if not share or not avg_share:
        return 0.0
    return H_ADJ * max(-1.0, min(1.0, share / avg_share - 1.0))


def model_adjust(prob: float | None) -> float:
    """相似度修正：训练集正负样本约 1:2，所以 1/3 是"像不像门店"的分界。

    prob = 1/3 → 0；越接近 1 最多 +M_ADJ；越接近 0 最多 -M_ADJ。
    """
    if prob is None:
        return 0.0
    return M_ADJ * max(-1.0, min(1.0, (prob - 1 / 3) / (2 / 3)))


def composite_score(rule: float, huff: dict | None, prob: float | None,
                    demand_raw: float, nearest_km: float) -> tuple[float, dict]:
    """综合分 = 基础分 + 市场空间修正 + 相似度修正。

    基础分（需求/距离/竞争）仍是主体；两个辅助信号各自最多 ±0.04，
    只用来打破基础分接近时的平局，不会把量纲拉变形。
    硬规则（没人流、太偏）在最后再兜一次底。
    """
    # 先把三项各自四舍五入到 3 位再相加：列表分与弹窗拆解严格对得上，不会差 0.001
    base = round(rule, 3)
    adj_h = round(huff_adjust(huff["share"], huff["avg_share"]), 3) if huff else 0.0
    adj_m = round(model_adjust(prob), 3)
    score = base + adj_h + adj_m
    if demand_raw <= 0:
        score = 0.05
    elif nearest_km > 3:
        score = min(score, 0.34)
    elif nearest_km > 1.5:
        score = min(score, 0.45)
    return round(max(0.0, min(1.0, score)), 3), {
        "base": base,
        "huff": adj_h,
        "model": adj_m,
    }


def _scan_rules(city: str, cell: float, min_demand_pct: float,
                min_score: float) -> list[dict]:
    """只算基础分（快），作为综合分的候选池。"""
    rows = load(city)
    bbox = BBOX.get(city)
    if not rows or not bbox:
        return []

    g = grids(city)
    sd, sc, _ = _pools(city_baseline(city))
    cands = []
    lng = bbox["lng_min"]
    while lng <= bbox["lng_max"]:
        lat = bbox["lat_min"]
        while lat <= bbox["lat_max"]:
            pi, pa = round(lng, 6), round(lat, 6)   # 列表和单点评分用同一坐标
            m = point_metrics(city, pi, pa, g=g, sd=sd, sc=sc)
            if m["demand_raw"] <= 0 or m["p_demand"] < min_demand_pct:
                lat += cell
                continue
            score, rule = rule_score(m["p_demand"], m["p_comp"],
                                     m["nearest_km"], m["demand_raw"])
            if round(score, 3) >= min_score:
                cands.append({"lng": pi, "lat": pa,
                              "score_base": round(rule, 3),
                              "demand": round(m["demand_raw"], 1),
                              "comp": m["comp_count"],
                              "nearest_m": round(m["nearest_km"] * 1000)})
            lat += cell
        lng += cell
    cands.sort(key=lambda x: -x["score_base"])
    return cands


def _scored(city: str, cell: float = CELL, min_demand_pct: float = 0.5,
            min_score: float = 0.3) -> tuple[list[dict], dict]:
    """全城候选 + 综合分，按数据/模型 mtime 缓存。

    为什么要全量算：排序、档位统计、点击弹窗必须同一口径；只给 Top10 算
    会让"列表分"和"单点分"再次分叉。代价是首次请求几秒（深圳约 2770 个
    候选），之后读写缓存；CSV 或模型一变自动重算。
    """
    path = DATA / f"{city}_stores.csv"
    mtime = path.stat().st_mtime if path.exists() else 0.0
    mpath = DATA / f"site_model_{city}.json"
    mmtime = mpath.stat().st_mtime if mpath.exists() else 0.0
    key = (cell, min_demand_pct, min_score, mtime, mmtime)
    hit = _scored_cache.get(city)
    if hit and hit[0] == key:
        return hit[1], hit[2]

    cands = _scan_rules(city, cell, min_demand_pct, min_score)
    has_model = load_model(city) is not None
    for c in cands:
        h = huff_share(city, c["lng"], c["lat"])
        p = model_prob(city, c["lng"], c["lat"]) if has_model else None
        final, detail = composite_score(c["score_base"], h, p,
                                        c["demand"], c["nearest_m"] / 1000.0)
        level, colour = _level(final)
        c.update({
            "score": final,
            "score_detail": detail,
            "huff_share": round(h["share"], 4) if h else None,
            "huff_expected": round(h["expected"], 2) if h else 0.0,
            "huff_avg": round(h["avg_share"], 4) if h else None,
            "comp_3km": h["n_comp_3km"] if h else None,
            "model_prob": round(p, 4) if p is not None else None,
            "level": level,
            "colour": colour,
        })

    # 修正后可能跌破候选线（例如相似度扣分），统一按最终分再筛一次
    cands = [c for c in cands if c["score"] >= min_score]
    cands.sort(key=lambda x: -x["score"])

    dist: dict[str, int] = {"推荐": 0, "可以开": 0, "谨慎": 0, "不建议": 0}
    for c in cands:
        dist[c["level"]] += 1
    stats = {"n": len(cands), **dist}
    _scored_cache[city] = (key, cands, stats)
    return cands, stats


def candidate_stats(city: str) -> dict:
    """候选池的档位分布：全城筛出多少个点、其中各档几个。

    为什么需要它：Top10 本身就是"最好的 10 个"，所以里面几乎不会有"不建议"。
    真正说明稀缺性的是这个统计：例如"60 个候选里只有 3 个达到推荐线"。
    """
    _, stats = _scored(city)
    return stats


def top_candidates(city: str, n: int = 10, cell: float = CELL,
                   min_gap_m: float = 800, min_demand_pct: float = 0.5,
                   min_score: float = 0.3, sort_by: str = "rule") -> list[dict]:
    """全城扫格子，挑出综合分最高的 n 个候选点（点之间至少隔 min_gap_m）。

    综合分 = 基础分 + 市场空间修正(±0.04) + 相似度修正(±0.04)，
    与 evaluate() 调同一个 composite_score，所以列表分 = 点击后的分。

    候选池只保留基础分 >= min_score 的点（默认 0.3），综合分可能再筛一次。
    按模型排序时直接用已经算好的 model_prob，不再有"只算前 200 名"的近似。
    """
    cands, _ = _scored(city, cell, min_demand_pct, min_score)
    if sort_by == "model":
        cands = sorted(cands, key=lambda x: (-(x.get("model_prob") or 0), -x["score"]))

    picked: list[dict] = []
    for c in cands:
        if all(_dist_km(c["lng"], c["lat"], p["lng"], p["lat"]) * 1000 >= min_gap_m
               for p in picked):
            picked.append({**c, "rank": len(picked) + 1})
        if len(picked) >= n:
            break
    return picked


# ---------------------------------------------------------------- 全城基准（分位数）
def city_baseline(city: str, cell: float = 0.01) -> dict:
    """把城市划成网格，算每个格子的需求/竞争，作为分位参照（按数据时间缓存）。"""
    path = DATA / f"{city}_stores.csv"
    mtime = path.stat().st_mtime if path.exists() else 0.0
    hit = _base_cache.get(city)
    if hit and hit[0] == mtime:
        return hit[1]

    rows = load(city)
    bbox = BBOX.get(city)
    if not rows or not bbox:
        return {"demand": [0], "comp": [0], "nearest": [1.0], "n": 0}

    g = grids(city)
    coffee_all = [r for r in rows if r.get("category") == "咖啡"]

    demands, comps, nears = [], [], []
    lng = bbox["lng_min"]
    while lng <= bbox["lng_max"]:
        lat = bbox["lat_min"]
        while lat <= bbox["lat_max"]:
            d = sum(DEMAND_WEIGHT[r["category"]] for r in g["demand"].near(lng, lat, R_DEMAND))
            c = len(g["coffee"].near(lng, lat, R_COMP))
            if coffee_all:
                nearest = min(_dist_km(lng, lat, x["lng_f"], x["lat_f"]) for x in coffee_all)
            else:
                nearest = 5.0
            demands.append(d)
            comps.append(c)
            nears.append(nearest)
            lat += cell
        lng += cell
    result = {"demand": demands, "comp": comps, "nearest": nears, "n": len(demands)}
    _base_cache[city] = (mtime, result)
    return result


# ---------------------------------------------------------------- 单点评估

def evaluate(city: str, lng: float, lat: float) -> dict:
    """评估一个点：与 top_candidates 调同一个 composite_score，分数必然一致。"""
    rows = load(city)
    bbox = BBOX.get(city)
    if not rows:
        return {"ok": False, "error": f"{city} 还没有数据，先跑一次采集。"}
    if bbox and not (bbox["lng_min"] <= lng <= bbox["lng_max"]
                     and bbox["lat_min"] <= lat <= bbox["lat_max"]):
        return {"ok": False, "error": "这个点不在研究范围内，请在城市区域内点击。"}

    m = point_metrics(city, lng, lat)
    _, rule = rule_score(m["p_demand"], m["p_comp"], m["nearest_km"],
                         m["demand_raw"])
    huff = huff_share(city, lng, lat)
    prob = model_prob(city, lng, lat)
    model = load_model(city)
    score, detail = composite_score(round(rule, 3), huff, prob, m["demand_raw"],
                                    m["nearest_km"])
    level, colour = _level(score)

    comp_chain = sum(1 for r in m["near_comp"]
                     if any(w.lower() in (r.get("name") or "").lower()
                            for w in CHAIN_WORDS))
    comp_rating = [float(r["rating"]) for r in m["near_comp"]
                   if (r.get("rating") or "").strip().replace(".", "").isdigit()]

    reasons = []
    if m["demand_raw"] > 0:
        units = {"地铁站": "个", "写字楼": "栋", "商场": "家", "酒店": "家", "景区": "个"}
        parts = [f"{n} {units.get(cat, '个')}{cat}" for cat, n in
                 sorted(m["by_cat"].items(), key=lambda x: -DEMAND_WEIGHT[x[0]])]
        top_pct = max(1, round((1 - m["p_demand"]) * 100))
        reasons.append(f"附近 800 米有 {'、'.join(parts)}，人气排全城前 {top_pct}%。")
    else:
        reasons.append("附近 800 米没有地铁、写字楼、商场，几乎没有人流来源。")

    if m["comp_count"] == 0:
        reasons.append(f"500 米内没有其他咖啡店，最近一家在 "
                       f"{m['nearest_km'] * 1000:.0f} 米外。")
    else:
        chain = f"，其中 {comp_chain} 家是连锁品牌" if comp_chain else ""
        reasons.append(f"500 米内已有 {m['comp_count']} 家咖啡店{chain}，"
                       f"最近一家 {m['nearest_km'] * 1000:.0f} 米。")

    if m["nearest_km"] < 0.15:
        reasons.append("离同行太近，基本是正面抢客，除非产品很有特色，否则不建议。")
    elif m["nearest_km"] > 2:
        reasons.append("最近一家店在 2 公里外，周围可能人气不足，开之前最好去现场看看。")
    else:
        reasons.append("和同行保持着合适的距离，既能借到咖啡客，又不用贴身打价格战。")

    if comp_rating:
        avg = sum(comp_rating) / len(comp_rating)
        reasons.append(f"周边咖啡店平均评分 {avg:.1f}，"
                       f"{'对手口碑较强，需要做出差异化' if avg >= 4.5 else '对手口碑一般，可以靠品质切入'}。")

    if huff and huff["avg_share"] > 0:
        ratio = huff["share"] / huff["avg_share"]
        n3 = huff["n_comp_3km"]
        if n3 <= 2:
            reasons.append(f"3 公里内只有 {n3} 家咖啡店，新店能覆盖大部分客流，市场空间很大。")
        elif ratio >= 1.25:
            reasons.append(f"3 公里内有 {n3} 家咖啡店，但新店离人流更近，"
                           f"预计能抢到的客流比同行平均多 {(ratio - 1) * 100:.0f}%，空间还没饱和。")
        elif ratio <= 0.75:
            reasons.append(f"3 公里内有 {n3} 家咖啡店，新店预计只能抢到同行平均的 "
                           f"{ratio * 100:.0f}%，抢客会比较吃力。")
        else:
            reasons.append(f"3 公里内有 {n3} 家咖啡店，新店能抢到的客流和同行平均差不多。")

    return {
        "ok": True,
        "city": city,
        "lng": lng,
        "lat": lat,
        "score": score,
        "score_base": round(rule, 3),
        "score_detail": detail,
        "model_prob": (round(prob, 4) if prob is not None else None),
        "model": ({"n_pos": model.get("n_pos"), "n_neg": model.get("n_neg"),
                   "auc": model.get("auc_full"),
                   "auc_spatial_cv": model.get("auc_spatial_cv"),
                   "trained_at": model.get("trained_at")} if model else None),
        "huff": ({"share": round(huff["share"], 3),
                  "expected": round(huff["expected"], 2),
                  "covered": round(huff["covered"], 1),
                  "avg_share": round(huff["avg_share"], 4),
                  "n_comp_3km": huff["n_comp_3km"],
                  "beta": huff["beta"], "a_new": huff["a_new"]} if huff else None),
        "level": level,
        "colour": colour,
        "demand": {
            "counts": m["by_cat"],
            "raw": round(m["demand_raw"], 1),
            "percentile": round(m["p_demand"], 3),
        },
        "competition": {
            "count": m["comp_count"],
            "chain": comp_chain,
            "nearest_m": round(m["nearest_km"] * 1000),
            "percentile": round(m["p_comp"], 3),
            "avg_rating": (round(sum(comp_rating) / len(comp_rating), 2)
                           if comp_rating else None),
        },
        "reasons": reasons,
        "baseline_cells": city_baseline(city)["n"],
    }
