# -*- coding: utf-8 -*-
"""生成「模型选型」报告图（16:9 · 200 DPI）

对应讲稿里的「模型选型」一页：为什么最终定 CNN，而不是 Transformer / GNN。

图里每个数字都有出处：
  参数量 5,492,967   → 本地 best.pt 逐层累加（5.49 M）
  20.96 MB           → best_float32.tflite / best.onnx 文件大小
  104 ms             → 真机 CPU 单帧推理日志（v3.13.2）
  99.90% / 100%      → runs/run_100-40-320/results.csv 第 100 轮 top-1 / top-5
  算力曲线            → 复杂度模型推算：卷积 ∝ 像素数，注意力 ∝ token 数平方；
                       320 输入按 16×16 切块 = 20×20 = 400 个 token

用法：python make_selection_figure.py
"""

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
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
GOLD_L = "#FDF6E3"
BLUE = "#3D7BD6"

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "SimSun"]
plt.rcParams["axes.unicode_minus"] = False

PARAMS = 5_492_967
SIZE_MB = 20.96
LAT_MS = 104
TOP1 = 99.90
TOP5 = 100.00

SIZES = [160, 224, 320, 448, 640]
CNN_REL = [(s / 320) ** 2 for s in SIZES]        # 卷积：算力随像素数线性
ATT_REL = [(s / 320) ** 4 for s in SIZES]        # 注意力：随 token 数平方
TOKENS = [(s // 16) ** 2 for s in SIZES]


def card(fig, x, y, w, h, edge=EDGE, face=BG, r=0.012, lw=1.0, z=1):
    fig.patches.append(FancyBboxPatch(
        (x, y), w, h, boxstyle=f"round,pad=0,rounding_size={r}",
        linewidth=lw, edgecolor=edge, facecolor=face,
        transform=fig.transFigure, zorder=z))


def badge(fig, x, y, num, color):
    fig.patches.append(Circle((x, y), 0.0135, transform=fig.transFigure,
                              facecolor=color, edgecolor="none", zorder=5))
    fig.text(x, y, num, color="white", fontsize=8, fontweight="bold",
             ha="center", va="center", zorder=6)


def chip(fig, x, y, text, color, face, w=0.052, h=0.030):
    fig.patches.append(FancyBboxPatch(
        (x, y), w, h, boxstyle="round,pad=0,rounding_size=0.006",
        linewidth=0.8, edgecolor=color, facecolor=face,
        transform=fig.transFigure, zorder=4))
    fig.text(x + w / 2, y + h / 2, text, color=color, fontsize=7.4,
             fontweight="bold", ha="center", va="center", zorder=5)


def main():
    fig = plt.figure(figsize=(12.8, 7.2), dpi=200, facecolor=BG)

    # ---------------- 页眉 ----------------
    fig.patches.append(Rectangle((0, 0.90), 1, 0.10, transform=fig.transFigure,
                                 facecolor=GREEN, edgecolor="none", zorder=2))
    fig.text(0.032, 0.958, "模型选型：为什么最终定 CNN", color="white",
             fontsize=21, fontweight="bold", va="center")
    fig.text(0.032, 0.915, "同样一道 39 类叶片分类题，三种架构逐条对着端侧约束筛",
             color="#DFF3E6", fontsize=9.5, va="center")
    fig.text(0.968, 0.955, "模型选型", color="white",
             fontsize=11, fontweight="bold", ha="right", va="center")

    # ---------------- 左：三选一对照 ----------------
    card(fig, 0.032, 0.200, 0.440, 0.680)
    badge(fig, 0.058, 0.842, "01", GRAY)
    fig.text(0.078, 0.842, "三种架构，同一道题", color=INK, fontsize=11.5,
             fontweight="bold", va="center")
    fig.text(0.052, 0.806, "320×320 输入 · 39 类 · 手机 CPU 离线跑", color=SUB,
             fontsize=8.2, va="center")

    rows = [
        ("Transformer", "全局自注意力", RED, RED_L, "不采用",
         ["320 输入按 16×16 切块 = 400 个 token，",
          "每层每头要做 16 万对相似度；分辨率翻倍，这块算力翻 16 倍，",
          "手机上 RAM 与延迟压力最直接。"]),
        ("GNN", "图关系建模", RED, RED_L, "不采用",
         ["要先构图：超像素或病斑区域当节点、邻接关系当边；",
          "叶片分类本身没有天然图结构，多一步预处理还会丢细节。",
          ""]),
        ("CNN", "局部卷积", GREEN, GREEN_L, "采用",
         ["局部边缘、纹理、色斑与卷积感受野天然对齐，权重共享；",
          "算力随像素数线性增长，320 输入下单帧可用。",
          ""]),
    ]
    y = 0.752
    for name, tag, color, face, verdict, lines in rows:
        fig.text(0.052, y, name, color=INK, fontsize=12, fontweight="bold", va="center")
        fig.text(0.052 + 0.012 * len(name) + 0.020, y, tag, color=color,
                 fontsize=8, va="center")
        chip(fig, 0.398, y - 0.015, verdict, color, face)
        yy = y - 0.036
        for ln in lines:
            if ln:
                fig.text(0.052, yy, ln, color=SUB, fontsize=8, va="center")
                yy -= 0.028
        if name == "CNN":
            fig.text(0.052, yy - 0.004,
                     f"{PARAMS / 1e6:.2f} M 参数 · {SIZE_MB:.2f} MB · {LAT_MS} ms 单帧",
                     color=GREEN_D, fontsize=8.2, fontweight="bold", va="center")
        y -= 0.170
        if name != "CNN":
            fig.add_artist(Line2D([0.048, 0.456], [y + 0.128, y + 0.128],
                                  color=EDGE, linewidth=0.8,
                                  transform=fig.transFigure, zorder=3))

    fig.text(0.052, 0.222,
             "筛选顺序：先看 320 输入下算不算得动，再看有没有天然结构可建图，最后才比精度。",
             color=INK, fontsize=8.4, va="center")

    # ---------------- 右上：算力曲线 ----------------
    card(fig, 0.492, 0.500, 0.476, 0.380)
    fig.text(0.512, 0.856, "输入放大时，两种架构的算力怎么涨", color=INK,
             fontsize=11.5, fontweight="bold", va="center")
    fig.text(0.512, 0.826, "以 320 输入为 1；横轴为模型输入边长", color=SUB,
             fontsize=8, va="center")

    ax = fig.add_axes([0.552, 0.560, 0.392, 0.240])
    ax.set_zorder(5)
    ax.patch.set_facecolor(BG)
    x = list(range(len(SIZES)))
    ax.plot(x, ATT_REL, marker="o", markersize=4.5, linewidth=2.0, color=RED,
            label="Transformer（注意力）", zorder=4)
    ax.plot(x, CNN_REL, marker="s", markersize=4.0, linewidth=2.0, color=GREEN,
            label="CNN（卷积）", zorder=4)
    ax.fill_between(x, CNN_REL, ATT_REL, color=RED, alpha=0.06, zorder=2)
    ax.set_xticks(x)
    ax.set_xticklabels([f"{s}" for s in SIZES], fontsize=7.5, color=SUB)
    ax.set_yticks([0, 4, 8, 12, 16])
    ax.tick_params(axis="y", labelsize=7.5, colors=SUB)
    ax.set_ylim(0, 17.5)
    ax.set_xlim(-0.25, 4.55)
    ax.grid(axis="y", color="#EEF2EF", linewidth=0.8)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(EDGE)
    ax.set_ylabel("相对算力", fontsize=7.5, color=SUB)
    ax.set_xlabel("输入边长（px）", fontsize=7.5, color=SUB)

    # 320 那条竖线：我们实际用的尺寸
    ax.axvline(2, color=GOLD, linestyle="--", linewidth=1.0, zorder=3)
    ax.text(2.08, 14.6, "我们用 320", color=GOLD, fontsize=7.6, fontweight="bold")
    ax.annotate(f"×{ATT_REL[-1]:.0f}", xy=(4.04, ATT_REL[-1]), color=RED,
                fontsize=8.5, fontweight="bold", va="center")
    ax.annotate(f"×{CNN_REL[-1]:.0f}", xy=(4.04, CNN_REL[-1]), color=GREEN,
                fontsize=8.5, fontweight="bold", va="center")
    ax.legend(loc="upper left", fontsize=7.2, frameon=False, handlelength=1.6)

    fig.text(0.512, 0.512,
             f"640 输入：注意力重 {ATT_REL[-1]:.0f} 倍，卷积只重 {CNN_REL[-1]:.0f} 倍",
             color=INK, fontsize=8.2, fontweight="bold", va="center")

    # ---------------- 右下：实测指标 ----------------
    card(fig, 0.492, 0.200, 0.476, 0.280)
    badge(fig, 0.518, 0.452, "02", GREEN)
    fig.text(0.538, 0.452, "选定之后，实测到什么程度", color=INK, fontsize=11.5,
             fontweight="bold", va="center")
    fig.text(0.512, 0.418, "同一个 best 模型，PC 端训练、端侧转换、真机跑通",
             color=SUB, fontsize=8, va="center")

    kpis = [
        (f"{PARAMS / 1e6:.2f} M", "参数总量", GREEN),
        (f"{SIZE_MB:.2f} MB", "float32 单模型", GREEN),
        (f"{LAT_MS} ms", "真机单帧推理", GOLD),
        (f"{TOP1:.2f}%", "验证集 top-1", BLUE),
    ]
    x0 = 0.512
    for i, (val, note, color) in enumerate(kpis):
        cx = x0 + i * 0.113
        fig.text(cx, 0.360, val, color=color, fontsize=14, fontweight="bold", va="center")
        fig.text(cx, 0.328, note, color=SUB, fontsize=7.4, va="center")
    fig.text(0.512, 0.288,
             f"top-5 命中 {TOP5:.0f}%；100 轮训练后准确率稳定，没有再靠调参硬堆。",
             color=SUB, fontsize=8, va="center")
    fig.text(0.512, 0.248,
             "模型体积就是装进 APK 的那一份，不是训练时的权重文件。",
             color=SUB, fontsize=8, va="center")

    # ---------------- 底部结论 ----------------
    fig.patches.append(FancyBboxPatch(
        (0.032, 0.045), 0.936, 0.130,
        boxstyle="round,pad=0,rounding_size=0.014",
        linewidth=0, facecolor=GREEN_D,
        transform=fig.transFigure, zorder=2))
    fig.text(0.056, 0.140, "结论：在 320 输入 + 手机 CPU 这道约束里，卷积更划算", color="white",
             fontsize=13, fontweight="bold", va="center", zorder=4)
    fig.text(0.056, 0.104, "注意力不是不能用，但要先有分辨率和算力的预算；"
                           "我们先把“能离线、能实时”落地，再谈更大的模型",
             color="#D8EEDF", fontsize=8.6, va="center", zorder=4)
    fig.text(0.952, 0.104, "曲线为复杂度模型推算，非实测", color="#B9DCC5",
             fontsize=7.6, ha="right", va="center", zorder=4)

    out = OUT / "模型选型报告图.png"
    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=200, facecolor=BG)
    print(f"已生成: {out}")
    print(f"  参数 {PARAMS} / {SIZE_MB} MB / {LAT_MS} ms / top-1 {TOP1}%")
    print(f"  640 输入相对算力：注意力 ×{ATT_REL[-1]:.1f}，卷积 ×{CNN_REL[-1]:.1f}")
    print(f"  320 输入 token 数：{TOKENS[2]}，注意力对数：{TOKENS[2] ** 2}")


if __name__ == "__main__":
    main()
