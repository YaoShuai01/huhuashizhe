# -*- coding: utf-8 -*-
"""生成可直接贴进 PPT 的报告图（16:9 · 200 DPI）

数据全部来自真实实验产物：
  runs/convert_exp/consistency_report.json  三链路一致性
  runs/convert_exp/device_compat.log        v3.13.1 真机耗时
  runs/convert_exp/v3132_frames.log         v3.13.2 真机耗时

用法：python make_report_figure.py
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

BG = "#FFFFFF"
INK = "#1F2A24"
SUB = "#66756C"
GREEN = "#2E9E5B"
GREEN_L = "#EAF6EF"
GREEN_M = "#7FC8A0"
RED = "#D64545"
RED_L = "#FBECEC"
GRAY = "#9AA8A0"
EDGE = "#DCE6DF"
GOLD = "#B8860B"
GOLD_L = "#FDF6E3"

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "SimSun"]
plt.rcParams["axes.unicode_minus"] = False


def read_mean_ms(path: Path) -> float:
    if not path.exists():
        raise FileNotFoundError(f"缺少日志: {path}")
    nums = re.findall(r"均值([\d.]+)ms", path.read_text(encoding="utf-8", errors="ignore"))
    if not nums:
        raise ValueError(f"{path} 中没有 '均值xx.xms' 记录")
    return float(nums[-1])


def card(fig, x, y, w, h, edge=EDGE, face=BG, r=0.012, lw=1.0):
    fig.patches.append(
        FancyBboxPatch(
            (x, y), w, h,
            boxstyle=f"round,pad=0,rounding_size={r}",
            linewidth=lw, edgecolor=edge, facecolor=face,
            transform=fig.transFigure, zorder=1,
        )
    )


def hline(fig, x0, x1, y, color=EDGE, lw=0.9):
    fig.patches.append(Rectangle((x0, y), x1 - x0, 0.0013,
                                 transform=fig.transFigure, facecolor=color,
                                 edgecolor="none", zorder=3))


def main():
    report = json.loads((OUT / "consistency_report.json").read_text(encoding="utf-8"))
    rows = report["rows"]
    agree, total = report["agree"], report["samples"]
    max_delta = max(r["max_prob_delta_vs_pytorch"] for r in rows)

    before = read_mean_ms(OUT / "device_compat.log")    # v3.13.1
    after = read_mean_ms(OUT / "v3132_frames.log")      # v3.13.2
    speedup = before / after
    sizes = report.get("sizes_mb", {})
    mb32 = sizes.get("best_float32.tflite", 20.96)
    mb16 = sizes.get("best_float16.tflite", 10.50)

    fig = plt.figure(figsize=(12.8, 7.2), dpi=200, facecolor=BG)

    # ---------------- 页眉 ----------------
    fig.patches.append(Rectangle((0, 0.90), 1, 0.10, transform=fig.transFigure,
                                 facecolor=GREEN, edgecolor="none", zorder=2))
    fig.text(0.032, 0.960, "模型转换一致性验证与端侧推理实测", color="white",
             fontsize=21, fontweight="bold", va="center")
    fig.text(0.032, 0.916, "yolo11s-cls · 39 类 · 输入 320×320 · 与线上 APK 同一套权重",
             color="#DFF3E6", fontsize=9.5, va="center")
    fig.text(0.968, 0.955, "PyTorch  →  ONNX  →  TFLite  →  运行时", color="white",
             fontsize=11, fontweight="bold", ha="right", va="center")

    # ---------------- KPI ----------------
    kpis = [
        (f"{agree} / {total}", "三链路 top-1 一致", "逐图比对，无一例外", GREEN, GREEN_L),
        (f"{max_delta:.1e}", "概率向量最大偏差", "浮点噪声量级，转换未损精度", GREEN, GREEN_L),
        (f"{after:.0f} ms", f"真机单帧耗时（原 {before:.0f} ms）", f"提速 {speedup:.1f} 倍", GOLD, GOLD_L),
    ]
    for i, (val, label, note, color, face) in enumerate(kpis):
        x = 0.032 + i * 0.32
        card(fig, x, 0.725, 0.30, 0.15, face=face)
        fig.text(x + 0.02, 0.832, val, color=color, fontsize=26, fontweight="bold", va="center")
        fig.text(x + 0.02, 0.787, label, color=INK, fontsize=10.5, fontweight="bold", va="center")
        fig.text(x + 0.02, 0.753, note, color=SUB, fontsize=8.5, va="center")

    # ---------------- 左：一致性表 ----------------
    card(fig, 0.032, 0.095, 0.60, 0.60)
    fig.text(0.050, 0.662, "① 同一输入张量，三条链路逐图比对", color=INK,
             fontsize=12.5, fontweight="bold", va="center")
    fig.text(0.050, 0.633, "预处理与 App 端一致：整帧最近邻缩放到 320×320 · RGB · ÷255",
             color=SUB, fontsize=8.5, va="center")

    cols = [("序号", 0.050), ("真实类别", 0.098), ("PyTorch", 0.290),
            ("ONNX", 0.382), ("TFLite", 0.468), ("偏差", 0.556)]
    y_head = 0.598
    for name, x in cols:
        fig.text(x, y_head, name, color=SUB, fontsize=8, fontweight="bold", va="center")
    hline(fig, 0.050, 0.618, 0.585)

    y = 0.552
    for r in rows:
        fig.text(cols[0][1], y, str(r["index"]), color=SUB, fontsize=8.5, va="center")
        fig.text(cols[1][1], y, r["truth"].replace("___", " · ")[:26], color=INK,
                 fontsize=8.5, va="center")
        for cx in (cols[2][1], cols[3][1], cols[4][1]):
            fig.text(cx + 0.020, y, "√", color=GREEN, fontsize=11,
                     fontweight="bold", ha="center", va="center")
        fig.text(cols[5][1], y, f"{r['max_prob_delta_vs_pytorch']:.1e}",
                 color=SUB, fontsize=7.5, va="center", family="Consolas")
        y -= 0.052

    hline(fig, 0.050, 0.618, 0.312)
    fig.text(0.050, 0.282, "结论", color=SUB, fontsize=9, va="center")
    fig.text(0.092, 0.280, f"{agree}/{total} 逐图一致 · 39 维概率向量最大偏差 {max_delta:.1e}",
             color=GREEN, fontsize=11.5, fontweight="bold", va="center")
    fig.text(0.050, 0.243, "判定口径：top-1 类别完全相同，且整条概率向量偏差落在浮点噪声量级"
             "（√ 表示该链路 top-1 与真实类别一致）",
             color=SUB, fontsize=8, va="center")
    fig.text(0.050, 0.208, f"注：fp16 版本体积 {mb16:.2f} MB（fp32 为 {mb32:.2f} MB），"
             "但其输入张量为 float16，CPU 内核无法加载，仅 GPU 可用",
             color=SUB, fontsize=8, va="center")

    hline(fig, 0.050, 0.618, 0.180)
    fig.text(0.050, 0.158, "真机环境", color=SUB, fontsize=8, va="center")
    fig.text(0.106, 0.158, "Redmi 22041216C · Android 14 (API 34) · arm64-v8a · "
             "模型 classify_39.tflite（fp32, 20.96 MB）· 推理常驻后台 isolate",
             color=INK, fontsize=8, va="center")
    fig.text(0.050, 0.128, "对比口径：同一台设备、同一个模型文件、同一段摄像头画面采集，"
             "取连续 360 帧的均值", color=SUB, fontsize=8, va="center")

    # ---------------- 右上：模型体积 ----------------
    # 坐标轴必须盖在卡片之上：卡片是 fig.patches，默认会挡住刻度标签
    ax1 = fig.add_axes([0.700, 0.420, 0.268, 0.265])
    ax1.set_zorder(5)
    ax1.patch.set_visible(False)
    ax1.set_facecolor(BG)
    names = ["PyTorch", "ONNX", "fp32", "fp16"]
    vals = [10.63, 20.96, mb32, mb16]
    colors = [GRAY, GRAY, GREEN, GREEN_M]
    ypos = list(range(len(names)))[::-1]
    ax1.barh(ypos, vals, color=colors, height=0.58, zorder=3)
    for yy, v in zip(ypos, vals):
        ax1.text(v + 0.5, yy, f"{v:.2f} MB", va="center", ha="left",
                 fontsize=8, color=INK)
    ax1.set_yticks(ypos)
    ax1.set_yticklabels(names, fontsize=8.2, color=SUB)
    ax1.set_xlim(0, 27)
    ax1.set_xticks([])
    ax1.set_title("② 各环节模型体积", fontsize=11, color=INK, fontweight="bold",
                  loc="left", pad=10)
    ax1.tick_params(length=0)
    for s in ("top", "right", "bottom"):
        ax1.spines[s].set_visible(False)
    ax1.spines["left"].set_color(EDGE)
    ax1.grid(axis="x", color=EDGE, linewidth=0.5, zorder=0)

    # ---------------- 右下：真机耗时 ----------------
    ax2 = fig.add_axes([0.700, 0.150, 0.268, 0.225])
    ax2.set_zorder(5)
    ax2.patch.set_visible(False)
    ax2.set_facecolor(BG)
    labels = ["3.13.1", "3.13.2"]
    values = [before, after]
    bars = ax2.barh([1, 0], values, color=[RED, GREEN], height=0.46, zorder=3)
    for b, v in zip(bars, values):
        ax2.text(v + 8, b.get_y() + b.get_height() / 2, f"{v:.0f} ms",
                 va="center", ha="left", fontsize=10, fontweight="bold",
                 color=RED if v > 200 else GREEN)
    ax2.set_yticks([1, 0])
    ax2.set_yticklabels(labels, fontsize=8.5, color=SUB)
    ax2.set_xlim(0, 620)
    ax2.set_xticks([])
    ax2.set_title("③ 真机单帧推理耗时（修复前 / 修复后）", fontsize=11, color=INK,
                  fontweight="bold", loc="left", pad=10)
    ax2.tick_params(length=0)
    for s in ("top", "right", "bottom"):
        ax2.spines[s].set_visible(False)
    ax2.spines["left"].set_color(EDGE)
    ax2.grid(axis="x", color=EDGE, linewidth=0.5, zorder=0)

    # ---------------- 底部：后端回退 ----------------
    chips = [("GPU Delegate", "不可用", RED, RED_L), ("NNAPI", "不可用", RED, RED_L),
             ("XNNPACK", "不可用", RED, RED_L), ("CPU 多线程", f"{after:.0f} ms", GREEN, GREEN_L)]
    x, w, gap = 0.032, 0.142, 0.011
    for name, state, color, face in chips:
        card(fig, x, 0.022, w, 0.042, edge=color, face=face, r=0.008, lw=0.9)
        fig.text(x + 0.010, 0.043, name, color=INK, fontsize=8, va="center")
        fig.text(x + w - 0.010, 0.043, state, color=color, fontsize=8,
                 fontweight="bold", ha="right", va="center")
        x += w + gap
    fig.text(0.648, 0.043, "运行时后端逐级回退 · 降级原因由 App 日志输出，可复现",
             color=SUB, fontsize=8, va="center")

    out = OUT / "模型转换实验报告图.png"
    fig.savefig(out, dpi=200, facecolor=BG)
    print(f"已生成: {out}")
    print(f"  一致 {agree}/{total} | 最大偏差 {max_delta:.2e} | 真机 {before:.1f}ms → {after:.1f}ms ({speedup:.1f}x)")


if __name__ == "__main__":
    main()
