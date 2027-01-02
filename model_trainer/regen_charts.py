# -*- coding: utf-8 -*-
"""全量重跑 A/B，重建证据图（供 PPT 使用）"""
import os, json, time
import experiment_tool as et

ROOT = r"c:\Users\user\Desktop\护花使者APP\model_trainer"
OUT = os.path.join(ROOT, "experiment_out")
DASH = os.path.join(OUT, "dashboard", "assets")
os.makedirs(DASH, exist_ok=True)

A_W = os.path.join(ROOT, r"runs\cmp_A_clean\weights\best.pt")
B_W = os.path.join(ROOT, r"runs\cmp_B2_mix\weights\best.pt")
CLEAN = "D:/datasets/pv_480p/val"
DEG = "D:/datasets/pv_480p/val_480p"

t0 = time.time()
a = et.evaluate_model(A_W, CLEAN, DEG, 0,
                      lambda *x: None, lambda m: print(m, flush=True), lambda *x: None)
b = et.evaluate_model(B_W, CLEAN, DEG, 0,
                      lambda *x: None, lambda m: print(m, flush=True), lambda *x: None)
print(f"评估耗时 {time.time()-t0:.0f}s")

json.dump({"A": {k: {kk: a[k][kk] for kk in ('acc', 'ok', 'tot')} for k in ('clean', 'deg')},
           "B": {k: {kk: b[k][kk] for kk in ('acc', 'ok', 'tot')} for k in ('clean', 'deg')}},
          open(os.path.join(OUT, "acc_data_full.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=2)

et.gen_comparison_bar(a, b, os.path.join(DASH, "comparison_bar.png"))
et.gen_training_curves(os.path.join(ROOT, r"runs\cmp_A_clean\results.csv"),
                       os.path.join(ROOT, r"runs\cmp_B2_mix\results.csv"),
                       os.path.join(DASH, "training_curves.png"))
et.gen_per_class_chart(a, b, os.path.join(DASH, "per_class.png"))
et.gen_top_confusions(a, os.path.join(DASH, "top_confusions.png"))
et.gen_conf_hist(a, b, os.path.join(DASH, "conf_hist.png"))
et.gen_conf_coverage_curve(a, b, os.path.join(DASH, "conf_coverage.png"))
print("图表重建完成")
print(f"A: {a['clean']['acc']*100:.2f} / {a['deg']['acc']*100:.2f}")
print(f"B: {b['clean']['acc']*100:.2f} / {b['deg']['acc']*100:.2f}")
print(f"A 降质错例: {a['deg']['tot']-a['deg']['ok']}")
