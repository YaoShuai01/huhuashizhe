# -*- coding: utf-8 -*-
"""生成「模型选型」报告图（16:9 · 200 DPI）—— 少字版

给评委看，只留：三个架构各一张小示意图 + 一句判断，一张算力曲线，四个实测数字。
数字出处：
  参数量 5,492,967 → 本地 best.pt 逐层累加（5.49 M）
  20.96 MB        → best_float32.tflite / best.onnx 文件大小
  104 ms          → 真机 CPU 单帧推理（v3.13.2）
  99.9%           → runs/run_100-40-320/results.csv 第 100 轮 top-1
  曲线            → 复杂度推算：卷积 ∝ 像素数，注意力 ∝ token 数平方
                    320 输入按 16×16 切块 = 400 个 token

用法：python make_selection_figure.py
"""

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, FancyBboxPatch, Rectangle

BASE = Path(__file__).resolve().parent
OUT = BASE / "runs" / "convert_exp"

BG = "#FFFFFF"
INK = "#1F2A24"
SUB = "#66756C"
GREEN = "#2E9E5B"
GREEN_L = "#EAF6EF"
GREEN_D = "#1F7A45"
GREEN_M = "#7FC8A0"
RED = "#D64545"
RED_L = "#FBECEC"
GRAY = "#9AA8A0"
EDGE = "#DCE6DF"
GOLD = "#B8860B"
LINE = "#DCE6DF"

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "SimSun"]
plt.rcParams["axes.unicode_minus"] = False

PARAMS = 5_492_967
SIZE_MB = 20.96
LAT_MS = 104
TOP1 = 99.9

SIZES = [160, 224, 320, 448, 640]
CNN_REL = [(s / 320) ** 2 for s in SIZES]
ATT_REL = [(s / 320) ** 4 for s in SIZES]


def card(fig, x, y, w, h, edge=EDGE, face=BG, r=0.012, lw=1.0, z=1):
    fig.patches.append(FancyBboxPatch(
        (x, y), w, h, boxstyle=f"round,pad=0,rounding_size={r}",
        linewidth=lw, edgecolor=edge, facecolor=face,
        transform=fig.transFigure, zorder=z))


def chip(fig, x, y, text, color, face, w=0.062, h=0.032):
    fig.patches.append(FancyBboxPatch(
        (x, y), w, h, boxstyle="round,pad=0,rounding_size=0.007",
        linewidth=0.9, edgecolor=color, facecolor=face,
        transform=fig.transFigure, zorder=5))
    fig.text(x + w / 2, y + h / 2, text, color=color, fontsize=7.6,
             fontweight="bold", ha="center", va="center", zorder=6)


def icon_axes(fig, x, y, w, h):
    ax = fig.add_axes([x, y, w, h])
    ax.set_zorder(5)
    ax.patch.set_visible(False)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    return ax


def icon_transformer(fig, x, y, w, h):
    ax = icon_axes(fig, x, y, w, h)
    pts = [(0.14 + 0.24 * i, 0.14 + 0.24 * j) for i in range(4) for j in range(4)]
    for a, b in ((0, 15), (3, 12), (1, 14), (4, 11), (7, 13)):
        ax.plot([pts[a][0], pts[b][0]], [pts[a][1], pts[b][1]],
                color=RED, lw=0.8, alpha=0.55, zorder=2)
    for px, py in pts:
        ax.plot(px, py, "o", ms=2.4, color=RED, alpha=0.85, zorder=3)


def icon_gnn(fig, x, y, w, h):
    ax = icon_axes(fig, x, y, w, h)
    nodes = [(0.16, 0.18), (0.46, 0.10), (0.80, 0.22),
             (0.22, 0.56), (0.58, 0.48), (0.86, 0.62), (0.44, 0.86)]
    edges = [(0, 1), (1, 2), (0, 3), (3, 4), (4, 5), (1, 4), (4, 6), (3, 6)]
    for a, b in edges:
        ax.plot([nodes[a][0], nodes[b][0]], [nodes[a][1], nodes[b][1]],
                color=GRAY, lw=0.9, zorder=2)
    for i, (px, py) in enumerate(nodes):
        ax.add_patch(Circle((px, py), 0.055, facecolor=BG,
                            edgecolor=RED if i % 2 == 0 else GRAY, lw=1.2, zorder=3))


def icon_cnn(fig, x, y, w, h):
    ax = icon_axes(fig, x, y, w, h)
    n, cell, gap = 5, 0.162, 0.020
    for i in range(n):
        for j in range(n):
            ax.add_patch(Rectangle((0.05 + i * (cell + gap), 0.05 + j * (cell + gap)),
                                   cell, cell, facecolor="#F2F5F3", edgecolor=LINE,
                                   lw=0.6, zorder=2))
    # 中心 3×3 卷积窗：只在局部取特征
    ax.add_patch(Rectangle((0.05 + (cell + gap) - 0.014, 0.05 + (cell + gap) - 0.014),
                           cell * 3 + gap * 2 + 0.028, cell * 3 + gap * 2 + 0.028,
                           facecolor=GREEN_M, alpha=0.45, edgecolor=GREEN, lw=1.4,
                           zorder=4))


def main():
    fig = plt.figure(figsize=(12.8, 7.2), dpi=200, facecolor=BG)

    # ---------------- 页眉 ----------------
    fig.patches.append(Rectangle((0, 0.90), 1, 0.10, transform=fig.transFigure,
                                 facecolor=GREEN, edgecolor="none", zorder=2))
    fig.text(0.032, 0.958, "模型选型：为什么是 CNN", color="white",
             fontsize=22, fontweight="bold", va="center")
    fig.text(0.968, 0.952, "320 输入 · 39 类 · 离线 · 手机 CPU", color="#DFF3E6",
             fontsize=10, ha="right", va="center")

    # ---------------- 三个架构：图标 + 判断 + 三项体检 ----------------
    cards = [
        ("Transformer", "手机扛不住", "400 token · 16 万对/层",
         (False, False, True), "不采用", RED, RED_L, icon_transformer, False),
        ("GNN", "任务不对口", "叶子没有天然图结构",
         (True, True, False), "不采用", RED, RED_L, icon_gnn, False),
        ("CNN", "三项全过", "5.49 M · 20.96 MB · 104 ms",
         (True, True, True), "采用", GREEN, GREEN_L, icon_cnn, True),
    ]
    cw, ch, cy = 0.300, 0.315, 0.545
    for i, (name, phrase, support, checks, verdict, color, face, icon, picked) in \
            enumerate(cards):
        cx = 0.032 + i * 0.318
        card(fig, cx, cy, cw, ch, edge=GREEN if picked else EDGE,
             face=GREEN_L if picked else BG, r=0.014, lw=1.6 if picked else 1.0)
        icon(fig, cx + 0.018, cy + 0.120, 0.100, 0.145)
        fig.text(cx + 0.130, cy + 0.243, name, color=INK, fontsize=13,
                 fontweight="bold", va="center")
        fig.text(cx + 0.130, cy + 0.200, phrase, color=color, fontsize=9.5,
                 va="center")
        # 三项体检：算力 / 内存 / 匹配
        for k, (label, ok) in enumerate(zip(("算力", "内存", "匹配"), checks)):
            mx = cx + 0.132 + k * 0.052
            fig.text(mx, cy + 0.158, "√" if ok else "×",
                     color=GREEN if ok else RED, fontsize=9.5, fontweight="bold",
                     va="center")
            fig.text(mx + 0.013, cy + 0.158, label, color=SUB, fontsize=8,
                     va="center")
        fig.text(cx + 0.132, cy + 0.116, support, color=SUB, fontsize=7.4,
                 va="center")
        chip(fig, cx + 0.130, cy + 0.046, verdict, color, face)

    # ---------------- 算力曲线 ----------------
    card(fig, 0.032, 0.195, 0.936, 0.320)
    fig.text(0.052, 0.478, "输入放大，算力怎么涨", color=INK, fontsize=11.5,
             fontweight="bold", va="center")
    fig.text(0.968, 0.478, "以 320 输入为 1", color=SUB, fontsize=8.5,
             ha="right", va="center")

    ax = fig.add_axes([0.088, 0.272, 0.860, 0.150])
    ax.set_zorder(5)
    ax.patch.set_facecolor(BG)
    x = list(range(len(SIZES)))
    ax.plot(x, ATT_REL, marker="o", markersize=5, linewidth=2.4, color=RED,
            label="Transformer", zorder=4)
    ax.plot(x, CNN_REL, marker="s", markersize=4.4, linewidth=2.4, color=GREEN,
            label="CNN", zorder=4)
    ax.fill_between(x, CNN_REL, ATT_REL, color=RED, alpha=0.06, zorder=2)
    ax.set_xticks(x)
    ax.set_xticklabels([str(s) for s in SIZES], fontsize=8.5, color=SUB)
    ax.set_yticks([0, 4, 8, 12, 16])
    ax.tick_params(axis="y", labelsize=8, colors=SUB)
    ax.set_ylim(0, 18)
    ax.set_xlim(-0.3, 4.75)
    ax.grid(axis="y", color="#EEF2EF", linewidth=0.9)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(EDGE)
    ax.axvline(2, color=GOLD, linestyle="--", linewidth=1.1, zorder=3)
    ax.text(2.1, 15.4, "我们用 320", color=GOLD, fontsize=8.5, fontweight="bold")
    ax.annotate("×16", xy=(4.06, ATT_REL[-1]), color=RED, fontsize=11,
                fontweight="bold", va="center")
    ax.annotate("×4", xy=(4.06, CNN_REL[-1]), color=GREEN, fontsize=11,
                fontweight="bold", va="center")
    ax.legend(loc="upper left", fontsize=8.5, frameon=False, handlelength=1.8)

    fig.text(0.052, 0.222,
             "320 输入按 16×16 切块 = 400 个 token；分辨率翻倍，注意力算力翻 16 倍，卷积只翻 4 倍",
             color=SUB, fontsize=8.2, va="center")

    # ---------------- 底部：一句结论 + 四个数字 ----------------
    fig.patches.append(FancyBboxPatch(
        (0.032, 0.045), 0.936, 0.122,
        boxstyle="round,pad=0,rounding_size=0.012",
        linewidth=0, facecolor=GREEN_D,
        transform=fig.transFigure, zorder=2))
    fig.text(0.058, 0.106, "先算得动，再谈精度", color="white", fontsize=17,
             fontweight="bold", va="center", zorder=4)

    kpis = [(f"{PARAMS / 1e6:.2f} M", "参数"),
            (f"{SIZE_MB:.2f} MB", "体积"),
            (f"{LAT_MS} ms", "单帧"),
            (f"{TOP1:.1f}%", "准确率")]
    x0 = 0.430
    for val, note in kpis:
        fig.text(x0, 0.112, val, color="white", fontsize=15, fontweight="bold",
                 va="center", zorder=4)
        fig.text(x0, 0.068, note, color="#B9DCC5", fontsize=8, va="center", zorder=4)
        x0 += 0.135

    out = OUT / "模型选型报告图.png"
    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=200, facecolor=BG)
    print(f"已生成: {out}")
    print(f"  参数 {PARAMS} / {SIZE_MB} MB / {LAT_MS} ms / top-1 {TOP1}%")
    print(f"  640 输入相对算力：注意力 ×{ATT_REL[-1]:.0f}，卷积 ×{CNN_REL[-1]:.0f}")


if __name__ == "__main__":
    main()
