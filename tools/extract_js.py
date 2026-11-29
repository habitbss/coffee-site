# -*- coding: utf-8 -*-
"""把页面里的 <script> 抽出来，做语法检查（定位 JS 报错）。

    python tools/extract_js.py http://127.0.0.1:5017/
然后：
    node --check web/_page.js
"""

import re
import sys
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent


def main():
    url = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5000/"
    html = urllib.request.urlopen(url, timeout=60).read().decode("utf-8", "replace")
    blocks = re.findall(r"<script[^>]*>(.*?)</script>", html, re.S)
    print(f"页面里 {len(blocks)} 个 <script> 块")
    out = BASE / "web" / "_page.js"
    out.write_text("\n\n".join(blocks), encoding="utf-8")
    print(f"已写出 {out}（共 {len(out.read_text(encoding='utf-8'))} 字符）")

    # 粗查几个关键点
    for name in ("function loadTop", "loadTop =", "topsort", "setInterval(loadTop"):
        print(f"  含 {name!r}: {name in html}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
