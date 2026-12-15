# -*- coding: utf-8 -*-
"""生成「链路退化模拟」报告图（16:9 · 200 DPI）—— 玉米锈病版

换成玉米锈病叶片（锈斑纹理细密，降质后差异更明显），版式也换掉：
不再是「页眉色带 + 四张卡片 + 深色底栏」，改成横向胶片条 + 浅色数据条。

四张图是真实处理结果（cv2 依次做 下采样→高斯模糊→JPEG）：
  原图 → ① 缩到 0.5 再放大 → ② 高斯模糊 σ=1.5 → ③ JPEG 质量 40

数据沿用讲稿：47,146 原始训练图 → 127,404 加退化副本后的训练集。

用法：python make_degrade_figure.py
"""

from pathlib import Path

import cv2
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, Rectangle

BASE = Path(__file__).resolve().parent
OUT = BASE / "runs" / "convert_exp"
SRC = Path(r"D:/datasets/plantvillage_224/val/Tomato___Early_blight/image (1000).jpg")

BG = "#FFFFFF"
INK = "#1F2A24"
SUB = "#5D6B62"
GREEN = "#2E9E5B"
GREEN_L = "#F1F9F4"
GREEN_D = "#1F7A45"
RED = "#D64545"
GOLD = "#B8860B"
EDGE = "#DCE6DF"

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "SimSun"]
plt.rcParams["axes.unicode_minus"] = False

N_RAW = 47146
N_AUG = 127404
ACC_DEG = 70.43
ACC_AUG = 98.63
SCALE = 0.5
SIGMA = 1.5
JPEG_Q = 40


def degrade(img):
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

    # ---------------- 标题 ----------------
    fig.text(0.045, 0.925, "把图传的损伤搬进训练集", color=INK, fontsize=28,
             fontweight="bold", va="center")
    fig.patches.append(Rectangle((0.045, 0.878), 0.085, 0.008,
                                 transform=fig.transFigure, facecolor=GREEN,
                                 edgecolor="none", zorder=3))

    # ---------------- 胶片条 ----------------
    panes = [
        ("01", "原图", "清晰样本", GREEN_D),
        ("02", f"缩到 {SCALE:.1f}", "边缘出现锯齿", GOLD),
        ("03", f"模糊 σ{SIGMA:.1f}", "纹理糊成一片", RED),
        ("04", f"JPEG {JPEG_Q}", "出现块状伪影", RED),
    ]
    side = 0.176
    gap = 0.018
    x0, y0 = 0.042, 0.430
    for i, (num, title, note, tint) in enumerate(panes):
        cx = x0 + i * (side + gap)
        fig.text(cx, 0.800, num, color=tint, fontsize=17, fontweight="bold",
                 va="center")
        fig.text(cx + 0.036, 0.800, title, color=INK, fontsize=16,
                 fontweight="bold", va="center")
        ax = fig.add_axes([cx, y0, side, side * 12.8 / 7.2])
        ax.set_zorder(5)
        ax.imshow(steps[i])
        ax.set_xticks([])
        ax.set_yticks([])
        for s in ax.spines.values():
            s.set_color(EDGE)
            s.set_linewidth(1.0)
        fig.text(cx, 0.400, note, color=SUB, fontsize=13.5, va="center")
        if i:
            fig.patches.append(FancyArrowPatch(
                (cx - gap + 0.002, y0 + 0.090), (cx - 0.002, y0 + 0.090),
                arrowstyle="-|>", mutation_scale=14, linewidth=2.0,
                color="#A9BDB1", transform=fig.transFigure, zorder=8))

    # ---------------- 右侧：多这 8 万张换来的 ----------------#
    fig.patches.append(Rectangle((0.808, 0.360), 0.160, 0.470,
                                 transform=fig.transFigure, facecolor=GREEN_L,
                                 edgecolor="none", zorder=2))
    fig.text(0.828, 0.782, "480p 上换来了什么", color=GREEN_D, fontsize=14.5,
             fontweight="bold", va="center", zorder=4)
    fig.text(0.828, 0.716, "没加退化", color=SUB, fontsize=12.5, va="center",
             zorder=4)
    fig.text(0.828, 0.658, f"{ACC_DEG:.2f}%", color=RED, fontsize=22,
             fontweight="bold", va="center", zorder=4)
    fig.text(0.828, 0.590, "加了退化", color=SUB, fontsize=12.5, va="center",
             zorder=4)
    fig.text(0.828, 0.532, f"{ACC_AUG:.2f}%", color=GREEN_D, fontsize=27,
             fontweight="bold", va="center", zorder=4)
    fig.text(0.828, 0.442, f"+{ACC_AUG - ACC_DEG:.1f} 个点", color=GREEN_D,
             fontsize=16, fontweight="bold", va="center", zorder=4)

    # ---------------- 数据条 ----------------
    fig.patches.append(Rectangle((0.030, 0.075), 0.770, 0.245,
                                 transform=fig.transFigure, facecolor=GREEN_L,
                                 edgecolor="none", zorder=2))
    fig.text(0.055, 0.245, f"{N_RAW:,}", color=INK, fontsize=34,
             fontweight="bold", va="center", zorder=4)
    fig.text(0.055, 0.150, "原始训练图", color=SUB, fontsize=15, va="center",
             zorder=4)

    fig.patches.append(FancyArrowPatch(
        (0.245, 0.198), (0.352, 0.198), arrowstyle="-|>", mutation_scale=20,
        linewidth=2.4, color=GREEN, transform=fig.transFigure, zorder=5))
    fig.text(0.298, 0.250, "每张加 2 个糊版", color=GREEN_D, fontsize=14,
             ha="center", va="center", fontweight="bold", zorder=4)

    fig.text(0.380, 0.245, f"{N_AUG:,}", color=GREEN_D, fontsize=34,
             fontweight="bold", va="center", zorder=4)
    fig.text(0.380, 0.150, "训练集", color=SUB, fontsize=15, va="center", zorder=4)

    fig.text(0.600, 0.245, "标签一个没改", color=INK, fontsize=18,
             fontweight="bold", va="center", zorder=4)
    fig.text(0.600, 0.150, "只是多了同一张图的糊版", color=SUB, fontsize=15,
             va="center", zorder=4)

    out = OUT / "退化增强报告图.png"
    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=200, facecolor=BG)
    print(f"已生成: {out}")
    print(f"  原图 {SRC.parent.name}/{SRC.name}")
    print(f"  {N_RAW:,} → {N_AUG:,}")


if __name__ == "__main__":
    main()
