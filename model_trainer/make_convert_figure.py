# -*- coding: utf-8 -*-
"""生成「模型转换」报告图（16:9 · 200 DPI）—— 精修版

三段式：体积条链路 → 深绿指标带 → 后端降级阶梯，底部胶囊收结论。

数字来源：
  runs/convert_exp/consistency_report.json（5 张图、三条链路）
  runs/run_100-40-320/weights/ 下各模型文件实际大小（MB）
  真机 CPU 单帧 104 ms（v3.13.2 实测日志，修复输入装箱前为 484 ms）

用法：python make_convert_figure.py
"""

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

BASE = Path(__file__).resolve().parent
OUT = BASE / "runs" / "convert_exp"

BG = "#F8FCFA"
INK = "#15301F"
SUB = "#5D6B62"
GREEN = "#2E9E5B"
GREEN_D = "#1B6B3D"
GREEN_L = "#E6F4EB"
RED = "#D64545"
RED_L = "#FBECEC"
WHITE = "#FFFFFF"

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "SimSun"]
plt.rcParams["axes.unicode_minus"] = False

CHAIN = [("PyTorch", 10.63, "训练权重 · fp16 存储"),
         ("ONNX", 20.96, "统一中间格式 · fp32"),
         ("TFLite", 20.96, "端侧模型 · fp32")]
BAR_MAX_W = 0.200
BAR_FULL_MB = 21.0
KPIS = [("5/5", "判定一致"), ("2.9e-16", "概率最大偏差"), ("104 ms", "真机单帧")]
BACKENDS = [("GPU", "×", False), ("NNAPI", "×", False),
            ("XNNPACK", "×", False), ("CPU", "√", True)]


def rrect(fig, x, y, w, h, r=0.010, face=WHITE, edge="none", lw=0,
          z=2, alpha=1.0):
    fig.patches.append(FancyBboxPatch(
        (x, y), w, h, boxstyle=f"round,pad=0,rounding_size={r}",
        linewidth=lw, edgecolor=edge, facecolor=face, alpha=alpha,
        transform=fig.transFigure, zorder=z))


def main():
    fig = plt.figure(figsize=(12.8, 7.2), dpi=200, facecolor=BG)

    # ---------------- 标题 ----------------
    fig.text(0.048, 0.938, "一次转换，三处都没走样", color=INK, fontsize=27,
             fontweight="bold", va="center")
    fig.text(0.952, 0.934, "5 张验证图 · 三条链路", color=SUB, fontsize=12,
             ha="right", va="center")
    rrect(fig, 0.048, 0.888, 0.070, 0.008, r=0.004, face=GREEN, z=3)

    # ---------------- 体积条链路 ----------------
    xs = [0.055, 0.365, 0.675]
    for i, (name, mb, tag) in enumerate(CHAIN):
        x = xs[i]
        fig.text(x, 0.820, name, color=INK, fontsize=16, fontweight="bold",
                 va="center")
        fig.text(x, 0.756, f"{mb:.2f} MB", color=GREEN_D, fontsize=23,
                 fontweight="bold", va="center")
        # 轨道 + 填充
        rrect(fig, x, 0.690, BAR_MAX_W, 0.020, r=0.010, face=GREEN_L, z=2)
        w = BAR_MAX_W * mb / BAR_FULL_MB
        rrect(fig, x, 0.690, w, 0.020, r=0.010, face=GREEN, z=3)
        fig.text(x + 0.006, 0.646, tag, color=SUB, fontsize=12, va="center")
        if i:
            fig.patches.append(FancyArrowPatch(
                (x - 0.036, 0.786), (x - 0.006, 0.786), arrowstyle="-|>",
                mutation_scale=16, linewidth=2.0, color=GREEN,
                transform=fig.transFigure, zorder=4))

    fig.text(0.055, 0.596, "体积翻倍不是模型变大，是权重从 fp16 换成 fp32，参数量没动",
             color=SUB, fontsize=12, va="center")

    # ---------------- 指标带 ----------------
    rrect(fig, 0.048, 0.408, 0.904, 0.150, r=0.016, face=GREEN_D, z=2)
    for i, (big, label) in enumerate(KPIS):
        cx = 0.200 + i * 0.300
        fig.text(cx, 0.505, big, color=WHITE, fontsize=30, fontweight="bold",
                 ha="center", va="center", zorder=4)
        fig.text(cx, 0.445, label, color="#CFE9DA", fontsize=13, ha="center",
                 va="center", zorder=4)
        if i:
            fig.patches.append(FancyBboxPatch(
                (cx - 0.150, 0.428), 0.0016, 0.110,
                boxstyle="round,pad=0,rounding_size=0.0008", linewidth=0,
                facecolor="#5FA57F", alpha=0.6, transform=fig.transFigure,
                zorder=4))

    # ---------------- 后端阶梯 ----------------
    fig.text(0.055, 0.352, "加速后端：四种挨个试", color=SUB, fontsize=12.5,
             va="center")

    chip_w, chip_h, y = 0.170, 0.086, 0.222
    for i, (name, mark, ok) in enumerate(BACKENDS):
        cx = 0.055 + i * 0.200
        if ok:
            rrect(fig, cx, y, chip_w, chip_h, r=0.012, face=GREEN, z=3)
            fig.text(cx + chip_w / 2, y + chip_h / 2, f"{name} √ 104 ms",
                     color=WHITE, fontsize=14, fontweight="bold", ha="center",
                     va="center", zorder=4)
        else:
            rrect(fig, cx, y, chip_w, chip_h, r=0.012, face=RED_L, edge=RED,
                  lw=1.3, z=3)
            fig.text(cx + chip_w / 2, y + chip_h / 2, f"{name} {mark}",
                     color=RED, fontsize=14, fontweight="bold", ha="center",
                     va="center", zorder=4)
        if i:
            fig.patches.append(FancyArrowPatch(
                (cx - 0.026, y + chip_h / 2), (cx - 0.004, y + chip_h / 2),
                arrowstyle="-|>", mutation_scale=13, linewidth=1.8,
                color="#9BB3A6", transform=fig.transFigure, zorder=4))

    # ---------------- 底部胶囊 ----------------
    rrect(fig, 0.048, 0.078, 0.904, 0.082, r=0.041, face=GREEN_D, z=3)
    fig.text(0.078, 0.119, "只付出内存，不付出精度", color=WHITE, fontsize=19,
             fontweight="bold", va="center", zorder=4)
    fig.text(0.930, 0.119, "fp16 版只有 10.50 MB，本机 CPU 卷积核拒载", color="#BFE3CC",
             fontsize=12, ha="right", va="center", zorder=4)

    out = OUT / "模型转换报告图.png"
    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=200, facecolor=BG)
    print(f"已生成: {out}")


if __name__ == "__main__":
    main()
