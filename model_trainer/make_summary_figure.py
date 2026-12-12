# -*- coding: utf-8 -*-
"""生成「端侧推理 · 成果闭环」报告图（16:9 · 200 DPI）

数据来源：
  experiment_out/acc_data.json   A/B 对照实验（8300 张验证图，真跑）
  runs/convert_exp/v3132_frames.log  真机单帧耗时
  lib/services/model_inference_service.dart  常驻 isolate / 四线程 / float32

用法：python make_summary_figure.py
"""

import json
import re
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Rectangle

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


def mean_ms() -> float:
    text = (OUT / "v3132_frames.log").read_text(encoding="utf-8", errors="ignore")
    vals = re.findall(r"均值([\d.]+)ms", text)
    return float(vals[-1]) if vals else 0.0


def main():
    d = json.loads(ACC.read_text(encoding="utf-8"))["models"]
    a_clean, a_deg = d["A_clean"]["clean_acc"], d["A_clean"]["deg_acc"]
    b_clean, b_deg = d["B_mix"]["clean_acc"], d["B_mix"]["deg_acc"]
    gain = b_deg - a_deg
    ms = mean_ms()
    n_val = d["A_clean"]["deg_tot"]

    fig = plt.figure(figsize=(12.8, 7.2), dpi=200, facecolor=BG)

    # ---------------- 页眉 ----------------
    fig.patches.append(Rectangle((0, 0.90), 1, 0.10, transform=fig.transFigure,
                                 facecolor=GREEN, edgecolor="none", zorder=2))
    fig.text(0.032, 0.960, "端侧推理：精度、可用性与作业闭环", color="white",
             fontsize=21, fontweight="bold", va="center")
    fig.text(0.032, 0.916, "同一网络结构 · 唯一变量是训练数据 · 全部指标实测",
             color="#DFF3E6", fontsize=9.5, va="center")
    fig.text(0.968, 0.955, "A/B 对照实验", color="white",
             fontsize=11, fontweight="bold", ha="right", va="center")

    # ---------------- 左：精度恢复 ----------------
    card(fig, 0.032, 0.150, 0.468, 0.705)
    fig.text(0.050, 0.812, "① 精度恢复：降质训练把真实图传分布拉回来", color=INK,
             fontsize=12.5, fontweight="bold", va="center")
    fig.text(0.050, 0.783, f"{n_val} 张验证图 · 同一 yolo11s-cls 结构，只换训练数据",
             color=SUB, fontsize=8.3, va="center")

    ax = fig.add_axes([0.085, 0.470, 0.380, 0.285])
    ax.set_zorder(5)
    ax.patch.set_visible(False)
    groups = ["干净验证集", "480p 降质验证集"]
    a_vals = [a_clean, a_deg]
    b_vals = [b_clean, b_deg]
    x = [0, 1]
    wbar = 0.30
    bars_a = ax.bar([i - wbar / 2 - 0.01 for i in x], a_vals, width=wbar,
                    color=RED, label="A 组：仅清晰数据训练")
    bars_b = ax.bar([i + wbar / 2 + 0.01 for i in x], b_vals, width=wbar,
                    color=GREEN, label="B 组：降质混训")
    for b, v in list(zip(bars_a, a_vals)) + list(zip(bars_b, b_vals)):
        ax.text(b.get_x() + b.get_width() / 2, v + 1.2, f"{v:.2f}%", ha="center",
                va="bottom", fontsize=8.5, fontweight="bold", color=INK)
    ax.set_xticks(x)
    ax.set_xticklabels(groups, fontsize=9, color=INK)
    ax.set_ylim(60, 108)
    ax.set_yticks([70, 80, 90, 100])
    ax.set_yticklabels(["70%", "80%", "90%", "100%"], fontsize=7.2, color=SUB)
    ax.tick_params(length=0)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.spines["left"].set_color(EDGE)
    ax.spines["bottom"].set_color(EDGE)
    ax.grid(axis="y", color=EDGE, linewidth=0.5, zorder=0)
    ax.legend_.remove() if ax.get_legend() else None
    # 手工图例，避免压住坐标轴标签
    for lx, color, text in ((0.052, RED, "A 组：仅清晰数据训练"),
                            (0.248, GREEN, "B 组：降质混训")):
        fig.patches.append(Rectangle((lx, 0.437), 0.011, 0.014,
                                     transform=fig.transFigure, facecolor=color,
                                     edgecolor="none", zorder=6))
        fig.text(lx + 0.016, 0.444, text, color=SUB, fontsize=7.6, va="center")

    fig.text(0.050, 0.393, f"+{gain:.2f}", color=GREEN, fontsize=32,
             fontweight="bold", va="center")
    fig.text(0.168, 0.393, "个百分点", color=GREEN, fontsize=12,
             fontweight="bold", va="center")
    fig.text(0.050, 0.352, f"降质集：A 组 {a_deg:.2f}% → B 组 {b_deg:.2f}%", color=INK,
             fontsize=9.5, va="center")
    fig.text(0.050, 0.322, f"干净集两组几乎持平（{a_clean:.2f}% / {b_clean:.2f}%），"
             "说明提升来自数据分布而非网络容量", color=SUB, fontsize=8.3, va="center")
    fig.text(0.050, 0.292, "降质方式：σ=1.5 高斯噪声 + JPEG q=40 + 0.5 倍下采样，"
             "对齐图传真实链路", color=SUB, fontsize=8.3, va="center")
    fig.text(0.050, 0.168, "数据源  experiment_out/acc_data.json", color=SUB,
             fontsize=7, va="center")

    # ---------------- 右上：端侧可用 ----------------
    card(fig, 0.515, 0.505, 0.453, 0.350)
    fig.text(0.533, 0.822, "② 端侧可用：能装、能跑、不卡界面", color=INK,
             fontsize=12.5, fontweight="bold", va="center")

    items = [
        ("float32 · 20.96 MB", "全机型可加载",
         "fp16 版本输入为 float16，CPU 内核拒载，故不采用", GREEN),
        ("后台常驻 isolate", "主线程不参与推理",
         "推理全程在独立 isolate，相机与 UI 线程零阻塞", BLUE),
        ("4 线程 · 104 ms/帧", f"真机均值 {ms:.0f} ms",
         "360 帧连续输出，帧间隔 0.62 s，满足 600 ms 采样", GOLD),
    ]
    y = 0.772
    for title, tag, note, color in items:
        fig.text(0.533, y, title, color=color, fontsize=10.2, fontweight="bold", va="center")
        fig.text(0.760, y, tag, color=INK, fontsize=9, va="center")
        fig.text(0.533, y - 0.030, note, color=SUB, fontsize=8, va="center")
        y -= 0.090

    # ---------------- 右下：作业闭环 ----------------
    card(fig, 0.515, 0.150, 0.453, 0.335)
    fig.text(0.533, 0.452, "③ 作业闭环：从识别到数据回流", color=INK,
             fontsize=12.5, fontweight="bold", va="center")
    fig.text(0.533, 0.424, "每一步都在 App 内落库，可追溯、可复核、可再训练",
             color=SUB, fontsize=8.2, va="center")

    steps = ["识别", "复核", "处方", "喷洒", "归档", "回流"]
    xs = [0.533, 0.673, 0.813, 0.533, 0.673, 0.813]
    ys = [0.330, 0.330, 0.330, 0.222, 0.222, 0.222]
    for i, (s, x, yy) in enumerate(zip(steps, xs, ys)):
        face = GREEN_L if i < 5 else GOLD_L
        edge = GREEN if i < 5 else GOLD
        card(fig, x, yy - 0.026, 0.115, 0.052, edge=edge, face=face, r=0.008, lw=1.0, z=3)
        fig.text(x + 0.0575, yy + 0.006, s, color=INK, fontsize=10,
                 fontweight="bold", ha="center", va="center", zorder=6)
        fig.text(x + 0.0575, yy - 0.014, f"{i + 1}", color=edge, fontsize=7,
                 ha="center", va="center", zorder=6)
    for x0, x1, yy in ((0.650, 0.671, 0.330), (0.790, 0.811, 0.330),
                       (0.650, 0.671, 0.222), (0.790, 0.811, 0.222)):
        fig.text((x0 + x1) / 2, yy, "→", color=SUB, fontsize=11,
                 ha="center", va="center")
    fig.text(0.8705, 0.276, "↓", color=SUB, fontsize=11, ha="center", va="center")
    fig.text(0.533, 0.168, "回流：现场复核结果与错例回到数据集，进入下一轮训练",
             color=SUB, fontsize=7.5, va="center")

    # ---------------- 底部横幅 ----------------
    fig.patches.append(FancyBboxPatch(
        (0.032, 0.045), 0.936, 0.072,
        boxstyle="round,pad=0,rounding_size=0.010",
        linewidth=0, facecolor=GREEN_D,
        transform=fig.transFigure, zorder=2))
    fig.text(0.500, 0.081, "从一张田间图，到可验证、可部署、可迭代的本地识别能力",
             color="white", fontsize=15, fontweight="bold", ha="center", va="center")

    out = OUT / "端侧推理成果闭环图.png"
    fig.savefig(out, dpi=200, facecolor=BG)
    print(f"已生成: {out}")
    print(f"  A 降质 {a_deg:.2f}% → B 降质 {b_deg:.2f}%（+{gain:.2f}pp）| 真机 {ms:.0f} ms")


if __name__ == "__main__":
    main()
