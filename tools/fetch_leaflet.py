# -*- coding: utf-8 -*-
"""下载 Leaflet（本地托管，避免页面依赖 CDN），并测试高德瓦片是否可用。

    python tools/fetch_leaflet.py
"""

import sys
from pathlib import Path

import requests

STATIC = Path(__file__).resolve().parent.parent / "web" / "static"
FILES = {
    "leaflet.js": "https://unpkg.com/leaflet@1.9.4/dist/leaflet.js",
    "leaflet.css": "https://unpkg.com/leaflet@1.9.4/dist/leaflet.css",
}
TILE = ("https://webrd01.is.autonavi.com/appmaptile"
        "?lang=zh_cn&size=1&scale=1&style=8&x=26766&y=14280&z=15")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/128.0.0.0"}


def main():
    STATIC.mkdir(parents=True, exist_ok=True)
    ok = True
    for name, url in FILES.items():
        try:
            r = requests.get(url, timeout=60, headers=UA)
            r.raise_for_status()
            (STATIC / name).write_bytes(r.content)
            print(f"✓ {name}  {len(r.content)} 字节")
        except Exception as exc:
            ok = False
            print(f"✗ {name}  下载失败：{type(exc).__name__}: {exc}")

    try:
        r = requests.get(TILE, timeout=30, headers=UA)
        print(f"高德瓦片：HTTP {r.status_code}  {len(r.content)} 字节  "
              f"{r.headers.get('Content-Type')}")
        if r.status_code != 200 or not r.content.startswith(b"\x89PNG"):
            print("  → 瓦片不可用（可能被限制），页面会退化为无底图")
    except Exception as exc:
        print(f"高德瓦片不可用：{type(exc).__name__}: {exc}")

    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
