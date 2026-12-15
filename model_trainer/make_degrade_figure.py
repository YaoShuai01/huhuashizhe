# -*- coding: utf-8 -*-
"""生成「链路退化模拟」报告图（16:9 · 200 DPI）

把讲稿里的三步降质真的做出来，同一片叶子依次走一遍：
  原图 → ① 下采样到 0.5 再放大 → ② 高斯模糊 σ=1.5 → ③ JPEG 质量 40
最后一张就是训练时喂给模型的样子。

数字沿用讲稿：47,146 原始训练图 → 127,404 加退化副本后的训练集。

用法：python make_degrade_figure.py
"""

from pathlib import Path

import cv2
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Rectangle

BASE = Path(__file__).resolve().parent
OUT = BASE / "runs" / "convert_exp"
SRC = Path(r"D:/datasets/plantvillage_224/val/Apple___Black_rot/image (124).jpg")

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

N_RAW = 47146
N_AUG = 127404
SCALE = 0.5
SIGMA = 1.5
JPEG_Q = 40


def card(fig, x, y, w, h, edge=EDGE, face=BG, r=0.014, lw=1.2, z=1):
    fig.patches.append(FancyBboxPatch(
        (x, y), w, h, boxstyle=f"round,pad=0,rounding_size={r}",
        linewidth=lw, edgecolor=edge, facecolor=face,
        transform=fig.transFigure, zorder=z))


def degrade(img):
    """按讲稿的三步依次降质，返回四张图（原图 + 三步）。"""
    h, w = img.shape[:2]
    small = cv2.resize(img, (int(w * SCALE), int(h * SCALE)),
                       interpolation=cv2.INTER_AREA)
    step1 = cv2.resize(small, (w, h), interpolation=cv2.INTER_LINEAR)
    step2 = cv2.GaussianBlur(step1, (0, 0), SIGMA)
    ok, buf = cv2.imencode(".jpg", step2, [cv2.IMWRITE_JPEG_QUALITY, JPEG_Q])
    step3 = cv2.imdecode(buf, cv2.IMREAD_COLOR)
    return [img, step1, step2, step3]


def main():
    bgr = cv2.imread(str(SRC))
    steps = [cv2.cvtColor(s, cv2.COLOR_BGR2RGB) for s in degrade(bgr)]

    fig = plt.figure(figsize=(12.8, 7.2), dpi=200, facecolor=BG)

    # ---------------- 页眉 ----------------
    fig.patches.append(Rectangle((0, 0.890), 1, 0.110, transform=fig.transFigure,
                                 facecolor=GREEN, edgecolor="none", zorder=2))
    fig.text(0.030, 0.958, "把图传的损伤搬进训练集", color="white",
             fontsize=26, fontweight="bold", va="center")
    fig.text(0.970, 0.950, "同一片叶子，三步降质", color="#DFF3E6",
             fontsize=12, ha="right", va="center")

    # ---------------- 四步 ----------------
    panes = [
        (steps[0], "原图", "清晰验证集里就是这样", GREEN_D, GREEN_L),
        (steps[1], "① 分辨率不足", f"缩到 {SCALE:.1f} 再放大", GOLD, "#FCF6E8"),
        (steps[2], "② 低通变糊", f"高斯模糊 σ = {SIGMA:.1f}", RED, RED_L),
        (steps[3], "③ 编码损伤", f"JPEG 质量 {JPEG_Q} ≈ 图传画面", RED, RED_L),
    ]
    x0, w, gap = 0.032, 0.222, 0.012
    for i, (img, title, note, tint, face) in enumerate(panes):
        cx = x0 + i * (w + gap)
        card(fig, cx, 0.375, w, 0.485, edge=tint, face=BG, lw=1.6)
        fig.text(cx + w / 2, 0.830, title, color=tint, fontsize=13.5,
                 fontweight="bold", ha="center", va="center", zorder=8)
        side = 0.196
        ax = fig.add_axes([cx + (w - side) / 2, 0.440, side, side * 12.8 / 7.2])
        ax.set_zorder(5)
        ax.imshow(img)
        ax.set_xticks([])
        ax.set_yticks([])
        for s in ax.spines.values():
            s.set_color(EDGE)
        ax.zorder = 5
        fig.text(cx + w / 2, 0.412, note, color=SUB, fontsize=10.5,
                 ha="center", va="center", zorder=8)
        if i:
            fig.patches.append(FancyArrowPatch(
                (cx - gap + 0.001, 0.618), (cx - 0.001, 0.618),
                arrowstyle="-|>", mutation_scale=14, linewidth=2.0,
                color="#9BB3A6", transform=fig.transFigure, zorder=8))

    # ---------------- 数据量 ----------------
    card(fig, 0.032, 0.192, 0.936, 0.150)
    fig.text(0.060, 0.316, "原始训练图", color=SUB, fontsize=11.5, va="center")
    fig.text(0.060, 0.250, f"{N_RAW:,}", color=INK, fontsize=30, fontweight="bold",
             va="center")
    fig.patches.append(FancyArrowPatch(
        (0.235, 0.268), (0.330, 0.268), arrowstyle="-|>", mutation_scale=18,
        linewidth=2.2, color=GREEN, transform=fig.transFigure, zorder=5))
    fig.text(0.283, 0.300, "每张再加 2 个退化副本", color=GREEN_D, fontsize=11.5,
             ha="center", va="center", fontweight="bold")
    fig.text(0.360, 0.316, "训练集", color=SUB, fontsize=11.5, va="center")
    fig.text(0.360, 0.250, f"{N_AUG:,}", color=GREEN_D, fontsize=30,
             fontweight="bold", va="center")

    fig.text(0.700, 0.316, "标签一个没改", color=INK, fontsize=15, fontweight="bold",
             va="center")
    fig.text(0.700, 0.250, "只是多给了模型一批“糊的同一张图”", color=SUB,
             fontsize=12, va="center")

    # ---------------- 底部结论 ----------------
    fig.patches.append(FancyBboxPatch(
        (0.032, 0.048), 0.936, 0.118,
        boxstyle="round,pad=0,rounding_size=0.012",
        linewidth=0, facecolor=GREEN_D,
        transform=fig.transFigure, zorder=2))
    fig.text(0.058, 0.107, "标签不变，分布向真实链路靠拢", color="white",
             fontsize=19, fontweight="bold", va="center", zorder=4)
    fig.text(0.960, 0.107, f"验证集固定用 scale={SCALE} · σ={SIGMA} · JPEG {JPEG_Q}",
             color="#B9DCC5", fontsize=11.5, ha="right", va="center", zorder=4)

    out = OUT / "退化增强报告图.png"
    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=200, facecolor=BG)
    print(f"已生成: {out}")
    print(f"  原图 {SRC.name}，{N_RAW:,} → {N_AUG:,}")


if __name__ == "__main__":
    main()
