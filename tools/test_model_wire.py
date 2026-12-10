# -*- coding: utf-8 -*-
"""模型接进页面后的自测：候选点、单点评估都要带模型分。

    python tools/test_model_wire.py
"""

import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "web"))

import site_eval as se  # noqa: E402


def main():
    ok = True
    for city in ("深圳", "三亚"):
        model = se.load_model(city)
        print(f"\n=== {city} ===")
        if not model:
            print("  ❌ 没有模型，先跑 python tools\\train_site_model.py")
            ok = False
            continue
        print(f"  模型：AUC {model['auc_full']:.3f}（空间CV {model['auc_spatial_cv']:.3f}）"
              f"｜特征 {len(model['features'])} 个｜训练于 {model['trained_at']}")

        top = se.top_candidates(city, n=10)
        with_model = [c for c in top if c.get("model_prob") is not None]
        print(f"  候选点带模型分：{len(with_model)}/{len(top)}",
              "✅" if with_model else "❌")
        ok &= bool(with_model)
        for c in top[:3]:
            print(f"    #{c['rank']} 综合分 {c['score']:.2f} ｜ 相似度 "
                  f"{(c.get('model_prob') or 0) * 100:.0f}% ｜ 市场空间 "
                  f"{c['huff_share'] * 100:.1f}%")

        r = se.evaluate(city, top[0]["lng"], top[0]["lat"])
        has = r.get("model_prob") is not None and r.get("model") is not None
        print(f"  单点评估带模型分：{r.get('model_prob')} ", "✅" if has else "❌")
        ok &= has

        # 按模型分排序
        by_model = se.top_candidates(city, n=5, sort_by="model")
        print("  按模型分排序 Top3：")
        for c in by_model[:3]:
            print(f"    #{c['rank']} 模型 {(c.get('model_prob') or 0) * 100:.0f}%"
                  f" ｜ 评分 {c['score']:.2f}")

    print("\n结论：", "模型已接入页面逻辑" if ok else "有未通过项")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
