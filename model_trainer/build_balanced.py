# -*- coding: utf-8 -*-
"""构建与 A 同等规模的平衡子集：每类 N 张原图 + N 张降质图"""
import os
import random
import shutil

SRC = r"D:/datasets/pv_480p/train"
DST = r"D:/datasets/pv_480p_bal/train"
PER_CLASS = 600          # 每类取 600 原图 + 600 降质
VAL_SRC = r"D:/datasets/pv_480p/val"
VAL_DST = r"D:/datasets/pv_480p_bal/val"

random.seed(42)

if os.path.isdir(DST):
    shutil.rmtree(DST, ignore_errors=True)

total = 0
for cls in sorted(os.listdir(SRC)):
    cdir = os.path.join(SRC, cls)
    if not os.path.isdir(cdir):
        continue
    files = [f for f in os.listdir(cdir) if f.lower().endswith((".jpg", ".jpeg", ".png"))]
    origin = [f for f in files if "_dg" not in f]
    deg = [f for f in files if "_dg" in f]
    random.shuffle(origin)
    random.shuffle(deg)

    out = os.path.join(DST, cls)
    os.makedirs(out, exist_ok=True)
    for f in origin[:PER_CLASS]:
        shutil.copy2(os.path.join(cdir, f), os.path.join(out, f))
    for f in deg[:PER_CLASS]:
        shutil.copy2(os.path.join(cdir, f), os.path.join(out, f))
    total += min(len(origin), PER_CLASS) + min(len(deg), PER_CLASS)

# val 直接复制（干净验证集）
if os.path.isdir(VAL_DST):
    shutil.rmtree(VAL_DST, ignore_errors=True)
shutil.copytree(VAL_SRC, VAL_DST)

print("平衡子集 train: %d 张（每类 %d 原图 + %d 降质）" % (total, PER_CLASS, PER_CLASS))
print("val: %d 张" % sum(len(os.listdir(os.path.join(VAL_DST, c))) for c in os.listdir(VAL_DST)))
