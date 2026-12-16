# -*- coding: utf-8 -*-
"""生成「端侧推理：输出归一化与异常回包」报告图（16:9 · 200 DPI）

这一页换构图，避免整套片子都是「三张指标卡 + 两个面板 + 一个胶囊」：
  左栏：两个超大数字对撞（4113%  vs  1.0000）
  右栏：消息气泡还原 主线程 ↔ 推理 isolate 的请求 / 回包
  底部：一条细证据带（360 帧）
配色与字体仍沿用同一套，保证还是同一本片子。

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
RED_M = "#E8BFBF"
GRAY_L = "#F3F6F4"
GRAY_M = "#D9E3DC"
RULE = "#E4EEE8"
WHITE = "#FFFFFF"

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "SimSun"]
plt.rcParams["axes.unicode_minus"] = False


def rrect(fig, x, y, w, h, r=0.014, face=WHITE, edge="none", lw=0, z=2):
    fig.patches.append(FancyBboxPatch(
        (x, y), w, h, boxstyle=f"round,pad=0,rounding_size={r}",
        linewidth=lw, edgecolor=edge, facecolor=face,
        transform=fig.transFigure, zorder=z))


def rule(fig, x0, x1, y, color=RULE, h=0.0016):
    fig.patches.append(Rectangle((x0, y), x1 - x0, h,
                                 transform=fig.transFigure, facecolor=color,
                                 edgecolor="none", zorder=3))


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


def bubble(fig, x, y, w, text, face, edge, color, size=13.5):
    h = 0.072
    rrect(fig, x, y, w, h, r=0.020, face=face, edge=edge, lw=1.2, z=3)
    fig.text(x + 0.016, y + h / 2, text, color=color, fontsize=size,
             va="center", family="Consolas", zorder=5)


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
    raw = r0["raw_as_prob_conf"]
    total_frames, interval = read_frames(OUT / "v3132_frames.log")

    fig = plt.figure(figsize=(12.8, 7.2), dpi=200, facecolor=BG)
    header(fig, "端侧推理：输出归一化与异常回包",
           "39 类 · 输入 320×320 · 概率 / 原始分数双兼容")

    # ---------------- 左：两个数字对撞 ----------------
    fig.text(0.048, 0.800, "① 归一化", color=GREEN_D, fontsize=14,
             fontweight="bold", va="center")

    fig.text(0.048, 0.748, "没归一化 · 原始分数直接当概率", color=SUB,
             fontsize=14, va="center")
    fig.text(0.048, 0.650, f"{raw * 100:.0f}%", color=RED, fontsize=58,
             fontweight="bold", va="center")
    fig.text(0.290, 0.670, "0.5 阈值彻底失效", color=INK, fontsize=16,
             fontweight="bold", va="center")
    fig.text(0.290, 0.626, "低置信样本本应被拦下", color=SUB, fontsize=12.5,
             va="center")

    rule(fig, 0.048, 0.560, 0.576)

    fig.text(0.048, 0.522, "归一化后 · 本模型输出 Σ = 1.000000", color=SUB,
             fontsize=14, va="center")
    fig.text(0.048, 0.424, f"{r0['probs_conf']:.4f}", color=GREEN_D, fontsize=58,
             fontweight="bold", va="center")
    fig.text(0.322, 0.444, "置信度可当阈值用", color=INK, fontsize=16,
             fontweight="bold", va="center")
    fig.text(0.322, 0.400, "恒在 (0, 1]，可直接比 0.5", color=SUB, fontsize=12.5,
             va="center")

    fig.text(0.048, 0.344, "两条分支 top-1 完全一致：归一化只改置信度，不改结论",
             color=SUB, fontsize=13, va="center")

    # ---------------- 右：消息气泡 ----------------
    fig.text(0.612, 0.800, "② 异常回包", color=GREEN_D, fontsize=14,
             fontweight="bold", va="center")
    fig.text(0.612, 0.744, "主线程", color=SUB, fontsize=11.5, fontweight="bold",
             va="center")
    fig.text(0.952, 0.744, "推理 isolate", color=SUB, fontsize=11.5,
             fontweight="bold", ha="right", va="center")

    msgs = [
        (0.612, 0.201, "send _Request(id=7)", GRAY_L, GRAY_M, INK),
        (0.742, 0.210, "_Reply(id=7, result)", GREEN_L, GREEN_M, GREEN_D),
        (0.769, 0.183, "_Error(id=8, msg)", RED_L, RED_M, RED),
        (0.612, 0.201, "send _Request(id=9)", GRAY_L, GRAY_M, INK),
    ]
    for i, (x, w, txt, face, edge, color) in enumerate(msgs):
        bubble(fig, x, 0.636 - i * 0.090, w, txt, face, edge, color)

    fig.text(0.612, 0.322, "成功、异常都回包 → pending 不会永久占位", color=SUB,
             fontsize=13, va="center")

    # ---------------- 底部证据带 ----------------
    rule(fig, 0.048, 0.952, 0.252)
    fig.text(0.048, 0.180, f"{total_frames} 帧", color=GREEN_D, fontsize=30,
             fontweight="bold", va="center")
    fig.text(0.158, 0.180, "真机连续输出，异常分支未触发永久等待", color=INK,
             fontsize=14, va="center")
    fig.text(0.952, 0.180, "真机 Redmi 22041216C · Android 14 · 帧间隔 "
             f"{interval:.2f} s", color=SUB, fontsize=12.5, ha="right",
             va="center")

    out = OUT / "端侧推理实验报告图.png"
    fig.savefig(out, dpi=200, facecolor=BG)
    print(f"已生成: {out}")
    print(f"  归一化一致 {agree}/{rep['samples']} | 直接当概率 {raw * 100:.0f}% | "
          f"连续 {total_frames} 帧 间隔 {interval:.2f}s")


if __name__ == "__main__":
    main()
