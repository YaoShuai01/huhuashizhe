# -*- coding: utf-8 -*-
"""
识别评估库（现场在交互模式里调用）：
    from eval_lib import evaluate
    evaluate("models/A.pt", "A")
第一个参数是模型文件，第二个参数是数据文件夹，打印准确率并返回数值。
"""
import os
import glob
import time

import cv2
import numpy as np
from ultralytics import YOLO

_models = {}          # 模型缓存：同一个模型第二次调用不再重复加载


def _get_model(path):
    if path not in _models:
        print("加载模型：", path)
        _models[path] = YOLO(path)
    return _models[path]


def _read(path):
    """读图，兼容中文路径"""
    return cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)


def _pretty(name):
    """Apple___Black_rot → Apple · Black rot"""
    return name.replace("___", " · ").replace("_", " ")


def evaluate(model_path, data_dir):
    """在 data_dir 上跑一遍识别，打印并返回准确率（百分比）"""
    model = _get_model(model_path)
    files = [f for f in glob.glob(os.path.join(data_dir, "*", "*"))
             if f.lower().endswith((".jpg", ".jpeg", ".png"))]

    t0 = time.time()
    correct = 0
    misses = []
    for f in sorted(files):
        r = model.predict(_read(f), imgsz=320, verbose=False)[0]
        pred = model.names[int(r.probs.top1)]
        truth = os.path.basename(os.path.dirname(f))     # 文件夹名就是标准答案
        if pred == truth:
            correct += 1
        elif len(misses) < 3:
            misses.append("%s  ->  %s" % (_pretty(truth), _pretty(pred)))
    secs = time.time() - t0

    acc = correct / len(files) * 100 if files else 0.0
    print("=" * 64)
    print(" 模型：%s    数据：%s" % (model_path, data_dir))
    print(" %d 张，正确 %d 张，准确率 %.1f%%，用时 %.1f 秒" % (len(files), correct, acc, secs))
    for m in misses:
        print("   错例：", m)
    print("=" * 64)
    return acc
