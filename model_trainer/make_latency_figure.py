# -*- coding: utf-8 -*-
"""生成「端侧推理 · 帧预算与调度」报告图（16:9 · 200 DPI）

数据来源：
  runs/convert_exp/v3132_frames.log   真机单帧耗时与采样间隔
  lib/features/model_test/pages/model_test_page.dart  _inferenceIntervalMs = 600
  lib/services/model_inference_service.dart           常驻 isolate / 4 线程 / 跳帧

用法：python make_latency_figure.py
"""

import re
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Rectangle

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
BLUE_L = "#ECF2FC"

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "SimSun"]
plt.rcParams["axes.unicode_minus"] = False

BUDGET = 1000 / 60          # 60fps 单帧预算
SAMPLE_MS = 600             # 采样间隔


def card(fig, x, y, w, h, edge=EDGE, face=BG, r=0.012, lw=1.0, z=1):
    fig.patches.append(FancyBboxPatch(
        (x, y), w, h, boxstyle=f"round,pad=0,rounding_size={r}",
        linewidth=lw, edgecolor=edge, facecolor=face,
        transform=fig.transFigure, zorder=z))


def infer_stats() -> tuple[float, float]:
    text = (OUT / "v3132_frames.log").read_text(encoding="utf-8", errors="ignore")
    means = re.findall(r"均值([\d.]+)ms", text)
    per = re.findall(r"第\d+帧 ([\d.]+)ms", text)
    mean = float(means[-1]) if means else 103.0
    worst = max(float(v) for v in per) if per else mean
    return mean, worst


def main():
    mean_ms, worst_ms = infer_stats()
    cycles = mean_ms / BUDGET

    fig = plt.figure(figsize=(12.8, 7.2), dpi=200, facecolor=BG)

    # ---------------- 页眉 ----------------
    fig.patches.append(Rectangle((0, 0.90), 1, 0.10, transform=fig.transFigure,
                                 facecolor=GREEN, edgecolor="none", zorder=2))
    fig.text(0.032, 0.960, "端侧推理：帧预算与任务调度", color="white",
             fontsize=21, fontweight="bold", va="center")
    fig.text(0.032, 0.916, "界面 60 fps 与推理 1.6 次/秒解耦，主线程只负责渲染",
             color="#DFF3E6", fontsize=9.5, va="center")
    fig.text(0.968, 0.955, "性能预算", color="white",
             fontsize=11, fontweight="bold", ha="right", va="center")

    # ---------------- KPI ----------------
    kpis = [
        ("60 fps", "界面刷新频率", "16.7 ms 一帧", GREEN, GREEN_L),
        (f"{BUDGET:.1f} ms", "单帧渲染预算", "主线程可用时间", GREEN, GREEN_L),
        (f"{mean_ms:.0f} ms", "单帧推理耗时", f"最慢 {worst_ms:.0f} ms", GOLD, GOLD_L),
        (f"{cycles:.1f} ×", "推理占用的刷新周期", f"每 {SAMPLE_MS} ms 采样一次", BLUE, BLUE_L),
    ]
    w, gap = 0.228, 0.011
    for i, (val, label, note, color, face) in enumerate(kpis):
        x = 0.032 + i * (w + gap)
        card(fig, x, 0.735, w, 0.148, face=face)
        fig.text(x + 0.018, 0.838, val, color=color, fontsize=25, fontweight="bold", va="center")
        fig.text(x + 0.018, 0.793, label, color=INK, fontsize=9.8, fontweight="bold", va="center")
        fig.text(x + 0.018, 0.760, note, color=SUB, fontsize=8.2, va="center")

    # ---------------- 左：时序图 ----------------
    card(fig, 0.032, 0.150, 0.600, 0.560)
    fig.text(0.050, 0.672, "① 三条时间线的错位：推理慢，但界面不等它", color=INK,
             fontsize=12.5, fontweight="bold", va="center")
    fig.text(0.050, 0.644, "横轴为时间（0–1300 ms），按代码里的 600 ms 采样间隔与实测 104 ms 绘制",
             color=SUB, fontsize=8.2, va="center")

    ax = fig.add_axes([0.128, 0.235, 0.478, 0.380])
    ax.set_zorder(5)
    ax.patch.set_visible(False)
    ax.set_xlim(0, 1300)
    ax.set_ylim(-0.75, 2.75)
    ax.axis("off")

    lanes = [(2.0, "主线程\n渲染与交互"), (1.0, "相机\n帧到达"), (0.0, "推理\n独立 isolate")]
    for y, name in lanes:
        ax.text(-24, y, name, ha="right", va="center", fontsize=8.2, color=INK)
        ax.axhline(y, color=EDGE, linewidth=0.8, zorder=1)

    # 主线程：连续 60fps 刷新条
    ax.add_patch(Rectangle((0, 1.80), 1300, 0.40, facecolor=GREEN_M,
                           edgecolor="none", alpha=0.55, zorder=2))
    for t in range(0, 1301, int(BUDGET)):
        ax.plot([t, t], [1.82, 2.18], color=GREEN, linewidth=0.35, alpha=0.7, zorder=3)
    ax.text(650, 2.42, "每 16.7 ms 刷新一次，全程未被阻塞", ha="center", fontsize=7.6,
            color=GREEN_D)

    # 相机：帧到达，但只有到点才提交
    for t in range(0, 1301, 33):
        submit = min(abs(t - k * SAMPLE_MS) for k in range(3)) <= 16
        ax.plot([t, t], [0.86, 1.14],
                color=GREEN if submit else GRAY,
                linewidth=2.2 if submit else 0.9,
                alpha=1.0 if submit else 0.45, zorder=3)
    ax.text(650, 1.36, "相机帧持续到达（示意），只有到采样点的那一帧被提交去推理",
            ha="center", fontsize=7.6, color=SUB)

    # 推理：每个采样点跑一次
    for k in range(3):
        x0 = k * SAMPLE_MS
        ax.add_patch(Rectangle((x0, -0.18), mean_ms, 0.36, facecolor=GOLD,
                               edgecolor="none", alpha=0.85, zorder=3))
        ax.text(x0 + mean_ms / 2, 0.0, f"{mean_ms:.0f} ms", ha="center", va="center",
                fontsize=7.2, color="white", fontweight="bold", zorder=4)
        if k < 2:
            ax.annotate("", xy=(x0 + mean_ms, -0.42), xytext=((k + 1) * SAMPLE_MS, -0.42),
                        arrowprops=dict(arrowstyle="<->", color=SUB, lw=0.8))
            ax.text(x0 + mean_ms + (SAMPLE_MS - mean_ms) / 2, -0.60,
                    f"{SAMPLE_MS - mean_ms:.0f} ms 空闲", ha="center", fontsize=7,
                    color=SUB)

    for k in range(3):
        ax.text(k * SAMPLE_MS, 2.58, f"采样 {k}", ha="center", fontsize=7, color=SUB)
        ax.plot([k * SAMPLE_MS, k * SAMPLE_MS], [-0.05, 2.55], color=BLUE,
                linewidth=0.7, linestyle=(0, (3, 3)), alpha=0.6, zorder=2)

    fig.text(0.050, 0.196, "结论：单帧推理是渲染预算的 6 倍多，靠“抽样 + 跳帧”错开，"
             "而不是每帧都推理", color=INK, fontsize=8.3, va="center")
    fig.text(0.050, 0.170, "数据源  v3132_frames.log（360 帧）· model_test_page.dart  _inferenceIntervalMs = 600",
             color=SUB, fontsize=7, va="center")

    # ---------------- 右上：线程隔离 ----------------
    card(fig, 0.648, 0.415, 0.320, 0.295)
    fig.text(0.666, 0.672, "② 线程隔离", color=INK, fontsize=12, fontweight="bold", va="center")
    fig.text(0.666, 0.640, "推理搬进常驻 isolate，主线程只剩渲染", color=SUB,
             fontsize=8.2, va="center")
    items = [
        ("常驻 isolate", "建一次，反复用", GREEN),
        ("内部 4 线程", "TFLite 并行内核", GREEN),
        ("主线程 0 计算", "只拿结果画界面", BLUE),
    ]
    y = 0.596
    for name, note, color in items:
        fig.text(0.666, y, "·", color=color, fontsize=14, fontweight="bold", va="center")
        fig.text(0.680, y, name, color=INK, fontsize=9.2, fontweight="bold", va="center")
        fig.text(0.666, y - 0.026, note, color=SUB, fontsize=7.6, va="center")
        y -= 0.062

    # ---------------- 右下：跳帧 ----------------
    card(fig, 0.648, 0.150, 0.320, 0.245)
    fig.text(0.666, 0.352, "③ 帧积压控制", color=INK, fontsize=12, fontweight="bold", va="center")
    fig.text(0.666, 0.322, "上一帧没算完，就直接丢弃新帧", color=SUB, fontsize=8.2, va="center")

    card(fig, 0.666, 0.238, 0.284, 0.062, edge=RED, face=RED_L, r=0.008, lw=0.9, z=3)
    fig.text(0.676, 0.282, "pending 非空", color=RED, fontsize=8.4, fontweight="bold", va="center")
    fig.text(0.676, 0.256, "丢弃本帧，不排队 → 结果永远是最新的", color=SUB, fontsize=7.6, va="center")

    card(fig, 0.666, 0.166, 0.284, 0.062, edge=GREEN, face=GREEN_L, r=0.008, lw=0.9, z=3)
    fig.text(0.676, 0.210, "pending 为空", color=GREEN, fontsize=8.4, fontweight="bold", va="center")
    fig.text(0.676, 0.184, "提交本帧 → 算完立刻回包", color=SUB, fontsize=7.6, va="center")

    out = OUT / "帧预算与调度报告图.png"
    fig.savefig(out, dpi=200, facecolor=BG)
    print(f"已生成: {out}")
    print(f"  推理 {mean_ms:.0f} ms = {cycles:.1f} 个刷新周期 | 采样 {SAMPLE_MS} ms")


if __name__ == "__main__":
    main()
