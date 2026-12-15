# -*- coding: utf-8 -*-
"""生成「A/B 降质对照」报告图（16:9 · 200 DPI）—— 大字版

口径与讲稿、PPT 一致（ppt_work/ai_pages_latest.md、build_nn_macro.py）：
  A 组 仅清晰数据：清晰集 99.15% / 480p 降质集 70.43%
  B 组 清晰+降质混训：清晰集 99.32% / 480p 降质集 98.63%
验证集各 8300 张，两组同结构、同轮数，唯一变量是训练数据。

注意：experiment_out/acc_data.json 里存的是另一次运行（99.66/72.90/99.48/99.08），
     讲稿与 PPT 用的是上面这组，本图跟随讲稿口径。

用法：python make_ab_figure.py
"""

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Rectangle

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
BLUE = "#3D7BD6"
BLUE_L = "#ECF2FC"
EDGE = "#DCE6DF"

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "SimSun"]
plt.rcParams["axes.unicode_minus"] = False

A_CLEAN, A_DEG = 99.15, 70.43
B_CLEAN, B_DEG = 99.32, 98.63
N_VAL = 8300
DROP_A = A_CLEAN - A_DEG
DROP_B = B_CLEAN - B_DEG
GAIN = B_DEG - A_DEG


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
    fig.text(0.030, 0.958, "A/B 对照：只换训练数据", color="white",
             fontsize=26, fontweight="bold", va="center")
    fig.text(0.970, 0.950, "同一结构 · 同一轮数 · 唯一变量是训练数据", color="#DFF3E6",
             fontsize=12, ha="right", va="center")

    # ---------------- 左：分组柱状 ----------------
    card(fig, 0.032, 0.200, 0.596, 0.665)
    fig.text(0.054, 0.822, "验证集准确率（8300 张）", color=INK, fontsize=15,
             fontweight="bold", va="center")

    ax = fig.add_axes([0.088, 0.300, 0.512, 0.470])
    ax.set_zorder(5)
    ax.patch.set_facecolor(BG)
    groups = [0, 1]
    bw = 0.30
    a_vals = [A_CLEAN, A_DEG]
    b_vals = [B_CLEAN, B_DEG]
    ax.bar([g - 0.18 for g in groups], a_vals, width=bw, color=BLUE, zorder=3)
    ax.bar([g + 0.18 for g in groups], b_vals, width=bw, color=RED, zorder=3)
    for g, v in zip(groups, a_vals):
        ax.text(g - 0.18, v + 1.5, f"{v:.2f}%", ha="center", va="bottom",
                fontsize=15, fontweight="bold", color=BLUE if v > 90 else RED)
    for g, v in zip(groups, b_vals):
        ax.text(g + 0.18, v + 1.5, f"{v:.2f}%", ha="center", va="bottom",
                fontsize=15, fontweight="bold", color=RED)
    ax.set_xticks(groups)
    ax.set_xticklabels([f"A 组 · 仅清晰\n落差 {DROP_A:.1f} pp",
                        f"B 组 · 清晰+降质\n落差 {DROP_B:.1f} pp"],
                       fontsize=12.5, color=INK)
    for lab, col in zip(ax.get_xticklabels(), (RED, GREEN)):
        lab.set_color(col)
    ax.set_yticks([0, 20, 40, 60, 80, 100])
    ax.tick_params(axis="y", labelsize=12, colors=SUB)
    ax.set_ylim(0, 112)
    ax.set_xlim(-0.60, 1.60)
    ax.grid(axis="y", color="#EEF2EF", linewidth=1.0)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(EDGE)
    ax.legend(["清晰验证集", "480p 降质验证集"], loc="upper center", ncol=2,
              fontsize=12, frameon=False, bbox_to_anchor=(0.5, 1.13))

    # ---------------- 右：只改一件事 ----------------
    card(fig, 0.646, 0.200, 0.322, 0.665)
    fig.text(0.668, 0.822, "两组之间只改一件事", color=INK, fontsize=15,
             fontweight="bold", va="center")

    rows = [("相同", "网络结构", False),
            ("相同", "训练轮数与超参", False),
            ("不同", "训练数据 + 480p 降质", True)]
    y = 0.700
    for tag, text, changed in rows:
        color = RED if changed else GREEN
        face = RED_L if changed else GREEN_L
        fig.patches.append(FancyBboxPatch(
            (0.668, y - 0.020), 0.086, 0.058,
            boxstyle="round,pad=0,rounding_size=0.012",
            linewidth=1.2, edgecolor=color, facecolor=face,
            transform=fig.transFigure, zorder=4))
        fig.text(0.711, y + 0.009, tag, color=color, fontsize=11.5,
                 fontweight="bold", ha="center", va="center", zorder=5)
        fig.text(0.768, y + 0.009, text, color=INK if not changed else RED,
                 fontsize=13, va="center", zorder=5)
        y -= 0.098

    fig.text(0.668, 0.360, f"{GAIN:+.1f}", color=GREEN, fontsize=44,
             fontweight="bold", va="center")
    fig.text(0.812, 0.378, "个百分点", color=GREEN, fontsize=13, va="center")
    fig.text(0.668, 0.300, "降质集：70.43% → 98.63%", color=INK, fontsize=13,
             va="center")
    fig.text(0.668, 0.258, f"干净集只从 {A_CLEAN:.2f}% 动到 {B_CLEAN:.2f}%",
             color=SUB, fontsize=11.5, va="center")

    # ---------------- 底部结论 ----------------
    fig.patches.append(FancyBboxPatch(
        (0.032, 0.048), 0.936, 0.128,
        boxstyle="round,pad=0,rounding_size=0.012",
        linewidth=0, facecolor=GREEN_D,
        transform=fig.transFigure, zorder=2))
    fig.text(0.058, 0.112, "卡住精度的是输入画质，不是模型容量", color="white",
             fontsize=20, fontweight="bold", va="center", zorder=4)
    fig.text(0.966, 0.112, "模型体积不变 · 推理耗时不变", color="#B9DCC5",
             fontsize=12, ha="right", va="center", zorder=4)

    out = OUT / "AB降质对照报告图.png"
    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=200, facecolor=BG)
    print(f"已生成: {out}")
    print(f"  A 组 {A_CLEAN:.2f} / {A_DEG:.2f}（掉 {DROP_A:.2f}）")
    print(f"  B 组 {B_CLEAN:.2f} / {B_DEG:.2f}（掉 {DROP_B:.2f}）")
    print(f"  降质集提升 {GAIN:.2f} pp，验证集 {N_VAL} 张")


if __name__ == "__main__":
    main()
