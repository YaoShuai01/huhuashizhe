# -*- coding: utf-8 -*-
"""A/B 对照实验：清晰训练 vs 降质混合训练"""
import argparse
import os

from ultralytics import YOLO

ROOT = r"c:\Users\user\Desktop\护花使者APP\model_trainer"
W = os.path.join(ROOT, "yolo11s-cls.pt")

CLEAN = "D:/datasets/plantvillage_224"
DEG = "D:/datasets/pv_480p"
EVAL480 = "D:/datasets/eval480"


def train(name, data, epochs=5, fraction=1.0):
    model = YOLO(W)
    model.train(
        data=data,
        epochs=epochs,
        imgsz=320,
        batch=40,
        lr0=0.01,
        device=0,
        workers=4,
        fraction=fraction,
        project=os.path.join(ROOT, "runs"),
        name=name,
        exist_ok=True,
        verbose=True,
        plots=False,
    )
    return os.path.join(ROOT, "runs", name, "weights", "best.pt")


def evaluate(weights, data, tag):
    model = YOLO(weights)
    r = model.val(data=data, imgsz=320, batch=16, device=0, verbose=False, plots=False)
    print("[%s] top1=%.4f top5=%.4f" % (tag, float(r.top1), float(r.top5)))
    return float(r.top1), float(r.top5)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", required=True, choices=["trainA", "trainB", "evalA", "evalB"])
    ap.add_argument("--epochs", type=int, default=5)
    a = ap.parse_args()

    if a.stage == "trainA":
        p = train("cmp_A2_clean", CLEAN, a.epochs, 1.0)
        print("A weights:", p)
    elif a.stage == "trainB":
        p = train("cmp_B2_mix", "D:/datasets/pv_480p_bal", a.epochs, 1.0)
        print("B weights:", p)
    elif a.stage == "evalA":
        w = os.path.join(ROOT, "runs", "cmp_A2_clean", "weights", "best.pt")
        evaluate(w, CLEAN, "A/clean")
        evaluate(w, EVAL480, "A/480p")
    elif a.stage == "evalB":
        w = os.path.join(ROOT, "runs", "cmp_B2_mix", "weights", "best.pt")
        evaluate(w, CLEAN, "B/clean")
        evaluate(w, EVAL480, "B/480p")
