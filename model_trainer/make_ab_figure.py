# -*- coding: utf-8 -*-
"""生成「A/B 降质对照」报告图（16:9 · 200 DPI）—— 讲故事版

评委看不懂“70.43% vs 98.63%”是什么意思，所以这版先给证据、再给结论：
  第一行：同一张叶子，清晰原图 → 480p 图传画面，右边直接写出两组模型各自的判定
  第二行：全量验证集 8300 张上的整体结果（柱状）
  底部：一句话结论

数字与样例全部来自真实运行 experiment_out/acc_data.json：
  A 组（仅清晰训练） 清晰 99.66% / 480p 72.90%
  B 组（混入 480p）  清晰 99.48% / 480p 99.08%
  样例：Apple___Black_rot 的 image (124).jpg，A 组认成苹果锈病（0.986），B 组认对

用法：python make_ab_figure.py
"""

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.image as mpimg
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Rectangle

BASE = Path(__file__).resolve().parent
OUT = BASE / "runs" / "convert_exp"
ACC = BASE / "experiment_out" / "acc_data.json"

BG = "#FFFFFF"
INK = "#1F2A24"
SUB = "#5D6B62"
GREEN = "#2E9E5B"
GREEN_L = "#EAF6EF"
GREEN_D = "#1F7A45"
RED = "#D64545"
RED_L = "#FBECEC"
BLUE = "#3D7BD6"
EDGE = "#DCE6DF"

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "SimSun"]
plt.rcParams["axes.unicode_minus"] = False

CN = {
    "Apple___Black_rot": "苹果黑腐病",
    "Apple___Cedar_apple_rust": "苹果锈病",
    "Apple___Apple_scab": "苹果黑星病",
}

SAMPLE = "image (124).jpg"
SAMPLE_CLASS = "Apple___Black_rot"
CLEAR_IMG = Path(r"D:/datasets/plantvillage_224/val") / SAMPLE_CLASS / SAMPLE
DEG_IMG = Path(r"D:/datasets/pv_480p/val_480p") / SAMPLE_CLASS / SAMPLE


def card(fig, x, y, w, h, edge=EDGE, face=BG, r=0.014, lw=1.2, z=1):
    fig.patches.append(FancyBboxPatch(
        (x, y), w, h, boxstyle=f"round,pad=0,rounding_size={r}",
        linewidth=lw, edgecolor=edge, facecolor=face,
        transform=fig.transFigure, zorder=z))


def arrow(fig, x1, x2, y):
    fig.patches.append(FancyArrowPatch(
        (x1, y), (x2, y), arrowstyle="-|>", mutation_scale=18,
        linewidth=2.0, color="#9BB3A6", transform=fig.transFigure, zorder=6))


def square(path, frac=0.62):
    """取中心一块并放大，让“糊”看得出来。"""
    im = mpimg.imread(str(path))
    h, w = im.shape[:2]
    s = int(min(h, w) * frac)
    cy, cx = h // 2, w // 2
    return im[cy - s // 2:cy + s // 2, cx - s // 2:cx + s // 2]


def main():
    d = json.loads(ACC.read_text(encoding="utf-8"))["models"]
    a, b = d["A_clean"], d["B_mix"]
    drop_a = a["clean_acc"] - a["deg_acc"]
    drop_b = b["clean_acc"] - b["deg_acc"]
    gain = b["deg_acc"] - a["deg_acc"]

    # 样例证据：A 组在降质图上认错，B 组认对
    err = next(e for e in a["deg_errors"]
               if Path(e["path"]).name == SAMPLE and e["cls"] == SAMPLE_CLASS)

    fig = plt.figure(figsize=(12.8, 7.2), dpi=200, facecolor=BG)

    # ---------------- 页眉 ----------------
    fig.patches.append(Rectangle((0, 0.890), 1, 0.110, transform=fig.transFigure,
                                 facecolor=GREEN, edgecolor="none", zorder=2))
    fig.text(0.030, 0.958, "同一片叶子，图传之后就认错了", color="white",
             fontsize=26, fontweight="bold", va="center")
    fig.text(0.970, 0.950, "A/B 对照 · 8300 张验证图", color="#DFF3E6",
             fontsize=12, ha="right", va="center")

    # ---------------- 第一行：证据 ----------------
    php = 0.330
    for i, (img, title, tint) in enumerate((
            (CLEAR_IMG, "清晰原图", GREEN),
            (DEG_IMG, "480p 图传画面（同一张）", RED))):
        cx = 0.032 + i * 0.200
        card(fig, cx, 0.535, 0.186, php, edge=tint, lw=1.6)
        ax = fig.add_axes([cx + 0.018, 0.585, 0.150, 0.240])
        ax.set_zorder(5)
        ax.imshow(square(img))
        ax.set_xticks([])
        ax.set_yticks([])
        for s in ax.spines.values():
            s.set_color(EDGE)
        fig.text(cx + 0.093, 0.553, title, color=tint, fontsize=11.5,
                 fontweight="bold", ha="center", va="center")

    arrow(fig, 0.222, 0.246, 0.700)

    # 右侧判定
    card(fig, 0.452, 0.535, 0.516, php)
    fig.text(0.474, 0.818, "同一个模型、同一张图，两组的答案", color=INK,
             fontsize=14, fontweight="bold", va="center")

    fig.text(0.474, 0.772, "A 组（只学过清晰图）", color=SUB, fontsize=12.5,
             va="center")
    fig.text(0.474, 0.716, f"认成 {CN['Apple___Cedar_apple_rust']}", color=RED,
             fontsize=19, fontweight="bold", va="center")
    fig.text(0.940, 0.722, f"{err['conf'] * 100:.1f}%", color=RED, fontsize=19,
             fontweight="bold", ha="right", va="center")
    fig.text(0.474, 0.664, "答案错了，而且很自信", color=RED, fontsize=11.5,
             va="center")

    fig.text(0.474, 0.610, "B 组（混过 480p 画面）", color=SUB, fontsize=12.5,
             va="center")
    fig.text(0.474, 0.556, f"认对 {CN[SAMPLE_CLASS]}", color=GREEN,
             fontsize=19, fontweight="bold", va="center")

    # ---------------- 第二行：整体结果 ----------------
    card(fig, 0.032, 0.205, 0.936, 0.300)
    fig.text(0.054, 0.462, "放回 8300 张验证图上看整体", color=INK, fontsize=14,
             fontweight="bold", va="center")

    ax = fig.add_axes([0.080, 0.264, 0.500, 0.168])
    ax.set_zorder(5)
    ax.patch.set_facecolor(BG)
    groups = [0, 1]
    bw = 0.30
    a_vals = [a["clean_acc"], a["deg_acc"]]
    b_vals = [b["clean_acc"], b["deg_acc"]]
    ax.bar([g - 0.18 for g in groups], a_vals, width=bw, color=BLUE, zorder=3)
    ax.bar([g + 0.18 for g in groups], b_vals, width=bw, color=RED, zorder=3)
    for g, v in zip(groups, a_vals):
        ax.text(g - 0.18, v + 2, f"{v:.1f}%", ha="center", va="bottom",
                fontsize=13, fontweight="bold", color=BLUE)
    for g, v in zip(groups, b_vals):
        ax.text(g + 0.18, v + 2, f"{v:.1f}%", ha="center", va="bottom",
                fontsize=13, fontweight="bold", color=RED)
    ax.set_xticks(groups)
    ax.set_xticklabels(["A 组\n只学清晰图", "B 组\n混过 480p"], fontsize=11,
                       color=INK, linespacing=1.5)
    ax.set_yticks([0, 50, 100])
    ax.tick_params(axis="y", labelsize=11, colors=SUB)
    ax.set_ylim(0, 118)
    ax.set_xlim(-0.65, 1.65)
    ax.grid(axis="y", color="#EEF2EF", linewidth=1.0)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(EDGE)
    # 图例放在卡片标题右边，避免压住柱顶数值
    for i, (label, color) in enumerate((("清晰图", BLUE), ("480p 图传画面", RED))):
        bx = 0.352 + i * 0.148
        fig.patches.append(Rectangle((bx, 0.4555), 0.013, 0.013,
                                     transform=fig.transFigure, facecolor=color,
                                     edgecolor="none", zorder=4))
        fig.text(bx + 0.019, 0.462, label, color=SUB, fontsize=11, va="center")

    fig.text(0.610, 0.400, f"{a['deg_acc']:.1f}%", color=RED, fontsize=26,
             fontweight="bold", va="center")
    fig.text(0.610, 0.352, "A 组在 480p 上只剩这些", color=SUB, fontsize=11.5,
             va="center")
    fig.text(0.610, 0.294, f"{b['deg_acc']:.1f}%", color=GREEN, fontsize=26,
             fontweight="bold", va="center")
    fig.text(0.610, 0.246, "混训后的 B 组回到这个水平", color=SUB, fontsize=11.5,
             va="center")

    fig.text(0.812, 0.372, f"+{gain:.1f}", color=GREEN, fontsize=40,
             fontweight="bold", va="center")
    fig.text(0.812, 0.312, "个百分点", color=GREEN, fontsize=12.5, va="center")

    # ---------------- 底部结论 ----------------
    fig.patches.append(FancyBboxPatch(
        (0.032, 0.048), 0.936, 0.122,
        boxstyle="round,pad=0,rounding_size=0.012",
        linewidth=0, facecolor=GREEN_D,
        transform=fig.transFigure, zorder=2))
    fig.text(0.058, 0.109, "卡住精度的是输入画质，不是模型容量", color="white",
             fontsize=20, fontweight="bold", va="center", zorder=4)
    fig.text(0.966, 0.109, "结构、体积、推理耗时都没变", color="#B9DCC5",
             fontsize=12, ha="right", va="center", zorder=4)

    out = OUT / "AB降质对照报告图.png"
    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=200, facecolor=BG)
    print(f"已生成: {out}")
    print(f"  A {a['clean_acc']:.2f}/{a['deg_acc']:.2f}  B {b['clean_acc']:.2f}/{b['deg_acc']:.2f}")
    print(f"  样例 {SAMPLE_CLASS} A→{err['pred']} conf={err['conf']:.3f}")
    print(f"  降质集提升 {gain:.2f} pp（A 落差 {drop_a:.2f}，B 落差 {drop_b:.2f}）")


if __name__ == "__main__":
    main()
