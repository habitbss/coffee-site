# -*- coding: utf-8 -*-
"""用高德开放平台 Web 服务 v5 抓深圳/三亚 POI，生成与现有 data/ 相同结构的原始表和门店表。

为什么按"区县 × 单个 typecode"搜：
    高德个人 Key 对单个查询最多只返回约 200–225 条（周边搜索 8 页、关键词搜索 9 页），
    把多个 typecode 合并成一次查询、或按整个区县搜，都会在 225 条处被截断。
    这里把每个品类拆成单个 typecode、按区县分别查，每一份都能吃满 225 条，
    再按 POI id 去重，能在不爆配额的前提下尽量拿全。

用法（在 coffe_site/ 下）：
    python -u tools/crawl_amap.py --city 深圳
    python -u tools/crawl_amap.py --city 三亚
    python -u tools/crawl_amap.py --city all --refresh

Key：环境变量 AMAP_KEY > 项目根目录 .amap_key。
输出（不覆盖旧文件）：
    data/{city}_poi_raw_new.jsonl
    data/{city}_stores_new.csv
确认新数据没问题后，再由人工替换正式文件。
配额保护：默认最多 3000 次请求；默认 0.5 秒/次；断点缓存可续跑。
"""
import argparse
import csv
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / "data"
CACHE = DATA / "_amap_cache" / "district"

CITY = {
    "深圳": {
        "adcode": "440300",
        # 含宝安西部的沙井/松岗、东部的深汕合作区不在高德深圳 POI 里，这里按实际市域放宽
        "bbox": (113.70, 114.65, 22.40, 22.90),
        "cats": ["咖啡", "地铁站", "写字楼", "商场"],
    },
    "三亚": {
        "adcode": "460200",
        # 含崖州区（109.1x）和海棠湾，原 109.40 下限会把崖州整片丢掉
        "bbox": (109.10, 109.85, 18.10, 18.50),
        "cats": ["咖啡", "酒店", "景区", "商场"],
    },
}

CAT_TYPES = {
    "咖啡": ["050500", "050501", "050502", "050503", "050504"],
    "地铁站": ["150500"],
    "写字楼": ["120200", "120201", "120202", "120203"],
    "商场": ["060100", "060101", "060102", "060103", "060200", "060400"],
    "酒店": ["100000", "100100", "100101", "100102", "100103",
             "100200", "100300", "100400", "100500"],
    "景区": ["110000", "110100", "110200", "110201", "110202", "110203",
             "110204", "110205", "110206", "110207", "110208", "110209",
             "110210", "110211", "110212", "110213", "110214", "110215"],
}

COFFEE_BAD = ("咖啡培训", "咖啡学院", "咖啡豆", "咖啡机", "咖啡器具",
              "咖啡设备", "咖啡原料", "咖啡批发", "咖啡烘焙工厂", "咖啡馆装修")

MAX_PAGES = 9          # 关键词搜索单个查询最多 9 页（实测第 10 页为空）
PAGE_SIZE = 25


def read_key():
    key = os.environ.get("AMAP_KEY", "").strip()
    if not key:
        p = BASE / ".amap_key"
        if p.exists():
            key = p.read_text(encoding="utf-8").strip()
    if not key:
        sys.exit("缺少 AMAP_KEY：请把高德 Web 服务 Key 写进 %s" % (BASE / ".amap_key"))
    return key


def get_json(key, url, params, cache_path, refresh=False):
    if cache_path.exists() and not refresh:
        return json.loads(cache_path.read_text(encoding="utf-8")), False
    full = url + "?" + urllib.parse.urlencode(dict(params, key=key))
    last = None
    for attempt in range(6):
        try:
            with urllib.request.urlopen(full, timeout=30) as r:
                d = json.loads(r.read().decode("utf-8"))
        except Exception as e:
            last = e
            if attempt == 5:
                raise RuntimeError("网络错误：%s" % last)
            time.sleep(1.5 * (attempt + 1))
            continue
        code = str(d.get("infocode"))
        if str(d.get("status")) == "1":
            break
        if code in ("10004", "10045", "10021") and attempt < 5:
            wait = 10 * (attempt + 1)
            print("  限流/配额提示 %s，等 %ds 重试 %d/5" % (code, wait, attempt + 1), flush=True)
            time.sleep(wait)
            continue
        raise RuntimeError("高德返回失败：%s | %s" % (d.get("info"), code))
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    return d, True


def districts(key, city, refresh=False):
    cache = CACHE / city / "_districts.json"
    d, _ = get_json(key, "https://restapi.amap.com/v3/config/district",
                    {"keywords": city + "市", "subdistrict": "1", "extensions": "base"},
                    cache, refresh)
    out = []
    for top in d.get("districts", []):
        for s in top.get("districts", []):
            if s.get("adcode") and s.get("name"):
                out.append((s["name"], s["adcode"]))
    return out or [(city, CITY[city]["adcode"])]


def categorize(poi):
    tc = (poi.get("typecode") or "").split("|")[0]
    name = poi.get("name") or ""
    if tc.startswith("0505"):
        return None if any(w in name for w in COFFEE_BAD) else "咖啡"
    if tc == "150500":
        return "地铁站"
    if tc.startswith("1202"):
        return "写字楼"
    # 0606xx 是家居建材/专卖店，不是商场；只有 0601xx（购物中心/商场/超市）和 060200/060400 算
    if tc.startswith("0601") or tc in ("060000", "060200", "060400"):
        return "商场"
    if tc.startswith("100"):
        return "酒店"
    if tc.startswith("110"):
        return "景区"
    return None


def parse_loc(poi):
    try:
        lng, lat = (poi.get("location") or "").split(",")[:2]
        return float(lng), float(lat)
    except Exception:
        return None, None


def in_bbox(city, lng, lat):
    lng_min, lng_max, lat_min, lat_max = CITY[city]["bbox"]
    return lng_min <= lng <= lng_max and lat_min <= lat <= lat_max


def crawl(city, cats, max_calls, sleep_s, refresh):
    key = read_key()
    subs = districts(key, city, refresh)
    print("[%s] 区县：%s" % (city, "、".join("%s(%s)" % x for x in subs)), flush=True)

    seen, calls, aborted = {}, 0, False
    for dname, adcode in subs:
        for cat in cats:
            got = 0
            for tc in CAT_TYPES[cat]:
                for page in range(1, MAX_PAGES + 1):
                    if calls >= max_calls:
                        aborted = True
                        break
                    cache = CACHE / city / ("%s_%s_p%02d.json" % (adcode, tc, page))
                    d, used = get_json(
                        key, "https://restapi.amap.com/v5/place/text",
                        {"types": tc, "region": adcode, "city_limit": "true",
                         "page_size": str(PAGE_SIZE), "page_num": str(page),
                         "show_fields": "business"},
                        cache, refresh)
                    if used:
                        calls += 1
                        time.sleep(sleep_s)
                    batch = d.get("pois", [])
                    for p in batch:
                        lng, lat = parse_loc(p)
                        if lng is None or not in_bbox(city, lng, lat):
                            continue
                        c = categorize(p)
                        if c != cat:
                            continue
                        pid = p.get("id")
                        if pid and pid not in seen:
                            seen[pid] = (c, p)
                            got += 1
                    if len(batch) < PAGE_SIZE:
                        break
                if aborted:
                    break
            print("  %-4s %-4s 新增 %4d（累计 %d，请求 %d）"
                  % (dname, cat, got, len(seen), calls), flush=True)
        if aborted:
            break
    return seen, calls, aborted


def write_outputs(city, seen):
    DATA.mkdir(exist_ok=True)
    raw_path = DATA / ("%s_poi_raw_new.jsonl" % city)
    with raw_path.open("w", encoding="utf-8") as f:
        for cat, p in seen.values():
            row = dict(p)
            row["_cat"] = cat
            lng, lat = parse_loc(p)
            row["_cell"] = [round(lng // 0.004 * 0.004, 3), round(lat // 0.004 * 0.004, 3)]
            if row.get("business_area") is None:
                row["business_area"] = ""
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    print("写出 %s（%d 条）" % (raw_path, len(seen)))


def build_stores(city, raw_path=None):
    raw_path = raw_path or (DATA / ("%s_poi_raw_new.jsonl" % city))
    out_path = DATA / ("%s_stores_new.csv" % city)
    cols = ["city", "id", "category", "name", "typecode", "type",
            "lng", "lat", "adname", "business_area", "rating", "cost", "address"]
    rows, dropped, seen_key = [], 0, set()
    paused = 0
    with raw_path.open(encoding="utf-8") as f:
        for line in f:
            p = json.loads(line)
            lng, lat = parse_loc(p)
            if lng is None or not in_bbox(city, lng, lat):
                dropped += 1
                continue
            cat = categorize(p)   # 以 typecode 重新判定，避免早期把 0606xx 误算成商场
            if not cat or cat not in CITY[city]["cats"]:
                dropped += 1
                continue
            name = (p.get("name") or "").strip()
            if "暂停营业" in name:
                # 高德把营业状态写在店名里；闭店不再作为门店/竞品参与建模，原始 jsonl 仍保留
                paused += 1
                continue
            key = (name, round(lng, 5), round(lat, 5))
            if key in seen_key:
                dropped += 1
                continue
            seen_key.add(key)
            biz = p.get("business") or {}
            rows.append({
                "city": city, "id": p.get("id", ""), "category": cat, "name": name,
                "typecode": p.get("typecode", ""), "type": p.get("type", ""),
                "lng": "%.6f" % lng, "lat": "%.6f" % lat,
                "adname": p.get("adname", ""),
                "business_area": biz.get("business_area", "") if isinstance(biz, dict) else "",
                "rating": biz.get("rating", "") if isinstance(biz, dict) else "",
                "cost": biz.get("cost", "") if isinstance(biz, dict) else "",
                "address": p.get("address", ""),
            })
    with out_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    print("写出 %s（%d 行，丢弃 %d）" % (out_path, len(rows), dropped))
    for c in ("咖啡", "地铁站", "写字楼", "商场", "酒店", "景区"):
        n = sum(1 for r in rows if r["category"] == c)
        if n or c in CITY[city]["cats"]:
            print("  %-4s %5d" % (c, n))
    print("  已剔除“暂停营业”：%d" % paused)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--city", default="all", choices=["深圳", "三亚", "all"])
    ap.add_argument("--cats", default="", help="默认按城市配置；可逗号分隔覆盖")
    ap.add_argument("--max-calls", type=int, default=3000)
    ap.add_argument("--sleep", type=float, default=0.5)
    ap.add_argument("--refresh", action="store_true", help="忽略缓存重新请求")
    ap.add_argument("--build-only", action="store_true", help="只用已有 jsonl 生成 CSV")
    args = ap.parse_args()

    cities = list(CITY) if args.city == "all" else [args.city]
    for c in cities:
        if args.build_only:
            build_stores(c)
            continue
        cats = [x.strip() for x in args.cats.split(",") if x.strip()] or CITY[c]["cats"]
        try:
            seen, calls, aborted = crawl(c, cats, args.max_calls, args.sleep, args.refresh)
        except RuntimeError as e:
            print("!! 抓取中断：%s" % e, flush=True)
            continue
        if not seen:
            print("[%s] 没有抓到数据" % c, flush=True)
            continue
        write_outputs(c, seen)
        build_stores(c)
        print("[%s] 完成：%d 条，%d 次新请求%s"
              % (c, len(seen), calls, "（提前停止）" if aborted else ""), flush=True)


if __name__ == "__main__":
    main()
