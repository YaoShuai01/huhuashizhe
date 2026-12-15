# -*- coding: utf-8 -*-
"""生成「数据闭环」报告图（16:9 · 200 DPI）—— 环形版

把这一页的四步压成一个环：识别 → 拦截 → 回流 → 再训练，
环心放一圈闭环的收益，右侧放两个准确率。字数按“每块一行”控制。

数字沿用页面口径（experiment_out/acc_data.json，8300 张验证）：
  480p 验证集 72.90% → 99.08%，+26.18 pp
  训练集 127,404 张（含 480p 图传增广），验证 8,300 张

用法：python make_loop_figure.py
"""

import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Ellipse, FancyArrowPatch, FancyBboxPatch, Rectangle

BASE = Path(__file__).resolve().parent
OUT = BASE / "runs" / "convert_exp"

BG = "#FFFFFF"
INK = "#1F2A24"
SUB = "#5D6B62"
GREEN = "#2E9E5B"
GREEN_L = "#EFF8F2"
GREEN_D = "#1F7A45"
RED = "#D64545"
EDGE = "#CFE0D5"

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "SimSun"]
plt.rcParams["axes.unicode_minus"] = False

ACC_A = 72.90
ACC_B = 99.08
N_TRAIN = 127404
N_VAL = 8300


def node(fig, cx, cy, num, name, desc, tint=GREEN_D):
    w, h = 0.150, 0.092
    fig.patches.append(FancyBboxPatch(
        (cx - w / 2, cy - h / 2), w, h,
        boxstyle="round,pad=0,rounding_size=0.010",
        linewidth=1.8, edgecolor=tint, facecolor=BG,
        transform=fig.transFigure, zorder=6))
    fig.text(cx - w / 2 + 0.012, cy + 0.021, num, color=tint, fontsize=13,
             fontweight="bold", va="center", zorder=7)
    fig.text(cx - w / 2 + 0.042, cy + 0.021, name, color=INK, fontsize=14.5,
             fontweight="bold", va="center", zorder=7)
    fig.text(cx, cy - 0.024, desc, color=SUB, fontsize=11.5, ha="center",
             va="center", zorder=7)


def main():
    fig = plt.figure(figsize=(12.8, 7.2), dpi=200, facecolor=BG)

    # ---------------- 标题 ----------------
    fig.text(0.045, 0.930, "一次识别，怎么变成下一版模型", color=INK, fontsize=27,
             fontweight="bold", va="center")
    fig.patches.append(Rectangle((0.045, 0.884), 0.085, 0.008,
                                 transform=fig.transFigure, facecolor=GREEN,
                                 edgecolor="none", zorder=3))

    # ---------------- 环 ----------------
    cx, cy = 0.275, 0.500
    rx, ry = 0.138, 0.245
    fig.patches.append(Ellipse((cx, cy), 2 * rx, 2 * ry, fill=False,
                               linestyle=(0, (4, 4)), linewidth=1.6,
                               edgecolor=EDGE, transform=fig.transFigure,
                               zorder=2))

    node(fig, cx, cy + ry, "01", "识别", "每次巡检记一条")
    node(fig, cx + rx, cy, "02", "拦截", "置信度 < 0.5 才留")
    node(fig, cx, cy - ry, "03", "回流", f"{N_TRAIN:,} 张训练")
    node(fig, cx - rx, cy, "04", "再训练", "13 版 · A/B 后发布")

    # 环心收益
    fig.text(cx, cy + 0.045, f"+{ACC_B - ACC_A:.1f}", color=GREEN_D,
             fontsize=30, fontweight="bold", ha="center", va="center", zorder=6)
    fig.text(cx, cy + 0.002, "个点", color=SUB, fontsize=13, ha="center",
             va="center", zorder=6)
    fig.text(cx, cy - 0.048, "一圈闭环", color=SUB, fontsize=13, ha="center",
             va="center", zorder=6)

    # ---------------- 右侧：两个准确率 ----------------
    fig.patches.append(Rectangle((0.560, 0.180), 0.410, 0.680,
                                 transform=fig.transFigure, facecolor=GREEN_L,
                                 edgecolor="none", zorder=2))
    fig.text(0.588, 0.790, "480p 验证集", color=SUB, fontsize=13.5, va="center",
             zorder=4)

    fig.text(0.588, 0.695, f"{ACC_A:.2f}%", color=RED, fontsize=32,
             fontweight="bold", va="center", zorder=4)
    fig.text(0.588, 0.625, "没加退化数据", color=SUB, fontsize=12.5, va="center",
             zorder=4)

    fig.patches.append(FancyArrowPatch(
        (0.600, 0.575), (0.600, 0.485), arrowstyle="-|>", mutation_scale=22,
        linewidth=2.6, color=GREEN, transform=fig.transFigure, zorder=5))

    fig.text(0.588, 0.415, f"{ACC_B:.2f}%", color=GREEN_D, fontsize=36,
             fontweight="bold", va="center", zorder=4)
    fig.text(0.588, 0.345, "加了回流 + 退化", color=SUB, fontsize=12.5,
             va="center", zorder=4)

    fig.text(0.588, 0.255, f"训练 {N_TRAIN:,} 张 · 验证 {N_VAL:,} 张", color=SUB,
             fontsize=12.5, va="center", zorder=4)
    fig.text(0.588, 0.212, "39 类 · 结构、体积、耗时都没变", color=SUB,
             fontsize=12.5, va="center", zorder=4)

    # ---------------- 底部一句 ----------------
    fig.patches.append(Rectangle((0.045, 0.090), 0.925, 0.006,
                                 transform=fig.transFigure, facecolor=GREEN,
                                 edgecolor="none", zorder=3))
    fig.text(0.045, 0.048, "识别即入库，入库即可回流", color=INK, fontsize=20,
             fontweight="bold", va="center")

    out = OUT / "数据闭环报告图.png"
    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=200, facecolor=BG)
    print(f"已生成: {out}")
    print(f"  {ACC_A:.2f}% → {ACC_B:.2f}%（+{ACC_B - ACC_A:.2f} pp）")


if __name__ == "__main__":
    main()
