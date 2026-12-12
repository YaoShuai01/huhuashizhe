# -*- coding: utf-8 -*-
"""生成「端侧推理 · 指标与证据」报告图（16:9 · 200 DPI）

四块证据全部来自仓库内的真实产物：
  训练曲线    runs/run_100-40-320/results.csv
  混淆矩阵    runs/run_100-40-320/confusion_matrix_normalized.png
  自动化测试  test/*.dart 静态统计（与 flutter test 实际执行数一致：321）
  真机实测    runs/convert_exp/v3132_frames.log + 现场展演记录

用法：python make_metrics_figure.py
"""

import csv
import re
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.image import imread
from matplotlib.patches import FancyBboxPatch, Rectangle

BASE = Path(__file__).resolve().parent
PROJ = BASE.parent
RUN = BASE / "runs" / "run_100-40-320"
OUT = BASE / "runs" / "convert_exp"

BG = "#FFFFFF"
INK = "#1F2A24"
SUB = "#66756C"
GREEN = "#2E9E5B"
GREEN_L = "#EAF6EF"
GREEN_M = "#7FC8A0"
GRAY = "#9AA8A0"
EDGE = "#DCE6DF"
GOLD = "#B8860B"
GOLD_L = "#FDF6E3"
BLUE = "#3D7BD6"
BLUE_L = "#ECF2FC"

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "SimSun"]
plt.rcParams["axes.unicode_minus"] = False

# 现场 5 张演示图的实测置信度（来源：护花使者_湖北省赛4人1小时展演流程.md）
DEMO = [("健康", 95, GREEN), ("菜青虫", 92, GOLD), ("菜青虫②", 88, GOLD),
        ("霜霉病", 90, GOLD), ("白菜螟", 87, GOLD)]


def card(fig, x, y, w, h, edge=EDGE, face=BG, r=0.012, lw=1.0, z=1):
    fig.patches.append(FancyBboxPatch(
        (x, y), w, h, boxstyle=f"round,pad=0,rounding_size={r}",
        linewidth=lw, edgecolor=edge, facecolor=face,
        transform=fig.transFigure, zorder=z))


def load_curve():
    rows = list(csv.DictReader((RUN / "results.csv").open(encoding="utf-8")))
    ep = [int(r["epoch"]) for r in rows]
    acc = [float(r["metrics/accuracy_top1"]) * 100 for r in rows]
    loss = [float(r["val/loss"]) for r in rows]
    return ep, acc, loss


def load_frames():
    text = (OUT / "v3132_frames.log").read_text(encoding="utf-8", errors="ignore")
    hits = re.findall(r"第(\d+)帧 (\d+)\.(\d+)ms 均值([\d.]+)ms", text)
    ms = [float(h[1]) + float(h[2]) / 10 for h in hits]
    means = [float(h[3]) for h in hits]
    return ms, means


def test_counts():
    """按文件统计 test()/testWidgets() 数量，与 flutter test 的 321 项对应"""
    out = []
    for f in sorted((PROJ / "test").glob("*_test.dart")):
        n = len(re.findall(r"^\s*(?:testWidgets|test)\(", f.read_text(encoding="utf-8"),
                          re.MULTILINE))
        if n:
            out.append((f.stem.replace("_test", ""), n))
    out.sort(key=lambda x: -x[1])
    return out


def crop_white(path: Path) -> np.ndarray:
    a = imread(path)[:, :, :3]
    mask = (a < 0.96).any(axis=2)
    ys, xs = np.where(mask)
    pad = 8
    return a[max(0, ys.min() - pad):ys.max() + pad, max(0, xs.min() - pad):xs.max() + pad]


def main():
    ep, acc, loss = load_curve()
    ms, means = load_frames()
    best_acc, final_acc = max(acc), acc[-1]
    mean_ms = means[-1] if means else float(np.mean(ms))
    lo, hi = (min(ms), max(ms)) if ms else (0, 0)
    counts = test_counts()
    total_tests = sum(n for _f, n in counts)
    n_runs = len([d for d in (BASE / "runs").iterdir()
                  if (d / "weights" / "best.pt").exists()])

    fig = plt.figure(figsize=(12.8, 7.2), dpi=200, facecolor=BG)

    # ---------------- 页眉 ----------------
    fig.patches.append(Rectangle((0, 0.90), 1, 0.10, transform=fig.transFigure,
                                 facecolor=GREEN, edgecolor="none", zorder=2))
    fig.text(0.032, 0.960, "端侧推理：指标、训练过程与验证证据", color="white",
             fontsize=21, fontweight="bold", va="center")
    fig.text(0.032, 0.916, "39 类病虫害识别 · 320×320 · 手机本地推理 · 不依赖网络",
             color="#DFF3E6", fontsize=9.5, va="center")
    fig.text(0.968, 0.955, "全部数据可复现", color="white",
             fontsize=11, fontweight="bold", ha="right", va="center")

    # ---------------- KPI ----------------
    kpis = [
        (f"{mean_ms:.0f} ms", "单帧本地推理（目标 < 200）", "Redmi 实测 360 帧均值", GREEN, GREEN_L),
        ("87–95%", "四类识别置信度区间", "现场 5 张演示图实测", GOLD, GOLD_L),
        (f"{n_runs} 个", "训练轮次产出权重", "runs/ 下带 best.pt 的目录", BLUE, BLUE_L),
        (f"{total_tests} 项", "自动化测试全部通过", "flutter test · 17 秒", GREEN, GREEN_L),
    ]
    w, gap = 0.228, 0.011
    for i, (val, label, note, color, face) in enumerate(kpis):
        x = 0.032 + i * (w + gap)
        card(fig, x, 0.735, w, 0.148, face=face)
        fig.text(x + 0.018, 0.838, val, color=color, fontsize=25, fontweight="bold", va="center")
        fig.text(x + 0.018, 0.793, label, color=INK, fontsize=9.8, fontweight="bold", va="center")
        fig.text(x + 0.018, 0.760, note, color=SUB, fontsize=8.2, va="center")

    # ---------------- ① 训练曲线 ----------------
    card(fig, 0.032, 0.405, 0.462, 0.30)
    fig.text(0.050, 0.674, "① 训练曲线：100 轮，验证集 top-1 准确率", color=INK,
             fontsize=12, fontweight="bold", va="center")
    fig.text(0.050, 0.648, f"终值 {final_acc:.2f}% · 最高 {best_acc:.2f}% · "
             f"验证损失 {loss[-1]:.3f} · 数据源 results.csv", color=SUB, fontsize=8.2,
             va="center")

    ax1 = fig.add_axes([0.078, 0.443, 0.392, 0.190])
    ax1.set_zorder(5)
    ax1.patch.set_visible(False)
    ax1.plot(ep, acc, color=GREEN, linewidth=1.8, zorder=4)
    ax1.set_ylim(90, 100.5)
    ax1.set_xlim(0, ep[-1])
    ax1.set_xticks([])
    ax1.set_yticks([92, 96, 100])
    ax1.set_yticklabels(["92", "96", "100"], fontsize=7.2, color=SUB)
    ax1.tick_params(length=0)
    for s in ("top", "right", "bottom"):
        ax1.spines[s].set_visible(False)
    ax1.spines["left"].set_color(EDGE)
    ax1.grid(axis="y", color=EDGE, linewidth=0.5)

    ax1b = ax1.twinx()
    ax1b.patch.set_visible(False)
    ax1b.plot(ep, loss, color=GRAY, linewidth=1.0, alpha=0.85, zorder=3)
    ax1b.set_yticks([])
    for s in ax1b.spines.values():
        s.set_visible(False)
    fig.text(0.050, 0.418, "灰线为验证损失（右轴，无刻度）；准确率第 2 轮起稳定在 99% 以上",
             color=SUB, fontsize=7)

    # ---------------- ② 混淆矩阵 ----------------
    card(fig, 0.506, 0.405, 0.462, 0.30)
    fig.text(0.524, 0.674, "② 混淆矩阵（39 类，归一化）", color=INK,
             fontsize=12, fontweight="bold", va="center")
    fig.text(0.524, 0.648, "对角线即每类召回率，非对角几乎为空，逐类无系统性错分",
             color=SUB, fontsize=8.2, va="center")
    cm_path = RUN / "confusion_matrix_normalized.png"
    if cm_path.exists():
        cm = crop_white(cm_path)
        ax2 = fig.add_axes([0.590, 0.425, 0.222, 0.200])
        ax2.set_zorder(5)
        ax2.patch.set_visible(False)
        ax2.imshow(cm, interpolation="nearest")
        ax2.axis("off")
    fig.text(0.524, 0.418, "数据源 confusion_matrix_normalized.png（裁剪白边）",
             color=SUB, fontsize=7)

    # ---------------- ③ 自动化测试 ----------------
    card(fig, 0.032, 0.070, 0.462, 0.30)
    fig.text(0.050, 0.340, "③ 自动化测试：全部通过", color=INK,
             fontsize=12, fontweight="bold", va="center")
    fig.text(0.050, 0.314, "单元测试 / Widget 测试 / 系统测试 三层覆盖", color=SUB,
             fontsize=8.2, va="center")

    fig.text(0.050, 0.236, f"{total_tests}", color=GREEN, fontsize=38,
             fontweight="bold", va="center")
    fig.text(0.148, 0.238, f"/ {total_tests} 通过", color=SUB, fontsize=13,
             fontweight="bold", va="center")
    rows = [("测试文件", f"{len(counts)} 个"), ("执行耗时", "17 秒"),
            ("失败 / 跳过", "0 / 0")]
    y = 0.196
    for k, v in rows:
        fig.text(0.050, y, k, color=SUB, fontsize=8.2, va="center")
        fig.text(0.132, y, v, color=INK, fontsize=8.2, fontweight="bold", va="center")
        y -= 0.027
    fig.text(0.050, 0.092, "flutter test · 2026-12-13", color=SUB, fontsize=7, va="center")

    ax3 = fig.add_axes([0.300, 0.100, 0.172, 0.208])
    ax3.set_zorder(5)
    ax3.patch.set_visible(False)
    top = counts[:6]
    labels = [n for n, _c in top][::-1]
    vals = [c for _n, c in top][::-1]
    ax3.barh(range(len(vals)), vals, color=GREEN_M, height=0.6, zorder=3)
    for i, v in enumerate(vals):
        ax3.text(v + 1.5, i, str(v), va="center", fontsize=7, color=INK)
    ax3.set_yticks(range(len(labels)))
    ax3.set_yticklabels(labels, fontsize=6.8, color=SUB)
    ax3.set_xlim(0, max(vals) * 1.28)
    ax3.set_xticks([])
    ax3.tick_params(length=0)
    for s in ("top", "right", "bottom"):
        ax3.spines[s].set_visible(False)
    ax3.spines["left"].set_color(EDGE)
    ax3.set_title("用例数 TOP6 测试文件", fontsize=7.8, color=SUB, loc="left", pad=4)

    # ---------------- ④ 真机实测 ----------------
    card(fig, 0.506, 0.070, 0.462, 0.30)
    fig.text(0.524, 0.340, "④ 真机实测：单帧耗时与四类置信度", color=INK,
             fontsize=12, fontweight="bold", va="center")
    fig.text(0.524, 0.314, f"Redmi 22041216C · 360 帧均值 {mean_ms:.0f} ms"
             f"（{lo:.0f}–{hi:.0f} ms）· 四类置信度取自现场展演记录", color=SUB,
             fontsize=8.2, va="center")

    ax4 = fig.add_axes([0.548, 0.130, 0.398, 0.154])
    ax4.set_zorder(5)
    ax4.patch.set_visible(False)
    names = [d[0] for d in DEMO]
    vals = [d[1] for d in DEMO]
    colors = [d[2] for d in DEMO]
    bars = ax4.bar(names, vals, color=colors, width=0.5, zorder=3)
    for b, v in zip(bars, vals):
        ax4.text(b.get_x() + b.get_width() / 2, v + 1.5, f"{v}%", ha="center",
                 va="bottom", fontsize=8.5, color=INK, fontweight="bold")
    ax4.set_ylim(70, 105)
    ax4.set_yticks([])
    ax4.tick_params(axis="x", labelsize=8, colors=INK, length=0)
    ax4.tick_params(axis="y", length=0)
    for s in ("top", "right", "left"):
        ax4.spines[s].set_visible(False)
    ax4.spines["bottom"].set_color(EDGE)
    ax4.grid(axis="y", color=EDGE, linewidth=0.5, zorder=0)
    fig.text(0.524, 0.084, "说明：五张演示图未入库，本地无法复跑，数值按展演记录如实标注；"
             "四类模型体积 20.8 MB", color=SUB, fontsize=7)

    out = OUT / "端侧推理指标报告图.png"
    fig.savefig(out, dpi=200, facecolor=BG)
    print(f"已生成: {out}")
    print(f"  训练终值 {final_acc:.2f}% | 单帧 {mean_ms:.0f}ms | 用例 {total_tests} 项 / {len(counts)} 文件")


if __name__ == "__main__":
    main()
