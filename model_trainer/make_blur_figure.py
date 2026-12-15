# -*- coding: utf-8 -*-
"""生成「图传把叶子抹平了」报告图（16:9 · 200 DPI）—— 照片满幅版

版式换成两张满幅实拍对开（中间一道白缝），文字压在照片上，
不再是「页眉色带 + 卡片 + 深色底栏」。

图：马铃薯早疫病叶片，清晰原图 vs 480p 图传画面，局部放大 4 倍。
数：边缘起伏只剩 17%（全验证集 8300 对图实测中位数）；
    识别准确率 99.15% → 70.43%。

指标口径：对每对图算“相邻像素平均差”的比值，全 39 类 8300 对取中位数 = 0.171。
（苹果黑星病单类为 0.133，之前那张图用的是单类数，这张改用全集中位数。）

用法：python make_blur_figure.py
"""

from pathlib import Path

import cv2
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.image as mpimg
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, FancyBboxPatch, Rectangle

BASE = Path(__file__).resolve().parent
OUT = BASE / "runs" / "convert_exp"

CLEAR = Path(r"D:/datasets/plantvillage_224/val/Potato___Early_blight/image (114).jpg")
DEG = Path(r"D:/datasets/pv_480p/val_480p/Potato___Early_blight/image (114).jpg")

BG = "#FFFFFF"
GREEN = "#2E9E5B"
GREEN_D = "#1F7A45"
RED = "#E05A4E"
INK = "#1F2A24"

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "SimSun"]
plt.rcParams["axes.unicode_minus"] = False

ACC_CLEAR = 99.15
ACC_DEG = 70.43
RATIO = 0.171
N_PAIRS = 8300
PATCH = 32


def crop_fill(img, aspect):
    h, w = img.shape[:2]
    if w / h > aspect:
        nw = int(h * aspect)
        x = (w - nw) // 2
        return img[:, x:x + nw]
    nh = int(w / aspect)
    y = (h - nh) // 2
    return img[y:y + nh, :]


def best_patch(gray, size=PATCH):
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    mag = cv2.magnitude(gx, gy)
    k = np.ones((size, size), np.float32) / (size * size)
    energy = cv2.filter2D(mag, -1, k, borderType=cv2.BORDER_REFLECT)
    h, w = gray.shape
    m = int(min(h, w) * 0.16)
    inner = energy[m:h - m - size, m:w - m - size]
    _, _, _, loc = cv2.minMaxLoc(inner)
    return loc[0] + m, loc[1] + m


def main():
    aspect = 0.5 * 12.8 / 7.2
    ic = crop_fill(mpimg.imread(str(CLEAR)), aspect)
    idd = crop_fill(mpimg.imread(str(DEG)), aspect)
    gray = cv2.cvtColor((ic * 255).astype(np.uint8), cv2.COLOR_RGB2GRAY) \
        if ic.dtype.kind == "f" else cv2.cvtColor(ic, cv2.COLOR_RGB2GRAY)
    px, py = best_patch(gray)

    fig = plt.figure(figsize=(12.8, 7.2), dpi=200, facecolor=BG)

    # ---------------- 两张满幅照片 ----------------
    for i, (img, x0) in enumerate(((ic, 0.0), (idd, 0.5))):
        ax = fig.add_axes([x0, 0.0, 0.5, 1.0])
        ax.set_zorder(2)
        ax.imshow(img, aspect="auto")
        ax.set_xticks([])
        ax.set_yticks([])
        for s in ax.spines.values():
            s.set_visible(False)
    fig.patches.append(Rectangle((0.4985, 0), 0.003, 1, transform=fig.transFigure,
                                 facecolor="white", edgecolor="none", zorder=6))

    # ---------------- 标题与标签 ----------------
    fig.patches.append(FancyBboxPatch(
        (0.032, 0.868), 0.330, 0.086, boxstyle="round,pad=0,rounding_size=0.010",
        linewidth=0, facecolor="black", alpha=0.38,
        transform=fig.transFigure, zorder=7))
    fig.text(0.050, 0.911, "图传把叶子抹平了", color="white", fontsize=24,
             fontweight="bold", va="center", zorder=8)

    for label, x, tint in (("清晰原图", 0.050, GREEN), ("480p 图传画面", 0.550, RED)):
        fig.patches.append(FancyBboxPatch(
            (x, 0.795), 0.150, 0.052,
            boxstyle="round,pad=0,rounding_size=0.012",
            linewidth=0, facecolor=tint, alpha=0.92,
            transform=fig.transFigure, zorder=7))
        fig.text(x + 0.075, 0.821, label, color="white", fontsize=13,
                 fontweight="bold", ha="center", va="center", zorder=8)

    # ---------------- 圆形放大镜 ----------------
    r_y = 0.118
    r_x = r_y * 7.2 / 12.8
    for cx, tint, cap in ((0.255, GREEN, "细节还在"), (0.755, RED, "糊成一片")):
        axz = fig.add_axes([cx - r_x, 0.360 - r_y, 2 * r_x, 2 * r_y])
        axz.set_zorder(9)
        axz.set_axis_off()
        src = ic if cx < 0.5 else idd
        im = axz.imshow(src[py:py + PATCH, px:px + PATCH], aspect="auto")
        clip = Circle((0.5, 0.5), 0.5, transform=axz.transAxes, facecolor="none",
                      edgecolor="none")
        axz.add_patch(clip)
        im.set_clip_path(clip)
        axz.add_patch(Circle((0.5, 0.5), 0.487, transform=axz.transAxes,
                             facecolor="none", edgecolor="white", lw=3.2))
        fig.text(cx, 0.360 - r_y - 0.030, f"放大 10 倍 · {cap}", color="white",
                 fontsize=12, fontweight="bold", ha="center", va="center",
                 zorder=9,
                 bbox=dict(boxstyle="round,pad=0.28", facecolor=tint,
                           edgecolor="none", alpha=0.92))

    # ---------------- 底部数字 ----------------
    fig.patches.append(Rectangle((0, 0), 1, 0.150, transform=fig.transFigure,
                                 facecolor="black", alpha=0.55,
                                 edgecolor="none", zorder=7))
    fig.text(0.034, 0.098, "边缘起伏", color="#D7E7DD", fontsize=13, va="center",
             zorder=8)
    fig.text(0.034, 0.052, f"只剩 {RATIO * 100:.0f}%", color="white", fontsize=26,
             fontweight="bold", va="center", zorder=8)
    fig.text(0.220, 0.052, f"（{N_PAIRS} 对图实测中位数）", color="#BFD4C7",
             fontsize=11, va="center", zorder=8)

    fig.text(0.420, 0.098, "识别准确率", color="#D7E7DD", fontsize=13, va="center",
             zorder=8)
    fig.text(0.420, 0.052, f"{ACC_CLEAR:.2f}%", color="#8FE0AE", fontsize=24,
             fontweight="bold", va="center", zorder=8)
    fig.text(0.512, 0.052, "→", color="white", fontsize=20, va="center", zorder=8)
    fig.text(0.536, 0.052, f"{ACC_DEG:.2f}%", color="#FF9E90", fontsize=24,
             fontweight="bold", va="center", zorder=8)
    fig.text(0.664, 0.052, f"掉 {ACC_CLEAR - ACC_DEG:.1f} 个点", color="#FFD3CC",
             fontsize=12, fontweight="bold", va="center", zorder=8)

    fig.text(0.966, 0.098, "模型没变笨", color="white", fontsize=15,
             fontweight="bold", ha="right", va="center", zorder=8)
    fig.text(0.966, 0.052, "是画面先糊了", color="#D7E7DD", fontsize=12,
             ha="right", va="center", zorder=8)

    out = OUT / "图传模糊报告图.png"
    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=200, facecolor=BG)
    print(f"已生成: {out}")
    print(f"  图 {CLEAR.parent.name}/{CLEAR.name}")
    print(f"  放大区域 x={px} y={py}")


if __name__ == "__main__":
    main()
