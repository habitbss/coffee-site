# -*- coding: utf-8 -*-
"""挑三个反差大的位置，把"模型怎么算的"摊开给你看。

    python tools/show_model_math.py
"""

import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "web"))

import site_eval as se  # noqa: E402

POINTS = [
    ("华强北一带（写字楼多）", 114.11, 22.544),
    ("科技园一带（写字楼+地铁）", 114.058, 22.540),
    ("东部郊区（几乎没人流）", 114.30, 22.75),
]


def main():
    city = "深圳"
    model = se.load_model(city)
    if not model:
        print("没有模型，先跑 python tools\\train_site_model.py 深圳")
        return 1

    print(f"模型：{len(model['features'])} 个特征，AUC {model['auc_full']:.3f}\n")
    print(f"{'位置':<22}{'地铁':>4}{'写字楼':>5}{'商场':>4}{'1.5km人流':>9}"
          f"{'同类店':>5}{'最近km':>7}{'模型分':>7}")
    print("-" * 72)
    for label, lng, lat in POINTS:
        f = se.site_features(city, lng, lat)
        p = se.model_prob(city, lng, lat)
        print(f"{label:<22}{f[0]:>4}{f[1]:>5}{f[2]:>4}{f[6]:>9.0f}"
              f"{f[7]:>5}{f[8]:>7.2f}{p * 100:>6.0f}%")

    print("\n同样的 9 个数字，模型把它们加权求和，再压到 0~100%：")
    print(f"  权重（{city}）：")
    for name, w in zip(model["features"], model["weights"]):
        print(f"    {name:<12}{w:+.3f}")
    w_near = model["weights"][model["features"].index("最近同类km")]
    print("\n注意：权重为负表示'这个数越大，越不像门店所在位置'。")
    print(f"例如『最近同类km』权重 {w_near:+.3f} → 离别的咖啡店越近，越像已经有门店的地方。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
