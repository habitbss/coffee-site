# -*- coding: utf-8 -*-
"""生成一份演示数据（仅用于测试网页，不是真实抓取）。

    python tools/make_demo.py            生成 data/深圳_stores.csv、data/三亚_stores.csv
    python tools/make_demo.py --clean    删除演示数据
"""

import argparse
import csv
import random
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / "data"

BBOX = {
    "深圳": {"lng_min": 113.85, "lng_max": 114.35, "lat_min": 22.48, "lat_max": 22.80},
    "三亚": {"lng_min": 109.40, "lng_max": 109.72, "lat_min": 18.18, "lat_max": 18.36},
}
CENTERS = {
    "深圳": [(113.95, 22.54), (114.03, 22.53), (114.12, 22.55), (114.06, 22.62)],
    "三亚": [(109.51, 18.25), (109.62, 18.22), (109.68, 18.31)],
}
CHAINS = ["星巴克", "瑞幸", "Manner", "Cotti", "独立咖啡", "M Stand"]


def gen(city, n_coffee, others):
    rnd = random.Random(7 if city == "深圳" else 11)
    b = BBOX[city]
    rows = []

    def rand_point():
        cx, cy = rnd.choice(CENTERS[city])
        return (round(cx + rnd.gauss(0, 0.010), 6), round(cy + rnd.gauss(0, 0.008), 6))

    for i in range(n_coffee):
        lng, lat = rand_point()
        rows.append([city, f"C{i}", "咖啡", f"{rnd.choice(CHAINS)}-{i}", "050500",
                     "餐饮服务;咖啡厅", lng, lat, rnd.choice(["南山区", "福田区", "罗湖区"]),
                     rnd.choice(["科技园", "车公庙", "国贸", "海岸城"]),
                     rnd.choice(["4.2", "4.5", "4.8", ""]), rnd.choice(["18", "25", "32", "45", ""]), ""])
    for cat, cnt in others:
        for i in range(cnt):
            # 需求类设施也靠近中心，这样"点中心"能看到有人流、点郊区能看到空白
            lng, lat = rand_point()
            rows.append([city, f"{cat}{i}", cat, f"{cat}{i}", "", "", lng, lat,
                         "南山区", "", "", "", ""])
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--clean", action="store_true")
    args = ap.parse_args()

    head = ["city", "id", "category", "name", "typecode", "type", "lng", "lat",
            "adname", "business_area", "rating", "cost", "address"]
    targets = {
        "深圳": (520, [("写字楼", 520), ("地铁站", 60), ("商场", 90)]),
        "三亚": (150, [("酒店", 200), ("景区", 40), ("商场", 30)]),
    }

    for city, (n_coffee, others) in targets.items():
        path = DATA / f"{city}_stores.csv"
        if args.clean:
            if path.exists():
                path.unlink()
                print(f"已删除 {path.name}")
            continue
        DATA.mkdir(parents=True, exist_ok=True)
        rows = gen(city, n_coffee, others)
        with path.open("w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(head)
            w.writerows(rows)
        print(f"{city}: {len(rows)} 行 -> {path.name}")


if __name__ == "__main__":
    main()
