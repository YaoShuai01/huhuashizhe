# -*- coding: utf-8 -*-
"""生成「病虫识别」章节封面（16:9 · 200 DPI）

用法：python make_cover_figure.py
"""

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
GREEN_D = "#1B6B3D"
GREEN_L = "#EAF6EF"
EDGE = "#DCE6DF"
GOLD = "#C9A227"

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "SimSun"]
plt.rcParams["axes.unicode_minus"] = False

SECTIONS = [
    ("01", "任务分析", "图传分辨率 · 数据分布 · 端侧算力，三大约束"),
    ("02", "数据闭环", "识别入库 → 低置信拦截 → 样本回流 → 再训练"),
    ("03", "训练与验证", "100 轮曲线 · 39 类混淆矩阵 · 321 项自动化测试"),
    ("04", "模型转换", "PyTorch → ONNX → TFLite，5 图 5/5 一致"),
    ("05", "端侧推理", "输出归一化 · 请求 ID 异常回包"),
    ("06", "性能预算", "60 fps 界面与 104 ms 推理解耦"),
    ("07", "成果闭环", "精度 72.90% → 99.08%，作业全链路可追溯"),
]

KPIS = [("39 类", "病虫害"), ("99.90%", "验证集准确率"), ("104 ms", "单帧推理"),
        ("5/5", "转换一致性")]


def main():
    fig = plt.figure(figsize=(12.8, 7.2), dpi=200, facecolor=BG)

    # 左侧深绿面板
    fig.patches.append(Rectangle((0, 0), 0.40, 1.0, transform=fig.transFigure,
                                 facecolor=GREEN_D, edgecolor="none", zorder=1))
    fig.patches.append(Rectangle((0.40, 0), 0.006, 1.0, transform=fig.transFigure,
                                 facecolor=GREEN, edgecolor="none", zorder=2))

    fig.text(0.058, 0.885, "二、技能链路", color="#9BD3B0", fontsize=12,
             fontweight="bold", va="center")
    fig.text(0.058, 0.818, "病虫识别", color="white", fontsize=40,
             fontweight="bold", va="center")
    fig.text(0.058, 0.726, "端侧识别链路", color="white", fontsize=40,
             fontweight="bold", va="center")
    fig.text(0.058, 0.676, "EdgeVision Pipeline", color="#9BD3B0", fontsize=12,
             va="center")

    fig.patches.append(Rectangle((0.058, 0.650), 0.08, 0.0035,
                                 transform=fig.transFigure, facecolor=GOLD,
                                 edgecolor="none", zorder=3))

    fig.text(0.058, 0.575, "从一张田间图，", color="#D8EEDF", fontsize=13, va="center")
    fig.text(0.058, 0.530, "到可验证、可部署、", color="#D8EEDF", fontsize=13, va="center")
    fig.text(0.058, 0.485, "可迭代的本地识别能力", color="#D8EEDF", fontsize=13, va="center")

    for i, (val, label) in enumerate(KPIS):
        y = 0.245 - (i // 2) * 0.095
        x = 0.058 + (i % 2) * 0.175
        fig.text(x, y, val, color="white", fontsize=17, fontweight="bold", va="center")
        fig.text(x, y - 0.032, label, color="#9BD3B0", fontsize=8, va="center")

    fig.text(0.058, 0.062, "云端田哨 · 神经网络算法工程师", color="#7FB894",
             fontsize=9, va="center")

    # 右侧目录
    fig.text(0.452, 0.880, "本章内容", color=SUB, fontsize=10, fontweight="bold",
             va="center")
    y = 0.800
    for num, title, desc in SECTIONS:
        fig.text(0.452, y, num, color=GREEN, fontsize=13, fontweight="bold", va="center")
        fig.text(0.500, y, title, color=INK, fontsize=13, fontweight="bold", va="center")
        fig.text(0.500, y - 0.030, desc, color=SUB, fontsize=8.6, va="center")
        fig.patches.append(Rectangle((0.452, y - 0.055), 0.490, 0.0012,
                                     transform=fig.transFigure, facecolor=EDGE,
                                     edgecolor="none", zorder=3))
        y -= 0.098

    out = OUT / "章节封面_病虫识别.png"
    fig.savefig(out, dpi=200, facecolor=BG)
    print(f"已生成: {out}")


if __name__ == "__main__":
    main()
