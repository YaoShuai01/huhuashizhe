# -*- coding: utf-8 -*-
"""生成「频域分析：图传丢掉高频」报告图（16:9 · 200 DPI）

一句话结论：病斑纹理落在 0.30 这个频率上，而图传链路（高斯低通 σ=1.5）在 0.15 就截止，
到 0.30 只剩下 1.8% 的能量——模型再大也看不到已经被抹掉的东西。

数字全部按讲稿的公式算：
  H(f) = exp(-2π²σ²f²)，σ = 1.5
  f_c = 0.225/σ = 0.15，对应 H = e⁻¹ ≈ 36.8%
  H(0.30) = exp(-3.996) ≈ 1.8%
准确率沿用讲稿口径：清晰集 99.15% / 480p 图传 70.43%

用法：python make_freq_figure.py
"""

import math
from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Rectangle

BASE = Path(__file__).resolve().parent
OUT = BASE / "runs" / "convert_exp"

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

SIGMA = 1.5
F_C = 0.225 / SIGMA
F_SPOT = 0.30
H_C = math.exp(-2 * math.pi ** 2 * SIGMA ** 2 * F_C ** 2)
H_SPOT = math.exp(-2 * math.pi ** 2 * SIGMA ** 2 * F_SPOT ** 2)
ACC_CLEAR = 99.15
ACC_DEG = 70.43


def card(fig, x, y, w, h, edge=EDGE, face=BG, r=0.014, lw=1.2, z=1):
    fig.patches.append(FancyBboxPatch(
        (x, y), w, h, boxstyle=f"round,pad=0,rounding_size={r}",
        linewidth=lw, edgecolor=edge, facecolor=face,
        transform=fig.transFigure, zorder=z))


def main():
    fig = plt.figure(figsize=(12.8, 7.2), dpi=200, facecolor=BG)

    # ---------------- 页眉 ----------------
    fig.patches.append(Rectangle((0, 0.890), 1, 0.110, transform=fig.transFigure,
                                 facecolor=GREEN, edgecolor="none", zorder=2))
    fig.text(0.030, 0.958, "图传先抹掉了病斑的纹理", color="white",
             fontsize=26, fontweight="bold", va="center")
    fig.text(0.970, 0.950, "高斯低通 σ = 1.5 · 病斑特征频率 0.30", color="#DFF3E6",
             fontsize=12, ha="right", va="center")

    # ---------------- 左：频率响应 ----------------
    card(fig, 0.032, 0.200, 0.596, 0.665)
    fig.text(0.054, 0.822, "链路还保留多少（纵轴＝保留比例）", color=INK, fontsize=15,
             fontweight="bold", va="center")

    ax = fig.add_axes([0.092, 0.315, 0.480, 0.455])
    ax.set_zorder(5)
    ax.patch.set_facecolor(BG)
    f = np.linspace(0, 0.60, 400)
    h = np.exp(-2 * np.pi ** 2 * SIGMA ** 2 * f ** 2)
    ax.axvspan(0, F_C, color=GREEN, alpha=0.07, zorder=1)
    ax.axvspan(F_C, 0.60, color=RED, alpha=0.06, zorder=1)
    ax.plot(f, h, color=GREEN_D, linewidth=3.4, zorder=4)
    ax.axvline(F_C, color=GOLD, linestyle="--", linewidth=1.8, zorder=3)
    ax.axvline(F_SPOT, color=RED, linestyle="--", linewidth=1.8, zorder=3)
    ax.plot([F_C], [H_C], "o", markersize=7, color=GOLD, zorder=6)
    ax.plot([F_SPOT], [H_SPOT], "o", markersize=7, color=RED, zorder=6)

    ax.set_xlim(0, 0.60)
    ax.set_ylim(0, 1.05)
    ax.set_xticks([0, 0.15, 0.30, 0.45, 0.60])
    ax.set_yticks([0, 0.5, 1.0])
    ax.set_yticklabels(["0", "50%", "100%"])
    ax.tick_params(labelsize=11, colors=SUB)
    ax.set_xlabel("归一化频率", fontsize=11.5, color=SUB)
    ax.grid(axis="y", color="#EEF2EF", linewidth=1.0)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(EDGE)

    ax.annotate(f"链路截止 {F_C:.2f}\n还剩 {H_C * 100:.0f}%", xy=(F_C, H_C),
                xytext=(0.175, 0.66), color=GOLD, fontsize=12.5, fontweight="bold",
                arrowprops=dict(arrowstyle="-", color=GOLD, lw=1.2))
    ax.annotate(f"病斑 {F_SPOT:.2f}\n只剩 {H_SPOT * 100:.1f}%", xy=(F_SPOT, H_SPOT),
                xytext=(0.345, 0.30), color=RED, fontsize=12.5, fontweight="bold",
                arrowprops=dict(arrowstyle="-", color=RED, lw=1.2))
    ax.text(0.075, 0.90, "能传回来", color=GREEN_D, fontsize=12, ha="center",
            fontweight="bold")
    ax.text(0.465, 0.90, "被抹掉", color=RED, fontsize=12, ha="center",
            fontweight="bold")

    fig.text(0.054, 0.248, "H(f) = exp(−2π²σ²f²)，σ = 1.5", color=SUB, fontsize=12,
             va="center")

    # ---------------- 右：后果 ----------------
    card(fig, 0.646, 0.200, 0.322, 0.665)
    fig.text(0.668, 0.822, "掉的是看得见的那部分", color=INK, fontsize=15,
             fontweight="bold", va="center")

    fig.text(0.668, 0.712, f"{ACC_CLEAR:.2f}%", color=GREEN, fontsize=40,
             fontweight="bold", va="center")
    fig.text(0.668, 0.648, "清晰验证集", color=SUB, fontsize=13, va="center")

    fig.patches.append(FancyArrowPatch(
        (0.676, 0.622), (0.676, 0.516), arrowstyle="-|>", mutation_scale=22,
        linewidth=2.6, color=RED, transform=fig.transFigure, zorder=5))
    fig.text(0.694, 0.570, f"−{ACC_CLEAR - ACC_DEG:.1f}", color=RED, fontsize=17,
             fontweight="bold", va="center")

    fig.text(0.668, 0.452, f"{ACC_DEG:.2f}%", color=RED, fontsize=40,
             fontweight="bold", va="center")
    fig.text(0.668, 0.388, "480p 图传验证集", color=SUB, fontsize=13, va="center")

    fig.text(0.668, 0.300, "同一模型 · 同一输入尺寸", color=SUB, fontsize=12,
             va="center")
    fig.text(0.668, 0.256, "只换了画面清晰度", color=SUB, fontsize=12, va="center")

    # ---------------- 底部结论 ----------------
    fig.patches.append(FancyBboxPatch(
        (0.032, 0.048), 0.936, 0.122,
        boxstyle="round,pad=0,rounding_size=0.012",
        linewidth=0, facecolor=GREEN_D,
        transform=fig.transFigure, zorder=2))
    fig.text(0.058, 0.109, "瓶颈不是模型容量，是输入里能用来识别的高频没了", color="white",
             fontsize=19, fontweight="bold", va="center", zorder=4)

    out = OUT / "频域分析报告图.png"
    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=200, facecolor=BG)
    print(f"已生成: {out}")
    print(f"  f_c={F_C:.3f} → H={H_C * 100:.1f}%")
    print(f"  病斑 {F_SPOT:.2f} → H={H_SPOT * 100:.2f}%")


if __name__ == "__main__":
    main()
