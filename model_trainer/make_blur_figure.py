# -*- coding: utf-8 -*-
"""生成「图传把叶子抹平了」报告图（16:9 · 200 DPI）—— 人话版

不讲频谱，只讲两件谁都看得懂的事：
  1. 同一片黑腐病叶子，图传后边缘被抹平（局部放大 6 倍直接看）
  2. 边缘起伏只剩 13%，识别率从 99.15% 掉到 70.43%

数字都是实测：清晰/480p 两个目录里同一类的 93 对图，
逐对算“相邻像素平均差”，取比值中位数 = 13%。

用法：python make_blur_figure.py
"""

from pathlib import Path

import cv2
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.image as mpimg
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Rectangle

BASE = Path(__file__).resolve().parent
OUT = BASE / "runs" / "convert_exp"

CLEAR_DIR = Path(r"D:/datasets/plantvillage_224/val")
DEG_DIR = Path(r"D:/datasets/pv_480p/val_480p")
CLS = "Apple___Black_rot"
SAMPLE = "image (124).jpg"

BG = "#FFFFFF"
INK = "#1F2A24"
SUB = "#5D6B62"
GREEN = "#2E9E5B"
GREEN_L = "#EAF6EF"
GREEN_D = "#1F7A45"
RED = "#D64545"
RED_L = "#FBECEC"
GOLD = "#B8860B"
EDGE = "#DCE6DF"

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "SimSun"]
plt.rcParams["axes.unicode_minus"] = False

ACC_CLEAR = 99.15
ACC_DEG = 70.43
PATCH = 64


def card(fig, x, y, w, h, edge=EDGE, face=BG, r=0.014, lw=1.2, z=1):
    fig.patches.append(FancyBboxPatch(
        (x, y), w, h, boxstyle=f"round,pad=0,rounding_size={r}",
        linewidth=lw, edgecolor=edge, facecolor=face,
        transform=fig.transFigure, zorder=z))


def edge_ratio():
    """93 对图逐对算相邻像素平均差的比值，取中位数。"""
    ratios = []
    for p in sorted((CLEAR_DIR / CLS).glob("*.jpg")):
        q = DEG_DIR / CLS / p.name
        if not q.exists():
            continue
        a = cv2.imread(str(p), 0).astype(np.float32)
        b = cv2.imread(str(q), 0).astype(np.float32)
        ga = np.abs(np.diff(a, axis=1)).mean()
        gb = np.abs(np.diff(b, axis=1)).mean()
        if ga > 1e-6:
            ratios.append(gb / ga)
    return float(np.median(ratios)), len(ratios)


def best_patch(gray, size=PATCH):
    """在清晰图中央区域找纹理最密的一块，保证放大后看得到细节。"""
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    mag = cv2.magnitude(gx, gy)
    k = np.ones((size, size), np.float32) / (size * size)
    energy = cv2.filter2D(mag, -1, k, borderType=cv2.BORDER_REFLECT)
    h, w = gray.shape
    m = int(min(h, w) * 0.18)
    inner = energy[m:h - m - size, m:w - m - size]
    _, _, _, loc = cv2.minMaxLoc(inner)
    return loc[0] + m, loc[1] + m


def main():
    ratio, n_pairs = edge_ratio()
    clear_path = CLEAR_DIR / CLS / SAMPLE
    deg_path = DEG_DIR / CLS / SAMPLE
    ic, idd = mpimg.imread(str(clear_path)), mpimg.imread(str(deg_path))
    gray = cv2.imread(str(clear_path), 0)
    px, py = best_patch(gray)

    fig = plt.figure(figsize=(12.8, 7.2), dpi=200, facecolor=BG)

    # ---------------- 页眉 ----------------
    fig.patches.append(Rectangle((0, 0.890), 1, 0.110, transform=fig.transFigure,
                                 facecolor=GREEN, edgecolor="none", zorder=2))
    fig.text(0.030, 0.958, "图传把叶子抹平了", color="white",
             fontsize=26, fontweight="bold", va="center")
    fig.text(0.970, 0.950, "同一片黑腐病叶 · 同一个模型", color="#DFF3E6",
             fontsize=12, ha="right", va="center")

    # ---------------- 两张图 + 局部放大 ----------------
    for i, (img, title, tint, face, cap) in enumerate((
            (ic, "清晰原图", GREEN_D, GREEN_L, "细节还在"),
            (idd, "480p 图传画面", RED, RED_L, "糊成一片"))):
        cx = 0.032 + i * 0.262
        card(fig, cx, 0.215, 0.250, 0.645, edge=tint, face=BG, lw=1.6)
        fig.text(cx + 0.125, 0.840, title, color=tint, fontsize=14,
                 fontweight="bold", ha="center", va="center", zorder=8)
        ax = fig.add_axes([cx + 0.020, 0.440, 0.210, 0.373])
        ax.set_zorder(5)
        ax.imshow(img)
        ax.set_xticks([])
        ax.set_yticks([])
        for s in ax.spines.values():
            s.set_color(EDGE)
        # 标出放大的位置
        ax.add_patch(Rectangle((px, py), PATCH, PATCH, fill=False,
                               edgecolor="white", lw=1.6))
        # 放大镜
        zw = 0.112
        zh = zw * 12.8 / 7.2
        axz = fig.add_axes([cx + 0.069, 0.268, zw, zh])
        axz.set_zorder(6)
        axz.imshow(img[py:py + PATCH, px:px + PATCH], interpolation="nearest")
        axz.set_xticks([])
        axz.set_yticks([])
        for s in axz.spines.values():
            s.set_color(tint)
            s.set_linewidth(2.0)
        zoom_x = zw * fig.get_size_inches()[0] * fig.dpi / PATCH
        fig.text(cx + 0.125, 0.243, f"放大 {zoom_x:.0f} 倍 · {cap}", color=tint,
                 fontsize=10.5, ha="center", va="center", zorder=8)

    # 中间箭头
    fig.patches.append(FancyArrowPatch(
        (0.286, 0.640), (0.346, 0.640), arrowstyle="-|>", mutation_scale=20,
        linewidth=2.4, color="#9BB3A6", transform=fig.transFigure, zorder=6))

    # ---------------- 数字 ----------------
    card(fig, 0.556, 0.215, 0.412, 0.645)
    fig.text(0.578, 0.812, "两件事同时掉了", color=INK, fontsize=14,
             fontweight="bold", va="center")

    fig.text(0.578, 0.700, "边缘起伏（相邻像素差）", color=SUB, fontsize=12,
             va="center")
    fig.text(0.578, 0.620, f"{ratio * 100:.0f}%", color=RED, fontsize=36,
             fontweight="bold", va="center")
    fig.text(0.706, 0.632, "只剩这么多", color=SUB, fontsize=12, va="center")
    fig.text(0.578, 0.562, f"{n_pairs} 对图实测中位数", color=SUB, fontsize=10.5,
             va="center")

    fig.text(0.578, 0.460, "识别准确率", color=SUB, fontsize=12, va="center")
    fig.text(0.578, 0.380, f"{ACC_DEG:.2f}%", color=RED, fontsize=36,
             fontweight="bold", va="center")
    fig.text(0.740, 0.392, f"原本 {ACC_CLEAR:.2f}%", color=SUB, fontsize=12,
             va="center")
    fig.text(0.578, 0.322, f"掉 {ACC_CLEAR - ACC_DEG:.1f} 个点", color=RED,
             fontsize=13, fontweight="bold", va="center")

    fig.text(0.578, 0.252, "模型结构、体积、推理耗时都没动", color=SUB, fontsize=11,
             va="center")

    # ---------------- 底部结论 ----------------
    fig.patches.append(FancyBboxPatch(
        (0.032, 0.048), 0.936, 0.122,
        boxstyle="round,pad=0,rounding_size=0.012",
        linewidth=0, facecolor=GREEN_D,
        transform=fig.transFigure, zorder=2))
    fig.text(0.058, 0.109, "模型没变笨，是画面先糊了", color="white",
             fontsize=20, fontweight="bold", va="center", zorder=4)
    fig.text(0.960, 0.109, "同一结构 · 同一体积 · 同一推理耗时", color="#B9DCC5",
             fontsize=11.5, ha="right", va="center", zorder=4)

    out = OUT / "图传模糊报告图.png"
    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=200, facecolor=BG)
    print(f"已生成: {out}")
    print(f"  边缘起伏比 {ratio:.3f}（{n_pairs} 对）")
    print(f"  放大区域 x={px} y={py} 尺寸 {PATCH}")


if __name__ == "__main__":
    main()
