# -*- coding: utf-8 -*-
"""验证地图右侧 Top10 候选点：接口 + 页面元素。"""
import json
import sys
import urllib.request

PORT = sys.argv[1] if len(sys.argv) > 1 else "5094"
BASE = f"http://127.0.0.1:{PORT}"


def get(p):
    with urllib.request.urlopen(BASE + p, timeout=120) as r:
        return r.read().decode("utf-8")


html = get("/")
checks = {
    "右侧容器 .side": 'class="side"' in html,
    "候选点列表 #toplist": 'id="toplist"' in html,
    "自动刷新 setInterval": "setInterval(window.loadTop" in html,
    "点击跳转 evalAt": "evalAt(parseFloat" in html,
    "调 /api/top": "/api/top?city=" in html,
    "没有右侧评估面板": 'id="verdict"' not in html,
    "顶部状态行 #mapstatus": 'id="mapstatus"' in html,
    "点击结果走地图弹窗": "L.popup(" in html and "pop.setContent(html)" in html,
    "弹窗复制按钮": 'class="pcopy"' in html and "copyToClipboard(" in html,
    "候选点每天刷新": "每天自动刷新" in html,
    "已删除门店分布图": "/chart.png" not in html,
}
for k, v in checks.items():
    print(f"  {'OK  ' if v else 'FAIL'} {k}")

d = json.loads(get("/api/top?city=%E6%B7%B1%E5%9C%B3&n=10"))
print(f"\n/api/top → ok={d['ok']} 城市={d['city']} 数据时间={d['data_time']} 条数={len(d['items'])}")
for it in d["items"][:5]:
    print(f"  #{it['rank']} ({it['lng']:.4f},{it['lat']:.4f}) {it['level']} "
          f"{it['score']:.2f} 需求{it['demand']} 竞争{it['comp']} 最近{it['nearest_m']}m")

print("\n结论：", "通过" if all(checks.values()) and len(d["items"]) == 10 else "未通过")
sys.exit(0 if all(checks.values()) and len(d["items"]) == 10 else 1)
