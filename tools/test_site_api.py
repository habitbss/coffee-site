# -*- coding: utf-8 -*-
"""测试 /api/site：在地图上取三个点，看评估是否合理。

    python tools/test_site_api.py           默认连 127.0.0.1:5079
    python tools/test_site_api.py 5000
"""

import json
import sys
import urllib.parse
import urllib.request

PORT = sys.argv[1] if len(sys.argv) > 1 else "5079"
CITY = "深圳"
POINTS = [
    ("中心 A（写字楼密集）", 114.030, 22.530),
    ("中心 B", 113.950, 22.540),
    ("郊区（空白）", 114.300, 22.750),
]


def main():
    print(f"服务端口：{PORT}")
    for name, lng, lat in POINTS:
        q = urllib.parse.urlencode({"city": CITY, "lng": lng, "lat": lat})
        url = f"http://127.0.0.1:{PORT}/api/site?{q}"
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                d = json.loads(r.read().decode("utf-8"))
        except Exception as exc:
            print(f"{name}: 请求失败 {type(exc).__name__}: {exc}")
            continue
        if not d.get("ok"):
            print(f"{name}: {d.get('error')}")
            continue
        print(f"\n{name}  ({lng}, {lat})")
        print(f"  结论：{d['level']}  {d['score'] * 100:.0f} 分")
        print(f"  需求：原始分 {d['demand']['raw']}  分位 {d['demand']['percentile']:.0%}")
        print(f"  竞争：{d['competition']['count']} 家  最近 {d['competition']['nearest_m']} m  "
              f"分位 {d['competition']['percentile']:.0%}")
        for x in d["reasons"]:
            print("   -", x)
    return 0


if __name__ == "__main__":
    sys.exit(main())
