# -*- coding: utf-8 -*-
"""
按 480p@1m 图传链路特性生成降质训练集

为什么需要这个脚本
------------------
我们的图传链路是 640x480（480p），识别时飞行高度约 1 米，水平视场约 60 度。
  - 地面覆盖宽度 = 2 * 1000 * tan(30°) ≈ 1155 mm
  - 地面采样距离 GSD = 1155 / 640 ≈ 1.8 mm/px
  - 一片油菜叶 150x80 mm -> 图上约 83x44 px
  - 一个 3 mm 的早期病斑 -> 图上仅 1.7 px

也就是说，病斑在原始图传里本来就只有一两个像素，再经过链路模糊和 JPEG 压缩，
高频细节基本被削掉。而 PlantVillage 这类公开数据集是清晰图，训练分布和推理分布
不一致，模型在清晰验证集上很高，换到 480p 图传图就掉。

这个脚本把训练集里的每张图额外生成若干"降质副本"，让训练分布向真实链路靠拢。

用法
----
    python degrade_dataset.py --src D:/datasets/plantvillage_224 --dst D:/datasets/pv_480p

输出结构
--------
    pv_480p/
      train/<类>/<原名>.jpg          原图（保留，保证不丢干净分布）
      train/<类>/<原名>_dg0.jpg      降质副本 1
      train/<类>/<原名>_dg1.jpg      降质副本 2
      val/<类>/...             干净验证集（原样复制）
      val_480p/<类>/...              固定降质验证集（用于对比测试）

  训练时直接用 pv_480p/train；
  评估时分别用 val_clean 和 val_480p，对比两个模型在两种分布上的表现。
"""

import argparse
import os
import random
import shutil
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed

import cv2
import numpy as np

IMG_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}

# 按 480p@1m 链路反推的默认降质参数
DEFAULTS = {
    "sigma_min": 1.0, "sigma_max": 2.0,      # 高斯模糊（像素）
    "jpeg_min": 40, "jpeg_max": 70,          # JPEG 质量
    "scale_min": 0.5, "scale_max": 0.75,     # 下采样倍率
    "deg_prob": 0.85,                        # 每张图施加降质的概率
}


def degrade_once(img, rng, p):
    """施加一次随机降质：下采样 -> 高斯模糊 -> JPEG 压缩"""
    h, w = img.shape[:2]

    # 1) 下采样再上采样：模拟低分辨率重建导致的细节丢失
    scale = rng.uniform(p["scale_min"], p["scale_max"])
    if scale < 0.999:
        small = cv2.resize(img, (max(1, int(w * scale)), max(1, int(h * scale))),
                           interpolation=cv2.INTER_AREA)
        img = cv2.resize(small, (w, h), interpolation=cv2.INTER_LINEAR)

    # 2) 高斯模糊：模拟镜头与链路造成的低通效应
    sigma = rng.uniform(p["sigma_min"], p["sigma_max"])
    if sigma > 0.01:
        img = cv2.GaussianBlur(img, (0, 0), sigmaX=sigma, sigmaY=sigma)

    # 3) JPEG 压缩：模拟图传编码的块效应
    q = rng.randint(p["jpeg_min"], p["jpeg_max"])
    ok, enc = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), q])
    if ok:
        img = cv2.imdecode(enc, cv2.IMREAD_COLOR)
    return img


def degrade_fixed(img, p):
    """固定参数降质：用于生成统一的降质验证集"""
    h, w = img.shape[:2]
    scale = p["scale_min"]
    small = cv2.resize(img, (max(1, int(w * scale)), max(1, int(h * scale))),
                       interpolation=cv2.INTER_AREA)
    img = cv2.resize(small, (w, h), interpolation=cv2.INTER_LINEAR)
    img = cv2.GaussianBlur(img, (0, 0), sigmaX=p["sigma_max"] * 0.75, sigmaY=p["sigma_max"] * 0.75)
    ok, enc = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), p["jpeg_min"]])
    if ok:
        img = cv2.imdecode(enc, cv2.IMREAD_COLOR)
    return img


def _task_train(args):
    """单个训练图：写原图 + copies 个降质副本"""
    src, dst_dir, name, seed, copies, p = args
    os.makedirs(dst_dir, exist_ok=True)
    base, ext = os.path.splitext(name)

    # 原图直接复制，避免二次编码
    try:
        shutil.copy2(src, os.path.join(dst_dir, name))
    except Exception:
        pass

    img = cv2.imread(src, cv2.IMREAD_COLOR)
    if img is None:
        return 0

    rng = random.Random(seed)
    n = 0
    for k in range(copies):
        if rng.random() > p["deg_prob"]:
            continue
        out = degrade_once(img, rng, p)
        cv2.imwrite(os.path.join(dst_dir, "%s_dg%d.jpg" % (base, k)), out,
                    [int(cv2.IMWRITE_JPEG_QUALITY), 95])
        n += 1
    return n


def _task_val(args):
    """验证图：干净副本 + 固定降质副本"""
    src, clean_dir, deg_dir, name, p = args
    os.makedirs(clean_dir, exist_ok=True)
    os.makedirs(deg_dir, exist_ok=True)
    try:
        shutil.copy2(src, os.path.join(clean_dir, name))
    except Exception:
        return 0
    img = cv2.imread(src, cv2.IMREAD_COLOR)
    if img is None:
        return 0
    cv2.imwrite(os.path.join(deg_dir, name), degrade_fixed(img, p),
                [int(cv2.IMWRITE_JPEG_QUALITY), 95])
    return 1


def collect(root, split):
    """返回 [(路径, 类名, 文件名)]"""
    items = []
    base = os.path.join(root, split)
    if not os.path.isdir(base):
        return items
    for cls in sorted(os.listdir(base)):
        cdir = os.path.join(base, cls)
        if not os.path.isdir(cdir):
            continue
        for fn in sorted(os.listdir(cdir)):
            if os.path.splitext(fn)[1].lower() in IMG_EXT:
                items.append((os.path.join(cdir, fn), cls, fn))
    return items


def main():
    ap = argparse.ArgumentParser(description="生成 480p 图传降质数据集")
    ap.add_argument("--src", required=True, help="源数据集（含 train/val）")
    ap.add_argument("--dst", required=True, help="输出目录")
    ap.add_argument("--copies", type=int, default=2, help="每张训练图生成几个降质副本")
    ap.add_argument("--workers", type=int, default=max(2, (os.cpu_count() or 4) - 1))
    ap.add_argument("--limit", type=int, default=0, help="调试用：每类最多处理多少张")
    ap.add_argument("--sigma-min", type=float, default=DEFAULTS["sigma_min"])
    ap.add_argument("--sigma-max", type=float, default=DEFAULTS["sigma_max"])
    ap.add_argument("--jpeg-min", type=int, default=DEFAULTS["jpeg_min"])
    ap.add_argument("--jpeg-max", type=int, default=DEFAULTS["jpeg_max"])
    ap.add_argument("--scale-min", type=float, default=DEFAULTS["scale_min"])
    ap.add_argument("--scale-max", type=float, default=DEFAULTS["scale_max"])
    a = ap.parse_args()

    p = {
        "sigma_min": a.sigma_min, "sigma_max": a.sigma_max,
        "jpeg_min": a.jpeg_min, "jpeg_max": a.jpeg_max,
        "scale_min": a.scale_min, "scale_max": a.scale_max,
        "deg_prob": DEFAULTS["deg_prob"],
    }

    train = collect(a.src, "train")
    val = collect(a.src, "val")
    if a.limit > 0:
        seen = {}
        t2 = []
        for it in train:
            c = it[1]
            if seen.get(c, 0) < a.limit:
                t2.append(it)
                seen[c] = seen.get(c, 0) + 1
        train = t2
        v2 = []
        seen = {}
        for it in val:
            c = it[1]
            if seen.get(c, 0) < a.limit:
                v2.append(it)
                seen[c] = seen.get(c, 0) + 1
        val = v2

    print("源数据：train %d 张，val %d 张" % (len(train), len(val)))
    print("降质参数：sigma %.1f-%.1f ｜ JPEG %d-%d ｜ 下采样 %.2f-%.2f ｜ 副本 %d"
          % (p["sigma_min"], p["sigma_max"], p["jpeg_min"], p["jpeg_max"],
             p["scale_min"], p["scale_max"], a.copies))

    tasks = []
    for i, (src, cls, fn) in enumerate(train):
        tasks.append((src, os.path.join(a.dst, "train", cls), fn, i, a.copies, p))
    vtasks = []
    for (src, cls, fn) in val:
        vtasks.append((src, os.path.join(a.dst, "val", cls),
                       os.path.join(a.dst, "val_480p", cls), fn, p))

    made = 0
    done = 0
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        futs = [ex.submit(_task_train, t) for t in tasks]
        for f in as_completed(futs):
            made += f.result()
            done += 1
            if done % 2000 == 0:
                print("  训练集进度 %d/%d" % (done, len(tasks)))
        futs = [ex.submit(_task_val, t) for t in vtasks]
        for f in as_completed(futs):
            f.result()

    total_train = len(train) + made
    print("完成：")
    print("  train      %d 张（原图 %d + 降质 %d）" % (total_train, len(train), made))
    print("  val       %d 张" % len(val))
    print("  val_480p   %d 张" % len(val))
    print("输出目录：%s" % a.dst)


if __name__ == "__main__":
    main()

