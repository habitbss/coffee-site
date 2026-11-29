# -*- coding: utf-8 -*-
"""检查 Leaflet 版地图是否就位（本地静态文件 + 瓦片地址 + 点位）。"""
import re
import sys
import urllib.request

PORT = sys.argv[1] if len(sys.argv) > 1 else "5082"
BASE = f"http://127.0.0.1:{PORT}"


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=60) as r:
        return r.status, r.read(), r.headers.get("Content-Type", "")


html = get("/")[1].decode("utf-8")
checks = {
    "引入 leaflet.js": "/static/leaflet.js" in html,
    "引入 leaflet.css": "/static/leaflet.css" in html,
    "高德瓦片地址": "webrd0" in html and "appmaptile" in html,
    "地图容器": 'id="map"' in html,
    "点击回调": "map.on('click'" in html,
    "调 /api/site": "/api/site?city=" in html,
}
for k, v in checks.items():
    print(f"  {'OK  ' if v else 'FAIL'} {k}")

m = re.search(r"const POINTS = (\[.*?\]);", html, re.S)
print(f"  注入点位数：{m.group(1).count('[') // 2 if m else 0}")

for path, want in [("/static/leaflet.js", "javascript"),
                   ("/static/leaflet.css", "text/css")]:
    try:
        status, body, ctype = get(path)
        print(f"  {path} -> HTTP {status}  {len(body)} 字节  {ctype}  "
              f"{'OK' if status == 200 and want in ctype else 'FAIL'}")
    except Exception as exc:
        print(f"  {path} -> 失败 {exc}")

print("结论：", "通过" if all(checks.values()) else "未通过")
sys.exit(0 if all(checks.values()) else 1)
