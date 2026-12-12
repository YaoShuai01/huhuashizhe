# -*- coding: utf-8 -*-
"""生成「识别链路的三大约束」报告图（16:9 · 200 DPI）

三块内容均有可核算依据：
  ① 图传约束   小孔成像：2·h·tan(30°) / 640 = 1.80 mm/px → 3 mm 病斑 1.66 px
  ② 分布错位   A/B 实验：清晰 99.66% / 图传 72.90% / 混训后 99.08%
  ③ 端侧约束   模型 20.96 MB、单帧 104 ms、零网络依赖；fp16 输入 CPU 内核拒载

用法：python make_constraint_figure.py
"""

import json
import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Circle, Polygon, Rectangle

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

H = 1.0          # 航高 m
FOV = 60.0       # 水平视场角
W_PX = 640       # 图传宽度像素
SPOT_MM = 3.0    # 病斑直径

ground_w = 2 * H * math.tan(math.radians(FOV / 2))
mm_per_px = ground_w * 1000 / W_PX
spot_px = SPOT_MM / mm_per_px
spot_px_320 = spot_px * 320 / W_PX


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


def main():
    d = json.loads(ACC.read_text(encoding="utf-8"))["models"]
    a_clean = d["A_clean"]["clean_acc"]
    a_deg = d["A_clean"]["deg_acc"]
    b_deg = d["B_mix"]["deg_acc"]

    fig = plt.figure(figsize=(12.8, 7.2), dpi=200, facecolor=BG)

    # ---------------- 页眉 ----------------
    fig.patches.append(Rectangle((0, 0.90), 1, 0.10, transform=fig.transFigure,
                                 facecolor=GREEN, edgecolor="none", zorder=2))
    fig.text(0.032, 0.958, "识别链路要同时解决三件事", color="white",
             fontsize=21, fontweight="bold", va="center")
    fig.text(0.032, 0.915, "从“看得清”到“跑得动、离线可用”：图传分辨率、数据分布、端侧算力",
             color="#DFF3E6", fontsize=9.5, va="center")
    fig.text(0.968, 0.955, "任务分析", color="white",
             fontsize=11, fontweight="bold", ha="right", va="center")

    # ---------------- ① 图传约束 ----------------
    card(fig, 0.032, 0.300, 0.300, 0.560)
    badge(fig, 0.058, 0.826, "01", GREEN)
    fig.text(0.078, 0.826, "无人机图传约束", color=INK, fontsize=11.5,
             fontweight="bold", va="center")
    fig.text(0.052, 0.792, "640×480 · 航高 1 m · 水平视场 60°", color=SUB,
             fontsize=8.2, va="center")

    # 小孔成像示意
    ax = fig.add_axes([0.050, 0.585, 0.264, 0.185])
    ax.set_zorder(5)
    ax.patch.set_visible(False)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    apex = (0.5, 0.90)
    half_w = 0.42
    ax.add_patch(Polygon([apex, (0.5 - half_w, 0.16), (0.5 + half_w, 0.16)],
                         closed=True, facecolor=GREEN_L, edgecolor=GREEN,
                         linewidth=0.9, alpha=0.9, zorder=2))
    ax.plot([0.02, 0.98], [0.16, 0.16], color=INK, linewidth=1.2, zorder=3)
    ax.annotate("", xy=(0.5, 0.16), xytext=(0.5, 0.90),
                arrowprops=dict(arrowstyle="<->", color=SUB, lw=0.9))
    ax.text(0.515, 0.53, "1.0 m", fontsize=7.2, color=SUB, va="center")
    ax.annotate("", xy=(0.5 - half_w, 0.08), xytext=(0.5 + half_w, 0.08),
                arrowprops=dict(arrowstyle="<->", color=GREEN, lw=0.9))
    ax.text(0.5, 0.025, f"{ground_w:.2f} m", fontsize=7.2, color=GREEN,
            ha="center", va="center")
    ax.text(0.5, 0.80, "60°", fontsize=7.4, color=GREEN, ha="center", va="center")
    ax.text(0.5, 0.965, "640 px", fontsize=7, color=SUB, ha="center", va="center")

    fig.text(0.052, 0.548, f"2 × 1.0 × tan30° ÷ 640 = {mm_per_px:.2f} mm / px", color=INK,
             fontsize=8.6, va="center")
    fig.text(0.052, 0.500, f"{SPOT_MM:.0f} mm", color=SUB, fontsize=11, va="center")
    fig.text(0.086, 0.500, "÷", color=SUB, fontsize=11, va="center")
    fig.text(0.104, 0.500, f"{mm_per_px:.2f}", color=SUB, fontsize=11, va="center")
    fig.text(0.140, 0.500, "=", color=SUB, fontsize=11, va="center")
    fig.text(0.156, 0.500, f"{spot_px:.2f} px", color=RED, fontsize=17,
             fontweight="bold", va="center")

    fig.text(0.052, 0.442, f"3 mm 病斑在图传里只有 {spot_px:.1f} 个像素", color=INK,
             fontsize=9.2, fontweight="bold", va="center")
    fig.text(0.052, 0.404, f"再缩到模型输入 320 侧，只剩 {spot_px_320:.2f} px", color=RED,
             fontsize=9.2, fontweight="bold", va="center")
    fig.text(0.052, 0.360, "结论：小目标在输入端就已接近不可分，", color=SUB,
             fontsize=8, va="center")
    fig.text(0.052, 0.334, "靠放大输入尺寸换分辨率，代价是算力与延迟。", color=SUB,
             fontsize=8, va="center")
    fig.text(0.052, 0.312, "按小孔成像推算，非估算值", color=SUB, fontsize=7, va="center")

    # ---------------- ② 分布错位 ----------------
    card(fig, 0.350, 0.300, 0.300, 0.560)
    badge(fig, 0.376, 0.826, "02", GOLD)
    fig.text(0.396, 0.826, "分布错位", color=INK, fontsize=11.5,
             fontweight="bold", va="center")
    fig.text(0.370, 0.792, "清晰公开数据集 vs 真实图传退化画面", color=SUB,
             fontsize=8.2, va="center")

    rows = [("清晰集", a_clean, GREEN, "同一模型"),
            ("图传集", a_deg, RED, "仅清晰训练"),
            ("混训后", b_deg, GREEN, "降质增广")]
    y = 0.716
    for label, val, color, note in rows:
        fig.text(0.370, y, label, color=INK, fontsize=8.6, va="center")
        # 条形从 0 起算，不做截断，避免夸大差距；宽度留出右侧数值空间
        fig.patches.append(Rectangle((0.428, y - 0.011), max(0.004, val / 100 * 0.150),
                                     0.022, transform=fig.transFigure, facecolor=color,
                                     edgecolor="none", alpha=0.85, zorder=3))
        fig.text(0.640, y, f"{val:.2f}%", color=color, fontsize=9.2, fontweight="bold",
                 ha="right", va="center")
        fig.text(0.370, y - 0.028, note, color=SUB, fontsize=7, va="center")
        y -= 0.080

    fig.text(0.370, 0.452, f"−{a_clean - a_deg:.2f} pp", color=RED, fontsize=19,
             fontweight="bold", va="center")
    fig.text(0.370, 0.420, "仅换输入质量，精度断崖", color=SUB, fontsize=8, va="center")

    fig.text(0.370, 0.372, f"降质增广后回到 {b_deg:.2f}%，", color=GREEN,
             fontsize=8.6, fontweight="bold", va="center")
    fig.text(0.370, 0.346, f"差距收窄到 {a_clean - b_deg:.2f} pp。", color=GREEN,
             fontsize=8.6, fontweight="bold", va="center")
    fig.text(0.370, 0.314, "数据源  experiment_out/acc_data.json", color=SUB,
             fontsize=7, va="center")

    # ---------------- ③ 端侧约束 ----------------
    card(fig, 0.668, 0.300, 0.300, 0.560)
    badge(fig, 0.694, 0.826, "03", BLUE)
    fig.text(0.714, 0.826, "端侧约束", color=INK, fontsize=11.5,
             fontweight="bold", va="center")
    fig.text(0.688, 0.792, "装得下、加载不失败、不卡主线程、离线", color=SUB,
             fontsize=8.2, va="center")

    items = [
        ("20.96 MB", "float32 单模型，APK 直装", GREEN),
        ("104 ms", "单帧推理，跑在后台 isolate", GREEN),
        ("0 依赖", "离线推理，不连网也能识别", BLUE),
    ]
    y = 0.706
    for val, note, color in items:
        fig.text(0.688, y, val, color=color, fontsize=15, fontweight="bold", va="center")
        fig.text(0.688, y - 0.036, note, color=SUB, fontsize=8, va="center")
        y -= 0.094

    card(fig, 0.688, 0.372, 0.262, 0.074, edge=RED, face=RED_L, r=0.008, lw=0.9, z=3)
    fig.text(0.700, 0.424, "踩过的坑：fp16 版本装得下但加载不了", color=RED,
             fontsize=8, fontweight="bold", va="center")
    fig.text(0.700, 0.398, "输入张量为 float16，CPU 卷积内核直接拒载，"
             "最终选 float32", color=SUB, fontsize=7.6, va="center")

    fig.text(0.688, 0.344, "选型依据：先能跑，再谈省一半体积", color=INK,
             fontsize=8.2, va="center")

    # ---------------- 底部：APP 模型测试 ----------------
    fig.patches.append(FancyBboxPatch(
        (0.032, 0.105), 0.936, 0.165,
        boxstyle="round,pad=0,rounding_size=0.014",
        linewidth=0, facecolor=GREEN_D,
        transform=fig.transFigure, zorder=2))
    fig.text(0.056, 0.230, "APP 模型测试：随拍随识别", color="white", fontsize=13.5,
             fontweight="bold", va="center", zorder=4)
    fig.text(0.056, 0.186, "手机拍摄或选择图片即可本地识别；不依赖网络，结果与数据留在本机",
             color="#D8EEDF", fontsize=9, va="center", zorder=4)
    fig.text(0.056, 0.148, "图传低清退化另按成像与链路实验单独验证，不混用两套结论",
             color="#B9DCC5", fontsize=8.2, va="center", zorder=4)

    chips = [("4 类", "病虫害识别"), ("104 ms", "单帧本地推理"), ("39 类", "扩展模型可选")]
    x = 0.620
    for val, note in chips:
        card(fig, x, 0.130, 0.108, 0.115, edge=GREEN, face="#2A8F55", r=0.010, lw=1.0, z=3)
        fig.text(x + 0.054, 0.198, val, color="white", fontsize=13,
                 fontweight="bold", ha="center", va="center", zorder=5)
        fig.text(x + 0.054, 0.156, note, color="#D8EEDF", fontsize=7,
                 ha="center", va="center", zorder=5)
        x += 0.120

    out = OUT / "三大约束报告图.png"
    fig.savefig(out, dpi=200, facecolor=BG)
    print(f"已生成: {out}")
    print(f"  地面 {ground_w:.2f} m / {mm_per_px:.2f} mm/px / 3 mm → {spot_px:.2f} px"
          f"（320 输入 {spot_px_320:.2f} px）")


if __name__ == "__main__":
    main()
