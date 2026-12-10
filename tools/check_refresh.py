# -*- coding: utf-8 -*-
"""检查刷新/重置相关的常量是否生效（改完配置跑一下）。

    python tools/check_refresh.py
"""

import re
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
SRC = (BASE / "web" / "server.py").read_text(encoding="utf-8")


def num(name: str) -> str:
    m = re.search(rf"^{name}\s*=\s*(\d+)", SRC, re.M)
    return m.group(1) if m else "❌ 未定义"


def main():
    ok = True
    refresh = num("REFRESH_SECONDS")
    page_refresh = num("PAGE_REFRESH_SECONDS")

    print(f"REFRESH_SECONDS      = {refresh} 秒   （候选点列表刷新，不重置地图）")
    print(f"PAGE_REFRESH_SECONDS = {page_refresh} 秒 （整页重载，会重置地图）")

    checks = [
        ("候选点间隔 86400 秒（24 小时）", refresh == "86400"),
        ("整页重载 86400 秒（24 小时）", page_refresh == "86400"),
        ("meta 用的是 PAGE_REFRESH_SECONDS", "content=\"{PAGE_REFRESH_SECONDS}\"" in SRC),
        ("启动脚本用 REFRESH_SECONDS*1000", "REFRESH_SECONDS * 1000" in SRC),
        ("列表启动独立成块（leaflet 挂了也能跑）", "typeof window.loadTop" in SRC),
        ("没有 HTML 内联 onclick=loadTop", 'onclick="loadTop' not in SRC),
        ("没有残留硬编码 30000", "30000" not in SRC),
        ("没有遗留占位符", "__REFRESH_MS__" not in SRC),
    ]
    print()
    for name, good in checks:
        print(f"  {'✅' if good else '❌'} {name}")
        ok &= good

    print("\n结论：", "刷新配置正确" if ok else "有未通过项")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
