# -*- coding: utf-8 -*-
"""生成「模型训练 · 数据闭环」报告图（16:9 · 200 DPI）

四步闭环与右侧两张卡片全部按项目实际实现绘制：
  识别结果   lib/features/model_test/pages/model_test_page.dart
  低置信拦截 _captureThreshold = 0.5（低于阈值不入库）
  样本回流   D:/datasets/pv_480p（127,404 训练 / 8,300 验证 / 39 类）
  再训练     model_trainer/runs（13 轮产出权重）+ A/B 对照工具

用法：python make_loop_figure.py
"""

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, FancyArrowPatch, FancyBboxPatch, Rectangle

BASE = Path(__file__).resolve().parent
OUT = BASE / "runs" / "convert_exp"
ACC = BASE / "experiment_out" / "acc_data.json"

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
BLUE_L = "#ECF2FC"

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "SimSun"]
plt.rcParams["axes.unicode_minus"] = False


def card(fig, x, y, w, h, edge=EDGE, face=BG, r=0.012, lw=1.0, z=1):
    fig.patches.append(FancyBboxPatch(
        (x, y), w, h, boxstyle=f"round,pad=0,rounding_size={r}",
        linewidth=lw, edgecolor=edge, facecolor=face,
        transform=fig.transFigure, zorder=z))


def arrow(fig, p0, p1, color=SUB, lw=1.4, style="-|>", rad=0.0, z=6):
    fig.patches.append(FancyArrowPatch(
        p0, p1, arrowstyle=style, mutation_scale=12, linewidth=lw, color=color,
        connectionstyle=f"arc3,rad={rad}", transform=fig.transFigure,
        zorder=z, shrinkA=0, shrinkB=0))


def main():
    d = json.loads(ACC.read_text(encoding="utf-8"))["models"]
    a_deg, b_deg = d["A_clean"]["deg_acc"], d["B_mix"]["deg_acc"]

    fig = plt.figure(figsize=(12.8, 7.2), dpi=200, facecolor=BG)

    # ---------------- 页眉 ----------------
    fig.patches.append(Rectangle((0, 0.90), 1, 0.10, transform=fig.transFigure,
                                 facecolor=GREEN, edgecolor="none", zorder=2))
    fig.text(0.032, 0.960, "模型训练：从一次识别到下一版模型", color="white",
             fontsize=21, fontweight="bold", va="center")
    fig.text(0.032, 0.916, "田间画面持续回流 · 用真实分布校正训练分布",
             color="#DFF3E6", fontsize=9.5, va="center")
    fig.text(0.968, 0.955, "数据闭环", color="white",
             fontsize=11, fontweight="bold", ha="right", va="center")

    # ---------------- 四步闭环 ----------------
    steps = [
        ("识别结果", ["类别 · 置信度 · 耗时", "识别即入库，原图加密存 .ys"],
         GREEN, GREEN_L),
        ("低置信拦截", ["阈值 0.5", "低于阈值不入库，避免误判污染记录"],
         GOLD, GOLD_L),
        ("样本回流", ["127,404 训练 / 8,300 验证", "39 类，含 480p 降质增广"],
         BLUE, BLUE_L),
        ("再训练", ["13 轮次产出权重", "A/B 对照验证后再发版"],
         GREEN, GREEN_L),
    ]
    w, gap, y0, h = 0.222, 0.016, 0.590, 0.210
    for i, (title, lines, color, face) in enumerate(steps):
        x = 0.032 + i * (w + gap)
        card(fig, x, y0, w, h, edge=color, face=face, r=0.010, lw=1.1)
        fig.patches.append(Circle((x + 0.028, y0 + h - 0.032), 0.0145,
                                  transform=fig.transFigure, facecolor=color,
                                  edgecolor="none", zorder=4))
        fig.text(x + 0.028, y0 + h - 0.032, str(i + 1), color="white", fontsize=9,
                 fontweight="bold", ha="center", va="center", zorder=5)
        fig.text(x + 0.052, y0 + h - 0.032, title, color=INK, fontsize=11,
                 fontweight="bold", va="center", zorder=5)
        yy = y0 + h - 0.078
        for ln in lines:
            fig.text(x + 0.020, yy, ln, color=INK if ln is lines[0] else SUB,
                     fontsize=8, va="center", zorder=5)
            yy -= 0.034
        if i < 3:
            arrow(fig, (x + w + 0.002, y0 + h / 2), (x + w + gap - 0.002, y0 + h / 2),
                  color=color)

    # 回流箭头：第 4 步回到第 1 步
    fig.patches.append(Rectangle((0.938, 0.520), 0.0018, 0.070,
                                 transform=fig.transFigure, facecolor=GREEN_M,
                                 edgecolor="none", zorder=3))
    fig.patches.append(Rectangle((0.060, 0.520), 0.0018, 0.070,
                                 transform=fig.transFigure, facecolor=GREEN_M,
                                 edgecolor="none", zorder=3))
    arrow(fig, (0.938, 0.520), (0.060, 0.520), color=GREEN_M, lw=1.6)
    fig.text(0.500, 0.537, "错例与现场画面持续回流，下一轮训练直接使用",
             color=GREEN_D, fontsize=8.6, fontweight="bold", ha="center", va="center",
             bbox=dict(facecolor=BG, edgecolor="none", pad=2))

    # ---------------- 左下：数据闭环 ----------------
    card(fig, 0.032, 0.150, 0.462, 0.310)
    fig.text(0.050, 0.418, "数据闭环：用真实分布校正训练分布", color=INK,
             fontsize=12, fontweight="bold", va="center")
    fig.text(0.050, 0.386, "清晰训练集与图传后的分布不一致，靠降质增广补齐", color=SUB,
             fontsize=8.3, va="center")

    fig.text(0.050, 0.322, f"{a_deg:.2f}%", color=RED, fontsize=22,
             fontweight="bold", va="center")
    fig.text(0.048, 0.296, "仅清晰数据训练", color=SUB, fontsize=7.6, va="center")
    arrow(fig, (0.152, 0.322), (0.232, 0.322), color=SUB, lw=1.2)
    fig.text(0.252, 0.322, f"{b_deg:.2f}%", color=GREEN, fontsize=22,
             fontweight="bold", va="center")
    fig.text(0.250, 0.296, "降质混训后", color=SUB, fontsize=7.6, va="center")
    fig.text(0.352, 0.322, f"+{b_deg - a_deg:.2f} pp", color=GOLD, fontsize=13,
             fontweight="bold", va="center")
    fig.text(0.352, 0.298, "480p 降质验证集", color=SUB, fontsize=7.6, va="center")

    fig.text(0.050, 0.238, "增广手段：σ=1.5 高斯噪声 · JPEG q=40 · 0.5 倍下采样",
             color=INK, fontsize=8.2, va="center")
    fig.text(0.050, 0.206, "干净验证集两组几乎持平（99.66% / 99.48%），提升来自数据而非网络",
             color=SUB, fontsize=8.2, va="center")
    fig.text(0.050, 0.166, "数据源  experiment_out/acc_data.json · 8,300 张全量验证",
             color=SUB, fontsize=7, va="center")

    # ---------------- 右下：跨模块联动 ----------------
    card(fig, 0.506, 0.150, 0.462, 0.310)
    fig.text(0.524, 0.418, "跨模块联动：识别结果不止用于展示", color=INK,
             fontsize=12, fontweight="bold", va="center")
    fig.text(0.524, 0.386, "同一条记录驱动处方、喷洒与归档，形成可追溯的作业链",
             color=SUB, fontsize=8.3, va="center")

    mods = [("识别", "问题类别"), ("处方", "用药建议"), ("喷洒", "变量作业"), ("归档", "工单记录")]
    bw, bgap = 0.098, 0.022
    for i, (name, note) in enumerate(mods):
        x = 0.524 + i * (bw + bgap)
        card(fig, x, 0.248, bw, 0.094, edge=GREEN, face=GREEN_L, r=0.008, lw=1.0, z=3)
        fig.text(x + bw / 2, 0.316, name, color=INK, fontsize=9.5, fontweight="bold",
                 ha="center", va="center", zorder=6)
        fig.text(x + bw / 2, 0.280, note, color=SUB, fontsize=7, ha="center",
                 va="center", zorder=6)
        if i < 3:
            arrow(fig, (x + bw + 0.002, 0.295), (x + bw + bgap - 0.002, 0.295),
                  color=GREEN, lw=1.2)

    fig.text(0.524, 0.216, "识别记录同时写入数据管理，可按地块、时间回溯，作为复核与再训练依据",
             color=SUB, fontsize=8.2, va="center")
    fig.text(0.524, 0.192, "低置信样本默认拦在入库之外，需要留存时把阈值调低即可",
             color=SUB, fontsize=8.2, va="center")
    fig.text(0.524, 0.170, "实现位置", color=SUB, fontsize=7, va="center")
    fig.text(0.582, 0.170, "model_test_page.dart  _captureThreshold = 0.5",
             color=SUB, fontsize=7, va="center", family="Consolas")

    # ---------------- 底部横幅 ----------------
    fig.patches.append(FancyBboxPatch(
        (0.032, 0.045), 0.936, 0.072,
        boxstyle="round,pad=0,rounding_size=0.010",
        linewidth=0, facecolor=GREEN_D,
        transform=fig.transFigure, zorder=2))
    fig.text(0.500, 0.081, "识别即入库，入库即可回流 —— 每一次现场识别都在为下一版模型积累样本",
             color="white", fontsize=14.5, fontweight="bold", ha="center", va="center")

    out = OUT / "数据闭环报告图.png"
    fig.savefig(out, dpi=200, facecolor=BG)
    print(f"已生成: {out}")
    print(f"  闭环 4 步 | 降质 {a_deg:.2f}% → {b_deg:.2f}% | 训练 127404 / 验证 8300")


if __name__ == "__main__":
    main()
