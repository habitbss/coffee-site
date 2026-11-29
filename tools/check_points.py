# -*- coding: utf-8 -*-
"""检查注入到页面的点位数与样例。"""
import json
import re
import sys
import urllib.request

PORT = sys.argv[1] if len(sys.argv) > 1 else "5083"
html = urllib.request.urlopen(f"http://127.0.0.1:{PORT}/", timeout=60).read().decode("utf-8")
m = re.search(r"const POINTS = (\[\[.*?\]\]);", html, re.S)
if not m:
    print("没有找到 POINTS")
    sys.exit(1)
points = json.loads(m.group(1))
print("点位数：", len(points))
from collections import Counter
print("按品类：", Counter(p[2] for p in points).most_common())
print("样例：", points[:3])
