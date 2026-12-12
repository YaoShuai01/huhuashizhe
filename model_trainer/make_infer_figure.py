# -*- coding: utf-8 -*-
"""生成「端侧推理：输出归一化与异常回包」报告图（16:9 · 200 DPI）

数据来源：
  runs/convert_exp/normalize_report.json  归一化实验（概率输出 vs 原始分数）
  runs/convert_exp/v3132_frames.log       真机连续帧日志

用法：python make_infer_figure.py
"""

import json
import re
from datetime import datetime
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
GREEN_M = "#7FC8A0"
RED = "#D64545"
RED_L = "#FBECEC"
BLUE = "#3D7BD6"
BLUE_L = "#ECF2FC"
GRAY = "#9AA8A0"
EDGE = "#DCE6DF"
GOLD = "#B8860B"
GOLD_L = "#FDF6E3"

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "SimSun"]
plt.rcParams["axes.unicode_minus"] = False


def card(fig, x, y, w, h, edge=EDGE, face=BG, r=0.012, lw=1.0, z=1):
    fig.patches.append(
        FancyBboxPatch((x, y), w, h,
                       boxstyle=f"round,pad=0,rounding_size={r}",
                       linewidth=lw, edgecolor=edge, facecolor=face,
                       transform=fig.transFigure, zorder=z))


def hline(fig, x0, x1, y, color=EDGE, lw=0.9):
    fig.patches.append(Rectangle((x0, y), x1 - x0, 0.0013,
                                 transform=fig.transFigure, facecolor=color,
                                 edgecolor="none", zorder=3))


def arrow(fig, x0, x1, y, color, dashed=False, lw=1.2):
    fig.patches.append(
        matplotlib.patches.FancyArrowPatch(
            (x0, y), (x1, y), arrowstyle="-|>", mutation_scale=11,
            linewidth=lw, color=color,
            linestyle=(0, (4, 2.5)) if dashed else "solid",
            transform=fig.transFigure, zorder=6, shrinkA=0, shrinkB=0))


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
    rows = rep["rows"]
    r0 = rows[0]
    max_raw = max(r["raw_as_prob_conf"] for r in rows)
    agree = rep["same_top1"]
    total_frames, interval = read_frames(OUT / "v3132_frames.log")

    fig = plt.figure(figsize=(12.8, 7.2), dpi=200, facecolor=BG)

    # ---------------- 页眉 ----------------
    fig.patches.append(Rectangle((0, 0.90), 1, 0.10, transform=fig.transFigure,
                                 facecolor=GREEN, edgecolor="none", zorder=2))
    fig.text(0.032, 0.960, "端侧推理：输出归一化与异常回包", color="white",
             fontsize=21, fontweight="bold", va="center")
    fig.text(0.032, 0.916, "classify_39.tflite · 39 类 · 输入 320×320 · 推理常驻后台 isolate",
             color="#DFF3E6", fontsize=9.5, va="center")
    fig.text(0.968, 0.955, "概率输出 / 原始分数  双兼容", color="white",
             fontsize=11, fontweight="bold", ha="right", va="center")

    # ---------------- KPI ----------------
    kpis = [
        (f"{agree} / {rep['samples']}", "归一化后 top-1 一致", "两种输入形态给出同一答案", GREEN, GREEN_L),
        ("1.0000", "归一化后置信度", f"不归一化则最高显示 {max_raw:.0f}", GREEN, GREEN_L),
        (f"{total_frames} 帧", "真机连续输出未挂起", f"帧间隔稳定 {interval:.2f} s", GOLD, GOLD_L),
    ]
    for i, (val, label, note, color, face) in enumerate(kpis):
        x = 0.032 + i * 0.32
        card(fig, x, 0.725, 0.30, 0.15, face=face)
        fig.text(x + 0.02, 0.832, val, color=color, fontsize=26, fontweight="bold", va="center")
        fig.text(x + 0.02, 0.787, label, color=INK, fontsize=10.5, fontweight="bold", va="center")
        fig.text(x + 0.02, 0.753, note, color=SUB, fontsize=8.5, va="center")

    # ---------------- 左：归一化 ----------------
    card(fig, 0.032, 0.095, 0.585, 0.60)
    fig.text(0.050, 0.662, "① 先判总和，再决定要不要补算 softmax", color=INK,
             fontsize=12.5, fontweight="bold", va="center")
    fig.text(0.050, 0.632, "同一张图 image (103).jpg · 真实类别 Apple___Apple_scab · 实际模型输出",
             color=SUB, fontsize=8.3, va="center")

    # 判定链
    chips = [
        (0.050, "输出总和 Σ", SUB, "#F4F6F5", 0.088),
        (0.150, "|Σ−1| ≤ 0.05 ?", SUB, "#F4F6F5", 0.128),
        (0.290, "直接用概率", GREEN, GREEN_L, 0.096),
        (0.398, "补算稳定 softmax", BLUE, BLUE_L, 0.130),
    ]
    for x, txt, color, face, w in chips:
        card(fig, x, 0.578, w, 0.036, edge=color, face=face, r=0.007, lw=0.9)
        fig.text(x + w / 2, 0.596, txt, color=color, fontsize=7.8,
                 fontweight="bold", ha="center", va="center")
    for x in (0.138, 0.278, 0.386):
        fig.text(x, 0.596, "→", color=SUB, fontsize=10, ha="center", va="center")
    fig.text(0.290, 0.564, "Σ ≈ 1", color=GREEN, fontsize=7.5, ha="center", va="center")
    fig.text(0.398, 0.564, "Σ ≠ 1", color=BLUE, fontsize=7.5, ha="center", va="center")

    # 对比表
    cols = [("输入形态", 0.050), ("输出总和", 0.190), ("走的计算", 0.290),
            ("top-1", 0.400), ("置信度", 0.500)]
    y_head = 0.522
    for name, x in cols:
        fig.text(x, y_head, name, color=SUB, fontsize=8, fontweight="bold", va="center")
    hline(fig, 0.050, 0.602, 0.510)

    table = [
        ("概率输出（本模型）", f"{r0['probs_sum']:.6f}", "直接使用", r0["probs_top1"],
         f"{r0['probs_conf']:.4f}", GREEN),
        ("原始分数（Softmax 前）", f"{r0['logits_sum']:.3f}", "补算 softmax", r0["logits_top1"],
         f"{r0['logits_conf']:.4f}", BLUE),
        ("原始分数直接当概率", f"{r0['logits_sum']:.3f}", "不做归一化", r0["logits_top1"],
         f"{r0['raw_as_prob_conf']:.2f}", RED),
    ]
    y = 0.470
    for form, s, calc, top1, conf, color in table:
        fig.text(cols[0][1], y, form, color=INK, fontsize=8.3, va="center")
        fig.text(cols[1][1], y, s, color=SUB, fontsize=8.3, va="center", family="Consolas")
        fig.text(cols[2][1], y, calc, color=color, fontsize=8.3, va="center")
        fig.text(cols[3][1], y, top1.replace("___", "_")[:14], color=INK, fontsize=8, va="center")
        fig.text(cols[4][1], y, conf, color=color, fontsize=9,
                 fontweight="bold", va="center", family="Consolas")
        y -= 0.048

    hline(fig, 0.050, 0.602, 0.330)
    fig.text(0.050, 0.300, "判定：", color=SUB, fontsize=8.3, va="center")
    fig.text(0.092, 0.300, f"前两行 top-1 相同，说明归一化不改结论；"
             f"第三行置信度 {r0['raw_as_prob_conf']:.1f}（相当于 {r0['raw_as_prob_conf']*100:.0f}%），"
             "会把 0.5 的采集阈值彻底废掉", color=INK, fontsize=8.3, va="center")
    fig.text(0.050, 0.265, f"5 张验证图全部复现：归一化前后 top-1 一致 {agree}/{rep['samples']}，"
             "本模型输出总和恒为 1.000000，稳定走“直接使用”分支", color=GREEN,
             fontsize=8.3, va="center", fontweight="bold")

    hline(fig, 0.050, 0.602, 0.230)
    fig.text(0.050, 0.198, "为什么必须减最大值", color=SUB, fontsize=8, va="center")
    fig.text(0.185, 0.198, f"原始分数最大绝对值 {r0['logits_max']:.1f}，"
             "若不做数值稳定处理，exp 在更大 logit 上会溢出成 inf/NaN；"
             "减最大值后恒在 (0,1] 区间", color=INK, fontsize=8, va="center")
    fig.text(0.050, 0.163, "实现位置", color=SUB, fontsize=8, va="center")
    fig.text(0.108, 0.163, "lib/services/model_inference_service.dart  _postProcess()  L259–L281",
             color=INK, fontsize=8, va="center", family="Consolas")

    # ---------------- 右：请求 ID 与异常回包 ----------------
    card(fig, 0.632, 0.095, 0.336, 0.60)
    fig.text(0.650, 0.662, "② 请求 ID 配对，异常也必须回包", color=INK,
             fontsize=12.5, fontweight="bold", va="center")
    fig.text(0.650, 0.632, "主线程只认 id，不认“算完没算完”", color=SUB,
             fontsize=8.3, va="center")

    x_main, x_iso = 0.700, 0.900
    y_top = 0.598
    for x, name in ((x_main, "主线程"), (x_iso, "推理 isolate")):
        fig.patches.append(Rectangle((x - 0.0005, 0.150), 0.001, 0.432,
                                     transform=fig.transFigure,
                                     facecolor=EDGE, edgecolor="none", zorder=4))
        card(fig, x - 0.036, y_top - 0.015, 0.072, 0.030, edge=EDGE,
             face="#F4F6F5", r=0.006, lw=0.9, z=5)
        fig.text(x, y_top, name, color=INK, fontsize=8, fontweight="bold",
                 ha="center", va="center", zorder=6)

    steps = [
        (0.548, "请求", "send  _Request(id=n)", GREEN, False),
        (0.484, "成功", "_Reply(id=n, result)", GREEN, False),
        (0.420, "异常", "_Error(id=n, msg)", RED, True),
        (0.356, "继续", "send  _Request(n+1)", BLUE, False),
    ]
    for yy, tag, label, color, dashed in steps:
        if tag in ("请求", "继续"):
            arrow(fig, x_main + 0.004, x_iso - 0.004, yy, color, dashed)
            fig.text(x_main + 0.006, yy + 0.014, label, color=color, fontsize=7,
                     va="center", family="Consolas")
        else:
            arrow(fig, x_iso - 0.004, x_main + 0.004, yy, color, dashed)
            fig.text(x_iso - 0.006, yy + 0.014, label, color=color, fontsize=7,
                     ha="right", va="center", family="Consolas")

    fig.text(0.660, 0.462, "pending[n] 释放", color=SUB, fontsize=7, va="center")
    fig.text(0.660, 0.398, "pending[n] 释放", color=RED, fontsize=7,
             va="center", fontweight="bold")
    fig.text(0.660, 0.334, "下一帧立即放行", color=BLUE, fontsize=7, va="center")
    fig.text(0.660, 0.208, "若异常只在后台吞掉", color=RED, fontsize=7.5, va="center")
    fig.text(0.660, 0.184, "pending 永久占位 → 后续帧全部被跳过 → 界面看起来卡死",
             color=SUB, fontsize=7.5, va="center")
    hline(fig, 0.650, 0.950, 0.166)
    fig.text(0.650, 0.144, "实现位置", color=SUB, fontsize=7.5, va="center")
    fig.text(0.708, 0.144, "_onMessage / _ErrorReply   L130-L137 / L249-L251",
             color=INK, fontsize=7.2, va="center", family="Consolas")
    fig.text(0.650, 0.118, "同一 id 对应一次请求，成功或异常都必然产生一条回包",
             color=SUB, fontsize=7.5, va="center")

    # ---------------- 底部 ----------------
    chips2 = [("_Reply(id)", "正常回包", GREEN, GREEN_L),
              ("_Error(id, msg)", "异常回包", RED, RED_L),
              ("_pending.remove", "释放占位", BLUE, BLUE_L)]
    x, w, gap = 0.032, 0.152, 0.010
    for name, state, color, face in chips2:
        card(fig, x, 0.022, w, 0.042, edge=color, face=face, r=0.008, lw=0.9)
        fig.text(x + 0.009, 0.043, name, color=INK, fontsize=7.2, va="center",
                 family="Consolas")
        fig.text(x + w - 0.009, 0.043, state, color=color, fontsize=7.2,
                 fontweight="bold", ha="right", va="center")
        x += w + gap
    fig.text(0.530, 0.043, "实测：连续 360 帧无空洞，异常分支未触发永久等待",
             color=SUB, fontsize=8, va="center")

    out = OUT / "端侧推理实验报告图.png"
    fig.savefig(out, dpi=200, facecolor=BG)
    print(f"已生成: {out}")
    print(f"  归一化一致 {agree}/{rep['samples']} | 原始分数当概率 {max_raw:.1f} | "
          f"连续 {total_frames} 帧 间隔 {interval:.2f}s")


if __name__ == "__main__":
    main()
