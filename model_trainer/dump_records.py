# -*- coding: utf-8 -*-
"""只跑降质集，导出逐类准确率与混淆对（供浅色图表使用）"""
import os, json, time
import numpy as np
from ultralytics import YOLO
import experiment_tool as et

ROOT = r"c:\Users\user\Desktop\护花使者APP\model_trainer"
DEG = "D:/datasets/pv_480p/val_480p"
OUT = os.path.join(ROOT, "experiment_out", "deg_records.json")
MODELS = {
    "A": os.path.join(ROOT, r"runs\cmp_A_clean\weights\best.pt"),
    "B": os.path.join(ROOT, r"runs\cmp_B2_mix\weights\best.pt"),
}

items = et.collect_images(DEG)
print("共", len(items), "张")
data = {}
for tag, w in MODELS.items():
    m = YOLO(w)
    names = m.names
    per_class = {}
    conf_pairs = {}
    t0 = time.time()
    for i, (p, c) in enumerate(items):
        r = m.predict(p, imgsz=320, verbose=False, device=0)[0]
        pred = names[int(r.probs.top1)]
        ok, tot = per_class.get(c, (0, 0))
        per_class[c] = (ok + (1 if pred == c else 0), tot + 1)
        if pred != c:
            k = c + "||" + pred
            conf_pairs[k] = conf_pairs.get(k, 0) + 1
        if i % 1000 == 0:
            print(f"  {tag} {i}/{len(items)} {i/max(time.time()-t0,1e-6):.0f} img/s", flush=True)
    data[tag] = {"per_class": per_class, "pairs": conf_pairs}
    print(f"{tag} 完成 {time.time()-t0:.0f}s")

json.dump(data, open(OUT, "w", encoding="utf-8"), ensure_ascii=False)
print("已保存", OUT)
