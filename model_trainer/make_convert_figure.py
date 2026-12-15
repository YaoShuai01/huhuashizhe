# -*- coding: utf-8 -*-
"""生成「模型转换」报告图（16:9 · 200 DPI）

一条链路 + 三个指标 + 一排后端，回答“转换有没有付出代价”：
  PyTorch 10.63 MB → ONNX 20.96 MB → TFLite fp32 20.96 MB → 真机 104 ms
  5/5 判定一致 · 2.9e-16 概率最大偏差 · 104 ms 单帧
  后端：GPU × · NNAPI × · XNNPACK × · CPU √

数字来源：
  runs/convert_exp/consistency_report.json（5 张图、三条链路）
  runs/run_100-40-320/weights/ 下各模型文件实际大小
  真机 CPU 单帧 104 ms（v3.13.2 实测日志，修复输入装箱前为 484 ms）

用法：python make_convert_figure.py
"""

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, Rectangle

BASE = Path(__file__).resolve().parent
OUT = BASE / "runs" / "convert_exp"

BG = "#FFFFFF"
INK = "#1F2A24"
SUB = "#5D6B62"
GREEN = "#2E9E5B"
GREEN_L = "#F1F9F4"
GREEN_D = "#1F7A45"
RED = "#D64545"
RED_L = "#FBECEC"
EDGE = "#DCE6DF"

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "SimSun"]
plt.rcParams["axes.unicode_minus"] = False

SIZES = [("PyTorch", "10.63 MB", "训练权重 · 半精度存储"), ("ONNX", "20.96 MB", "统一中间格式 · fp32"),
         ("TFLite", "20.96 MB", "端侧模型 · fp32"), ("真机 CPU", "104 ms", "一次推理")]
KPIS = [("5/5", "判定一致", GREEN_D), ("2.9e-16", "概率最大偏差", GREEN_D),
        ("4.6×", "比修复前快（484 ms）", GREEN_D)]
BACKENDS = [("GPU", "×", False), ("NNAPI", "×", False),
            ("XNNPACK", "×", False), ("CPU", "√", True)]


def main():
    fig = plt.figure(figsize=(12.8, 7.2), dpi=200, facecolor=BG)

    # ---------------- 标题 ----------------
    fig.text(0.045, 0.930, "一次转换，三处都没走样", color=INK, fontsize=28,
             fontweight="bold", va="center")
    fig.patches.append(Rectangle((0.045, 0.884), 0.085, 0.008,
                                 transform=fig.transFigure, facecolor=GREEN,
                                 edgecolor="none", zorder=3))

    # ---------------- 链路 ----------------
    w, h, y = 0.196, 0.190, 0.560
    xs = [0.042, 0.286, 0.530, 0.774]
    for i, (name, size, tag) in enumerate(SIZES):
        cx = xs[i]
        fill = GREEN_L if i < 3 else "#F4FBF6"
        edge = EDGE if i < 3 else GREEN
        fig.patches.append(Rectangle((cx, y), w, h, transform=fig.transFigure,
                                     facecolor=fill, edgecolor=edge,
                                     linewidth=1.6, zorder=2))
        fig.text(cx + 0.018, y + h - 0.038, name, color=INK, fontsize=17,
                 fontweight="bold", va="center", zorder=4)
        fig.text(cx + 0.018, y + 0.072, size, color=GREEN_D if i < 3 else GREEN_D,
                 fontsize=22, fontweight="bold", va="center", zorder=4)
        fig.text(cx + 0.018, y + 0.026, tag, color=SUB, fontsize=12.5,
                 va="center", zorder=4)
        if i:
            fig.patches.append(FancyArrowPatch(
                (cx - 0.040, y + h / 2), (cx - 0.004, y + h / 2),
                arrowstyle="-|>", mutation_scale=18, linewidth=2.4,
                color=GREEN, transform=fig.transFigure, zorder=3))

    # ---------------- 三个指标 ----------------
    for i, (big, label, tint) in enumerate(KPIS):
        cx = 0.042 + i * 0.316
        fig.patches.append(Rectangle((cx, 0.330), 0.296, 0.190,
                                     transform=fig.transFigure, facecolor=BG,
                                     edgecolor=EDGE, linewidth=1.4, zorder=2))
        fig.text(cx + 0.022, 0.452, big, color=tint, fontsize=30,
                 fontweight="bold", va="center", zorder=4)
        fig.text(cx + 0.022, 0.372, label, color=SUB, fontsize=13.5, va="center",
                 zorder=4)

    # ---------------- 后端 ----------------
    fig.text(0.042, 0.268, "加速后端", color=SUB, fontsize=13, va="center")
    for i, (name, mark, ok) in enumerate(BACKENDS):
        cx = 0.150 + i * 0.150
        fig.patches.append(Rectangle((cx, 0.225), 0.132, 0.086,
                                     transform=fig.transFigure,
                                     facecolor=GREEN if ok else RED_L,
                                     edgecolor=GREEN if ok else RED,
                                     linewidth=1.4, zorder=2))
        fig.text(cx + 0.066, 0.268,
                 name + " " + mark, color="white" if ok else RED,
                 fontsize=14, fontweight="bold", ha="center", va="center",
                 zorder=4)

    fig.text(0.760, 0.268, "三种加速都建不起来，回退 CPU", color=SUB, fontsize=12.5,
             va="center")

    # ---------------- 结论 ----------------
    fig.text(0.045, 0.120, "只付出内存，不付出精度", color=GREEN_D, fontsize=21,
             fontweight="bold", va="center")
    fig.text(0.045, 0.070, "fp16 版只有 10.50 MB，本机 CPU 卷积核拒载，所以选 fp32",
             color=SUB, fontsize=12.5, va="center")

    out = OUT / "模型转换报告图.png"
    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=200, facecolor=BG)
    print(f"已生成: {out}")


if __name__ == "__main__":
    main()
