# -*- coding: utf-8 -*-
"""生成「模型转换」报告图（16:9 · 200 DPI）—— 沿用 PPT 版式

和整套片子一个语言：白底 + 顶部绿色渐变标题条 + 浅底圆角卡片 + 绿色胶囊结论。
信息分三层：三个指标 → 体积链路 → 后端回退。

数字来源：
  runs/convert_exp/consistency_report.json（5 张图、三条链路，5/5 一致，最大偏差 2.9e-16）
  runs/run_100-40-320/weights/ 下模型文件实际大小（20.96 MB）
  真机 CPU 单帧 104 ms（v3.13.2，修复输入装箱前 484 ms）

用法：python make_convert_figure.py
"""

from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.patches import FancyBboxPatch, Rectangle

BASE = Path(__file__).resolve().parent
OUT = BASE / "runs" / "convert_exp"

BG = "#FFFFFF"
INK = "#1B3227"
SUB = "#5F7268"
GREEN = "#2E9E5B"
GREEN_D = "#1F7A45"
GREEN_L = "#F2FAF5"
GREEN_M = "#CFE6D8"
RED = "#D64545"
RED_L = "#FBECEC"
WHITE = "#FFFFFF"

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "SimSun"]
plt.rcParams["axes.unicode_minus"] = False


def rrect(fig, x, y, w, h, r=0.014, face=WHITE, edge="none", lw=0, z=2):
    fig.patches.append(FancyBboxPatch(
        (x, y), w, h, boxstyle=f"round,pad=0,rounding_size={r}",
        linewidth=lw, edgecolor=edge, facecolor=face,
        transform=fig.transFigure, zorder=z))


def header(fig, title, note):
    ax = fig.add_axes([0, 0.865, 1, 0.135])
    ax.set_zorder(1)
    ax.axis("off")
    grad = np.linspace(0, 1, 256).reshape(1, -1)
    cmap = LinearSegmentedColormap.from_list("h", ["#17603A", "#3AA86A"])
    ax.imshow(grad, cmap=cmap, aspect="auto", extent=[0, 1, 0, 1])
    fig.text(0.048, 0.945, title, color=WHITE, fontsize=26, fontweight="bold",
             va="center", zorder=3)
    fig.text(0.952, 0.938, note, color="#D6F0DF", fontsize=12.5, ha="right",
             va="center", zorder=3)


def main():
    fig = plt.figure(figsize=(12.8, 7.2), dpi=200, facecolor=BG)
    header(fig, "模型转换：三条链路，一张不差", "5 张验证图 · 200 DPI 出图")

    # ---------------- 三个指标 ----------------
    kpis = [("5/5", "判定一致", GREEN_D, 0.048),
            ("2.9e-16", "概率最大偏差", GREEN_D, 0.360),
            ("104 ms", "真机单帧 · 原 484 ms", INK, 0.672)]
    for big, label, tint, x in kpis:
        rrect(fig, x, 0.640, 0.280, 0.180, r=0.016, face=GREEN_L,
              edge=GREEN_M, lw=1.4)
        fig.text(x + 0.026, 0.756, big, color=tint, fontsize=40,
                 fontweight="bold", va="center", zorder=4)
        fig.text(x + 0.026, 0.678, label, color=SUB, fontsize=13, va="center",
                 zorder=4)

    # ---------------- 体积链路 ----------------
    rrect(fig, 0.048, 0.395, 0.904, 0.190, r=0.016, face=WHITE, edge=GREEN_M,
          lw=1.4)
    fig.text(0.070, 0.552, "体积链路", color=SUB, fontsize=12.5, va="center",
             zorder=4)

    chain = [("PyTorch", 10.63, "fp16 权重", 0.090),
             ("ONNX", 20.96, "fp32 中间格式", 0.395),
             ("TFLite", 20.96, "fp32 端侧模型", 0.700)]
    for name, mb, tag, x in chain:
        fig.text(x, 0.500, name, color=INK, fontsize=15, fontweight="bold",
                 va="center", zorder=4)
        fig.text(x + 0.100, 0.500, f"{mb:.2f} MB", color=GREEN_D, fontsize=21,
                 fontweight="bold", va="center", zorder=4)
        rrect(fig, x, 0.452, 0.200, 0.018, r=0.009, face="#E4F2E9", z=4)
        rrect(fig, x, 0.452, 0.200 * mb / 21.0, 0.018, r=0.009, face=GREEN, z=5)
        fig.text(x, 0.418, tag, color=SUB, fontsize=11.5, va="center", zorder=4)

    fig.text(0.310, 0.500, "→", color=GREEN, fontsize=20, va="center", zorder=4)
    fig.text(0.615, 0.500, "→", color=GREEN, fontsize=20, va="center", zorder=4)

    # ---------------- 后端回退 ----------------
    fig.text(0.048, 0.366, "加速后端", color=INK, fontsize=14,
             fontweight="bold", va="center")
    fig.text(0.952, 0.366, "本机无 GPU，三个加速器都不可用", color=SUB,
             fontsize=12.5, ha="right", va="center")
    backends = [("GPU", False, 0.048, 0.155), ("NNAPI", False, 0.225, 0.155),
                ("XNNPACK", False, 0.402, 0.155), ("CPU · 104 ms", True, 0.652, 0.300)]
    for name, ok, x, w in backends:
        if ok:
            rrect(fig, x, 0.250, w, 0.076, r=0.038, face=GREEN, z=3)
            fig.text(x + w / 2, 0.288, name, color=WHITE, fontsize=15,
                     fontweight="bold", ha="center", va="center", zorder=4)
        else:
            rrect(fig, x, 0.250, w, 0.076, r=0.038, face=RED_L, edge=RED,
                  lw=1.4, z=3)
            fig.text(x + w / 2, 0.288, name + " ×", color=RED, fontsize=15,
                     fontweight="bold", ha="center", va="center", zorder=4)

    # ---------------- 结论 ----------------
    rrect(fig, 0.048, 0.105, 0.600, 0.090, r=0.045, face=GREEN_D, z=3)
    fig.text(0.078, 0.150, "只付出内存，不付出精度", color=WHITE, fontsize=19,
             fontweight="bold", va="center", zorder=4)
    fig.text(0.952, 0.150, "fp16 版 10.50 MB 更小，本机 CPU 拒载", color=SUB,
             fontsize=12, ha="right", va="center")

    out = OUT / "模型转换报告图.png"
    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=200, facecolor=BG)
    print(f"已生成: {out}")


if __name__ == "__main__":
    main()
