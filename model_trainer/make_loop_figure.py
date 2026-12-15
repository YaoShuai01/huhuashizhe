# -*- coding: utf-8 -*-
"""生成「数据闭环」报告图（16:9 · 200 DPI）—— 精装版

四步压成环形，但视觉做满：浅绿渐变底、带阴影的卡片、粗圆环、
环心圆牌、右侧数据卡、底部胶囊条。文字仍然是一块一行。

数字沿用页面口径（experiment_out/acc_data.json，8300 张验证）：
  480p 验证集 72.90% → 99.08%，+26.18 pp

用法：python make_loop_figure.py
"""

from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.patches import Circle, Ellipse, FancyArrowPatch, FancyBboxPatch

BASE = Path(__file__).resolve().parent
OUT = BASE / "runs" / "convert_exp"

INK = "#15301F"
SUB = "#5D6B62"
GREEN = "#2E9E5B"
GREEN_D = "#1B6B3D"
GREEN_L = "#E9F6EE"
RED = "#D64545"
WHITE = "#FFFFFF"

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "SimSun"]
plt.rcParams["axes.unicode_minus"] = False

ACC_A = 72.90
ACC_B = 99.08
N_TRAIN = 127404
N_VAL = 8300

W_IN, H_IN = 12.8, 7.2


def shadow(fig, x, y, w, h, r=0.012, layers=4, z=3):
    for i in range(layers, 0, -1):
        fig.patches.append(FancyBboxPatch(
            (x, y - 0.0030 * i), w, h,
            boxstyle=f"round,pad=0,rounding_size={r}",
            linewidth=0, facecolor="#12301F", alpha=0.026 * i,
            transform=fig.transFigure, zorder=z))


def card(fig, x, y, w, h, r=0.012, face=WHITE, edge=None, lw=0, z=4):
    shadow(fig, x, y, w, h, r=r, z=z - 1)
    fig.patches.append(FancyBboxPatch(
        (x, y), w, h, boxstyle=f"round,pad=0,rounding_size={r}",
        linewidth=lw, edgecolor=edge if edge else "none", facecolor=face,
        transform=fig.transFigure, zorder=z))


def node(fig, cx, cy, num, name, desc):
    w, h = 0.160, 0.108
    card(fig, cx - w / 2, cy - h / 2, w, h, r=0.010)
    rx = 0.0135
    ry = rx * W_IN / H_IN
    fig.patches.append(Ellipse((cx - w / 2 + 0.030, cy + 0.016), 2 * rx, 2 * ry,
                               facecolor=GREEN, edgecolor="none",
                               transform=fig.transFigure, zorder=6))
    fig.text(cx - w / 2 + 0.030, cy + 0.014, num, color="white", fontsize=10.5,
             fontweight="bold", ha="center", va="center", zorder=7)
    fig.text(cx - w / 2 + 0.052, cy + 0.017, name, color=INK, fontsize=15,
             fontweight="bold", va="center", zorder=7)
    fig.text(cx - w / 2 + 0.052, cy - 0.023, desc, color=SUB, fontsize=12,
             va="center", zorder=7)


def main():
    fig = plt.figure(figsize=(W_IN, H_IN), dpi=200, facecolor="white")

    # ---------------- 渐变底 ----------------
    axbg = fig.add_axes([0, 0, 1, 1])
    axbg.set_zorder(0)
    axbg.axis("off")
    grad = np.linspace(0, 1, 256).reshape(-1, 1)
    cmap = LinearSegmentedColormap.from_list("bg", ["#FFFFFF", "#E7F5EC"])
    axbg.imshow(grad, cmap=cmap, aspect="auto", extent=[0, 1, 0, 1],
                origin="lower")

    # ---------------- 页眉 ----------------
    axh = fig.add_axes([0, 0.885, 1, 0.115])
    axh.set_zorder(1)
    axh.axis("off")
    hgrad = np.linspace(0, 1, 256).reshape(1, -1)
    hcmap = LinearSegmentedColormap.from_list("hd", ["#17603A", "#3AA86A"])
    axh.imshow(hgrad, cmap=hcmap, aspect="auto", extent=[0, 1, 0, 1])
    fig.text(0.045, 0.942, "一次识别，怎么变成下一版模型", color="white",
             fontsize=26, fontweight="bold", va="center", zorder=3)
    fig.text(0.958, 0.935, "39 类 · 数据闭环", color="#D6F0DF", fontsize=12.5,
             ha="right", va="center", zorder=3)

    # ---------------- 环 ----------------
    cx, cy = 0.285, 0.495
    rx, ry = 0.148, 0.222
    fig.patches.append(Ellipse((cx, cy), 2 * rx, 2 * ry, fill=False,
                               linewidth=13, edgecolor="#D5EFDF",
                               transform=fig.transFigure, zorder=2))

    node(fig, cx, cy + ry, "01", "识别", "每次巡检记一条")
    node(fig, cx + rx, cy, "02", "拦截", "置信度 < 0.5 才留")
    node(fig, cx, cy - ry, "03", "回流", f"{N_TRAIN:,} 张训练")
    node(fig, cx - rx, cy, "04", "再训练", "13 版 · A/B 发布")

    # 环心圆牌
    crx, cry = 0.052, 0.092
    shadow(fig, cx - crx, cy - cry, 2 * crx, 2 * cry, r=0.060, layers=6, z=3)
    fig.patches.append(Ellipse((cx, cy), 2 * crx, 2 * cry, facecolor=WHITE,
                               edgecolor=GREEN, linewidth=2.4,
                               transform=fig.transFigure, zorder=5))
    fig.text(cx, cy + 0.040, f"+{ACC_B - ACC_A:.1f}", color=GREEN_D,
             fontsize=26, fontweight="bold", ha="center", va="center", zorder=6)
    fig.text(cx, cy - 0.006, "个点", color=SUB, fontsize=11.5, ha="center",
             va="center", zorder=6)
    fig.text(cx, cy - 0.044, "一圈闭环", color=SUB, fontsize=11.5, ha="center",
             va="center", zorder=6)

    # ---------------- 右侧数据卡 ----------------
    card(fig, 0.575, 0.205, 0.385, 0.625, r=0.018)
    fig.text(0.605, 0.782, "480p 验证集", color=SUB, fontsize=13.5, va="center",
             zorder=6)

    fig.text(0.605, 0.690, f"{ACC_A:.2f}%", color=RED, fontsize=31,
             fontweight="bold", va="center", zorder=6)
    fig.text(0.605, 0.622, "没加退化数据", color=SUB, fontsize=12, va="center",
             zorder=6)

    fig.patches.append(FancyArrowPatch(
        (0.617, 0.575), (0.617, 0.487), arrowstyle="-|>", mutation_scale=20,
        linewidth=2.4, color=GREEN, transform=fig.transFigure, zorder=6))

    fig.text(0.605, 0.418, f"{ACC_B:.2f}%", color=GREEN_D, fontsize=35,
             fontweight="bold", va="center", zorder=6)
    fig.text(0.605, 0.350, "加了回流 + 退化", color=SUB, fontsize=12, va="center",
             zorder=6)

    fig.patches.append(FancyBboxPatch(
        (0.605, 0.316), 0.325, 0.0022, boxstyle="round,pad=0,rounding_size=0.001",
        linewidth=0, facecolor="#DCE6DF", transform=fig.transFigure, zorder=6))

    fig.text(0.605, 0.272, f"训练 {N_TRAIN:,} 张 · 验证 {N_VAL:,} 张", color=SUB,
             fontsize=12, va="center", zorder=6)
    fig.text(0.605, 0.230, "结构、体积、耗时都没变", color=SUB, fontsize=12,
             va="center", zorder=6)

    # ---------------- 底部胶囊 ----------------
    shadow(fig, 0.045, 0.055, 0.910, 0.082, r=0.041, layers=5, z=3)
    fig.patches.append(FancyBboxPatch(
        (0.045, 0.058), 0.910, 0.078,
        boxstyle="round,pad=0,rounding_size=0.039",
        linewidth=0, facecolor=GREEN_D,
        transform=fig.transFigure, zorder=4))
    fig.text(0.075, 0.097, "识别即入库，入库即可回流", color="white", fontsize=19,
             fontweight="bold", va="center", zorder=5)
    fig.text(0.925, 0.097, "每一版模型都从现场长出来", color="#B9DCC5",
             fontsize=12.5, ha="right", va="center", zorder=5)

    out = OUT / "数据闭环报告图.png"
    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=200, facecolor="white")
    print(f"已生成: {out}")
    print(f"  {ACC_A:.2f}% → {ACC_B:.2f}%（+{ACC_B - ACC_A:.2f} pp）")


if __name__ == "__main__":
    main()
