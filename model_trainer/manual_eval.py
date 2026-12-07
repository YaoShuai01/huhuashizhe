# -*- coding: utf-8 -*-
"""手动计算 top1：绕过 ultralytics val 的类别映射问题"""
import glob
import os
import sys

from ultralytics import YOLO

ROOT = r"c:\Users\user\Desktop\护花使者APP\model_trainer"
EVAL = r"D:/datasets/eval480/val"
CLEAN = r"D:/datasets/plantvillage_224/val"
PER = int(sys.argv[2]) if len(sys.argv) > 2 else 20


def acc(weights, root, per=20):
    m = YOLO(weights)
    names = m.names
    ok = 0
    tot = 0
    for cls in sorted(os.listdir(root)):
        d = os.path.join(root, cls)
        if not os.path.isdir(d):
            continue
        files = sorted(glob.glob(os.path.join(d, "*.jpg")))[:per]
        for f in files:
            r = m.predict(f, imgsz=320, verbose=False)[0]
            pred = names[int(r.probs.top1)]
            ok += (pred == cls)
            tot += 1
    return ok / max(tot, 1), ok, tot


if __name__ == "__main__":
    tag = sys.argv[1]
    w = os.path.join(ROOT, "runs", tag, "weights", "best.pt")
    a1, o1, t1 = acc(w, CLEAN, PER)
    a2, o2, t2 = acc(w, EVAL, PER)
    print("%s" % tag)
    print("  clean : %.2f%%  (%d/%d)" % (a1 * 100, o1, t1))
    print("  480p  : %.2f%%  (%d/%d)" % (a2 * 100, o2, t2))
