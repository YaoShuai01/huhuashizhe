# -*- coding: utf-8 -*-
"""生成「成像几何标定」左栏图（竖版 · 200 DPI）

PPT 右侧的实拍图不能动，所以这张只做左半边：光路 + GSD + 尺度换算。
画布按 PPT 左栏比例做（约 0.87，略竖），贴进去正好填满左侧。

数字都是算出来的（与三大约束图、讲稿一致）：
  地面宽度 = 2 × 1.0 × tan30° = 1.155 m
  GSD      = 1154.7 mm ÷ 640 px = 1.80 mm/px
  叶子     = 150 ÷ 1.804 ≈ 83 px，80 ÷ 1.804 ≈ 44 px
  病斑     = 3 ÷ 1.804 ≈ 1.66 px；缩到 320 输入只剩 0.83 px

用法：python make_geometry_figure.py
"""

import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Ellipse, FancyBboxPatch, Polygon, Rectangle

BASE = Path(__file__).resolve().parent
OUT = BASE / "runs" / "convert_exp"

BG = "#FFFFFF"
INK = "#1F2A24"
SUB = "#5D6B62"
GREEN = "#2E9E5B"
GREEN_L = "#EAF6EF"
GREEN_D = "#1F7A45"
GREEN_M = "#7FC8A0"
RED = "#D64545"
GOLD = "#B8860B"
EDGE = "#DCE6DF"

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "SimSun"]
plt.rcParams["axes.unicode_minus"] = False

H = 1.0
FOV = 60.0
W_PX = 640
GROUND = 2 * H * math.tan(math.radians(FOV / 2))
GSD_MM = GROUND * 1000 / W_PX
LEAF_W_PX = 150 / GSD_MM
LEAF_H_PX = 80 / GSD_MM
SPOT_PX = 3.0 / GSD_MM
SPOT_PX_320 = SPOT_PX * 320 / W_PX


def card(fig, x, y, w, h, edge=EDGE, face=BG, r=0.014, lw=1.2, z=1):
    fig.patches.append(FancyBboxPatch(
        (x, y), w, h, boxstyle=f"round,pad=0,rounding_size={r}",
        linewidth=lw, edgecolor=edge, facecolor=face,
        transform=fig.transFigure, zorder=z))


def main():
    fig = plt.figure(figsize=(7.2, 8.3), dpi=200, facecolor=BG)

    # 顶部小标题（PPT 上已有大标题，这里只做定位）
    fig.text(0.06, 0.962, "成像几何标定", color=INK, fontsize=24, fontweight="bold",
             va="center")
    fig.text(0.94, 0.962, "无人机图传 · 航高 1 m", color=SUB, fontsize=13,
             ha="right", va="center")

    # ---------------- 光路 ----------------
    ax = fig.add_axes([0.06, 0.415, 0.88, 0.505])
    ax.set_zorder(5)
    ax.patch.set_visible(False)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")

    # 无人机
    ax.plot([0.40, 0.60], [0.905, 0.905], color=INK, lw=4, solid_capstyle="round")
    for dx in (-0.105, 0.105):
        ax.plot([0.5 + dx * 0.55, 0.5 + dx], [0.905, 0.955], color=INK, lw=2.2)
        ax.plot([0.5 + dx - 0.045, 0.5 + dx + 0.045], [0.955, 0.955],
                color=GREEN, lw=3.2, solid_capstyle="round")
    ax.add_patch(Rectangle((0.470, 0.862), 0.060, 0.034, facecolor=INK,
                           edgecolor="none"))
    ax.text(0.5, 0.985, "无人机", fontsize=13, color=SUB, ha="center", va="bottom")

    # 视场锥
    ax.add_patch(Polygon([(0.5, 0.850), (0.5 - 0.32, 0.170), (0.5 + 0.32, 0.170)],
                         closed=True, facecolor=GREEN_L, edgecolor=GREEN, lw=1.6))
    ax.text(0.545, 0.790, "60°", fontsize=15, color=GREEN_D, fontweight="bold")

    # 地面与叶子
    ax.plot([0.03, 0.97], [0.170, 0.170], color=INK, lw=2.6)
    ax.add_patch(Ellipse((0.5, 0.170), 0.083, 0.034, facecolor=GREEN_M,
                         edgecolor=GREEN_D, lw=1.2, zorder=4))
    ax.text(0.5, 0.222, "15 cm 的叶子", fontsize=13, color=GREEN_D,
            ha="center", va="bottom")

    # 地面宽度
    ax.annotate("", xy=(0.18, 0.090), xytext=(0.82, 0.090),
                arrowprops=dict(arrowstyle="<->", color=GREEN_D, lw=1.8))
    ax.text(0.5, 0.040, "地面 1.15 m = 图传 640 px", fontsize=15, color=GREEN_D,
            ha="center", va="center", fontweight="bold")

    # 航高
    ax.annotate("", xy=(0.900, 0.170), xytext=(0.900, 0.850),
                arrowprops=dict(arrowstyle="<->", color=GOLD, lw=1.8))
    ax.text(0.925, 0.510, "1.0 m", fontsize=15, color=GOLD, rotation=90,
            va="center", ha="left", fontweight="bold")

    # ---------------- GSD 公式 ----------------
    fig.text(0.06, 0.345, f"1.15 m ÷ 640 px = {GSD_MM:.1f} mm/px", color=INK,
             fontsize=28, fontweight="bold", va="center")
    fig.text(0.06, 0.298, "每 1 个像素，对应地面 1.8 毫米", color=SUB,
             fontsize=15, va="center")

    # ---------------- 尺度换算 ----------------
    card(fig, 0.06, 0.055, 0.88, 0.205, edge=GREEN, face=GREEN_L, r=0.016, lw=1.6)
    fig.text(0.09, 0.228, "尺度换算", color=GREEN_D, fontsize=17, fontweight="bold",
             va="center")
    fig.text(0.09, 0.168, f"15 × 8 cm 油菜叶 ≈ {LEAF_W_PX:.0f} × {LEAF_H_PX:.0f} px",
             color=INK, fontsize=20, fontweight="bold", va="center")
    fig.text(0.09, 0.108, f"3 mm 病斑 ≈ {SPOT_PX:.1f} px，已接近单像素",
             color=RED, fontsize=20, fontweight="bold", va="center")
    fig.text(0.91, 0.072, f"缩到 320 输入只剩 {SPOT_PX_320:.2f} px", color=SUB,
             fontsize=13, ha="right", va="center")

    out = OUT / "成像几何报告图.png"
    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=200, facecolor=BG)
    print(f"已生成: {out}")
    print(f"  地面 {GROUND:.3f} m / GSD {GSD_MM:.3f} mm/px")
    print(f"  叶 {LEAF_W_PX:.1f}×{LEAF_H_PX:.1f} px / 病斑 {SPOT_PX:.2f} px"
          f"（320 输入 {SPOT_PX_320:.2f} px）")


if __name__ == "__main__":
    main()
