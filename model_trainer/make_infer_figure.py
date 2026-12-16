# -*- coding: utf-8 -*-
"""生成「端侧推理：输出归一化与异常回包」报告图（16:9 · 200 DPI）

版式与「模型转换」页同一套语言：白底 + 顶部绿色渐变标题条 + 浅底圆角卡片 + 绿色胶囊。
只留三层：三个指标 → 归一化对比 → 请求 ID 时序。

数据来源：
  runs/convert_exp/normalize_report.json  归一化实验（概率输出 vs 原始分数）
  runs/convert_exp/v3132_frames.log       真机连续帧日志

用法：python make_infer_figure.py
"""

import json
import re
from datetime import datetime
from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Rectangle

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
RED_M = "#E8BFBF"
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


def read_frames(path: Path):
    """返回 (最后一帧号, 平均采样间隔秒)"""
    text = path.read_text(encoding="utf-8", errors="ignore")
    pat = re.compile(r"(\d{2}:\d{2}:\d{2}\.\d{3}).*第(\d+)帧")
    hits = pat.findall(text)
    if len(hits) < 2:
        raise ValueError(f"{path} 中帧记录不足")
    last_no = int(hits[-1][1])
    t0 = datetime.strptime(hits[0][0], "%H:%M:%S.%f")
    t1 = datetime.strptime(hits[-1][0], "%H:%M:%S.%f")
    n0 = int(hits[0][1])
    interval = (t1 - t0).total_seconds() / max(1, last_no - n0)
    return last_no, interval


def main():
    rep = json.loads((OUT / "normalize_report.json").read_text(encoding="utf-8"))
    r0 = rep["rows"][0]
    agree = rep["same_top1"]
    raw_pct = r0["raw_as_prob_conf"] * 100
    total_frames, interval = read_frames(OUT / "v3132_frames.log")

    fig = plt.figure(figsize=(12.8, 7.2), dpi=200, facecolor=BG)
    header(fig, "端侧推理：输出归一化与异常回包",
           "39 类 · 输入 320×320 · 概率 / 原始分数双兼容")

    # ---------------- 三个指标 ----------------
    kpis = [(f"{agree}/{rep['samples']}", "归一化前后 top-1 一致", GREEN_D, 0.048),
            ("1.0000", "归一化后置信度", GREEN_D, 0.360),
            (f"{total_frames} 帧", "真机连续输出未挂起", INK, 0.672)]
    for big, label, tint, x in kpis:
        rrect(fig, x, 0.640, 0.280, 0.180, r=0.016, face=GREEN_L,
              edge=GREEN_M, lw=1.4)
        fig.text(x + 0.026, 0.756, big, color=tint, fontsize=40,
                 fontweight="bold", va="center", zorder=4)
        fig.text(x + 0.026, 0.678, label, color=SUB, fontsize=13, va="center",
                 zorder=4)

    # ---------------- ① 归一化 ----------------
    rrect(fig, 0.048, 0.275, 0.472, 0.310, r=0.016, face=WHITE, edge=GREEN_M,
          lw=1.4)
    fig.text(0.070, 0.552, "① 归一化：只改置信度，不改结论", color=INK,
             fontsize=15, fontweight="bold", va="center", zorder=4)

    rows = [(0.466, f"Σ = {r0['probs_sum']:.6f}", "直接用概率",
             f"置信度 {r0['probs_conf']:.4f}", GREEN_L, GREEN_M, GREEN_D),
            (0.388, f"Σ = {r0['logits_sum']:.3f}", "直接当概率",
             f"显示 {raw_pct:.0f}%", RED_L, RED_M, RED)]
    for y, total, how, conf, face, edge, color in rows:
        rrect(fig, 0.070, y, 0.428, 0.062, r=0.014, face=face, edge=edge,
              lw=1.2, z=3)
        fig.text(0.086, y + 0.031, total, color=color, fontsize=16,
                 fontweight="bold", va="center", family="Consolas", zorder=5)
        fig.text(0.268, y + 0.031, how, color=INK, fontsize=13, va="center",
                 zorder=5)
        fig.text(0.484, y + 0.031, conf, color=color, fontsize=13,
                 fontweight="bold", ha="right", va="center", zorder=5)

    fig.text(0.070, 0.330, "本模型输出层已带 softmax，旧模型不带则需补算稳定 softmax",
             color=SUB, fontsize=12.5, va="center", zorder=4)

    # ---------------- ② 请求 ID ----------------
    rrect(fig, 0.540, 0.275, 0.412, 0.310, r=0.016, face=WHITE, edge=GREEN_M,
          lw=1.4)
    fig.text(0.562, 0.552, "② 请求 ID：成功或异常都必须回包", color=INK,
             fontsize=15, fontweight="bold", va="center", zorder=4)

    x_left, x_right = 0.622, 0.874
    for cx, name, w in ((x_left, "主线程", 0.112), (x_right, "推理 isolate", 0.126)):
        rrect(fig, cx - w / 2, 0.492, w, 0.042, r=0.021, face="#F2F5F3",
              edge=GREEN_M, lw=1.0, z=3)
        fig.text(cx, 0.513, name, color=INK, fontsize=12, fontweight="bold",
                 ha="center", va="center", zorder=4)

    for cx in (x_left, x_right):
        fig.patches.append(Rectangle((cx - 0.0007, 0.360), 0.0014, 0.126,
                                     transform=fig.transFigure,
                                     facecolor=GREEN_M, edgecolor="none",
                                     zorder=2))

    steps = [(0.452, "send _Request(id=n)", GREEN, True, False),
             (0.398, "_Reply(id=n, result)", GREEN, False, False),
             (0.344, "_Error(id=n, msg)", RED, False, True)]
    for y, label, color, to_right, dashed in steps:
        if to_right:
            x0, x1 = x_left + 0.004, x_right - 0.004
        else:
            x0, x1 = x_right - 0.004, x_left + 0.004
        fig.patches.append(FancyArrowPatch(
            (x0, y), (x1, y), arrowstyle="-|>", mutation_scale=14, linewidth=1.4,
            color=color, linestyle=(0, (4, 2.5)) if dashed else "solid",
            transform=fig.transFigure, zorder=6, shrinkA=0, shrinkB=0))
        fig.text((x_left + x_right) / 2, y + 0.016, label, color=color,
                 fontsize=11, ha="center", va="center", family="Consolas",
                 zorder=7)

    fig.text(0.562, 0.310, "没回包：pending 永久占位，后续帧全被跳过", color=RED,
             fontsize=12.5, va="center", zorder=4)

    # ---------------- 结论 ----------------
    rrect(fig, 0.048, 0.115, 0.440, 0.090, r=0.045, face=GREEN_D, z=3)
    fig.text(0.070, 0.160, "归一化让阈值能用，回包让界面不卡", color=WHITE,
             fontsize=19, fontweight="bold", va="center", zorder=4)
    fig.text(0.952, 0.160, "实测 360 帧，未出现永久等待", color=SUB,
             fontsize=12, ha="right", va="center")

    out = OUT / "端侧推理实验报告图.png"
    fig.savefig(out, dpi=200, facecolor=BG)
    print(f"已生成: {out}")
    print(f"  归一化一致 {agree}/{rep['samples']} | 直接当概率 {raw_pct:.0f}% | "
          f"连续 {total_frames} 帧 间隔 {interval:.2f}s")


if __name__ == "__main__":
    main()
