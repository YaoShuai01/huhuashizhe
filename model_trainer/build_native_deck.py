# -*- coding: utf-8 -*-
"""构建「病虫识别」原生可编辑 PPT（前 3 页：封面 / 三大约束 / 训练与验证）

用法：python build_native_deck.py --part 1
"""

import argparse
import csv
import math
import re
from pathlib import Path

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import (XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION,
                             XL_TICK_MARK)
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt

import deck_kit as K
from deck_kit import (BLUE, BLUE_L, EDGE, GOLD, GOLD_L, GREEN, GREEN_D, GREEN_L,
                      GREEN_M, INK, PALE, RED, RED_L, SUB, WHITE, badge, card_title,
                      kpi, line, page, rect, shape_text, text)

BASE = Path(__file__).resolve().parent
RUN = BASE / "runs" / "run_100-40-320"
OUT = BASE / "runs" / "convert_exp"
ACC = BASE / "experiment_out" / "acc_data.json"
DEST = BASE.parent / "云端田哨_病虫识别_原生版.pptx"

H = 1.0
FOV = 60.0
W_PX = 640
SPOT_MM = 3.0
ground_w = 2 * H * math.tan(math.radians(FOV / 2))
mm_per_px = ground_w * 1000 / W_PX
spot_px = SPOT_MM / mm_per_px
spot_px_320 = spot_px * 320 / W_PX


def chart_style(chart, font_size=8, legend=False):
    chart.has_legend = legend
    if legend:
        chart.legend.position = XL_LEGEND_POSITION.BOTTOM
        chart.legend.include_in_layout = False
        chart.legend.font.size = Pt(font_size)
        chart.legend.font.name = K.FONT
    chart.font.size = Pt(font_size)
    chart.font.name = K.FONT
    chart.font.color.rgb = SUB


# ---------------------------------------------------------------- 封面
def slide_cover(prs):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    sh = slide.shapes
    rect(sh, 0, 0, 5.35, 7.5, fill=GREEN_D, line=None, shape=MSO_SHAPE.RECTANGLE)
    rect(sh, 5.35, 0, 0.06, 7.5, fill=GREEN, line=None, shape=MSO_SHAPE.RECTANGLE)

    text(sh, 0.70, 0.95, 4.2, 0.30, "二、技能链路", size=12, bold=True, color=GREEN_M)
    text(sh, 0.70, 1.42, 4.6, 0.72, "病虫识别", size=38, bold=True, color=WHITE)
    text(sh, 0.70, 2.12, 4.6, 0.72, "端侧识别链路", size=38, bold=True, color=WHITE)
    text(sh, 0.70, 2.86, 4.2, 0.28, "EdgeVision Pipeline", size=11, color=GREEN_M)
    rect(sh, 0.72, 3.22, 0.95, 0.035, fill=GOLD, line=None, shape=MSO_SHAPE.RECTANGLE)

    text(sh, 0.70, 3.62, 4.3, 1.10,
         ["从一张田间图，", "到可验证、可部署、", "可迭代的本地识别能力"],
         size=12.5, color=PALE, line_spacing=1.55)

    for i, (val, label) in enumerate([("39 类", "病虫害识别"), ("99.90%", "验证集准确率"),
                                      ("104 ms", "单帧本地推理"), ("5/5", "转换一致性")]):
        x = 0.70 + (i % 2) * 2.05
        y = 4.95 + (i // 2) * 0.72
        text(sh, x, y, 1.9, 0.36, val, size=17, bold=True, color=WHITE)
        text(sh, x, y + 0.34, 1.9, 0.22, label, size=8, color=GREEN_M)

    text(sh, 0.70, 6.92, 4.2, 0.24, "云端田哨 · 神经网络算法工程师", size=8.5, color=GREEN_M)

    text(sh, 5.95, 0.95, 4.0, 0.28, "本章内容", size=10, bold=True, color=SUB)
    items = [
        ("01", "任务分析", "图传分辨率 · 数据分布 · 端侧算力，三大约束"),
        ("02", "数据闭环", "识别入库 → 低置信拦截 → 样本回流 → 再训练"),
        ("03", "训练与验证", "100 轮曲线 · 39 类混淆矩阵 · 321 项自动化测试"),
        ("04", "模型转换", "PyTorch → ONNX → TFLite，5 图 5/5 一致"),
        ("05", "端侧推理", "输出归一化 · 请求 ID 异常回包"),
        ("06", "性能预算", "60 fps 界面与 104 ms 推理解耦"),
        ("07", "成果闭环", "精度 72.90% → 99.08%，作业全链路可追溯"),
    ]
    y = 1.48
    for num, title, desc in items:
        text(sh, 5.95, y, 0.55, 0.28, num, size=12, bold=True, color=GREEN)
        text(sh, 6.55, y - 0.02, 3.2, 0.30, title, size=12, bold=True, color=INK)
        text(sh, 6.55, y + 0.30, 6.0, 0.24, desc, size=8.5, color=SUB)
        line(sh, 5.95, y + 0.60, 12.65, y + 0.60, color=EDGE, lw=0.75)
        y += 0.78
    return slide


# ---------------------------------------------------------------- 三大约束
def slide_constraints(prs, no):
    slide = page(prs, "识别链路要同时解决三件事",
                 "从“看得清”到“跑得动、离线可用”：图传分辨率、数据分布、端侧算力", page_no=no)
    sh = slide.shapes
    xs = [0.45, 4.62, 8.79]
    for x, num, title, sub, color in [
        (xs[0], 1, "无人机图传约束", "640×480 · 航高 1 m · 水平视场 60°", GREEN),
        (xs[1], 2, "分布错位", "清晰公开数据集 vs 真实图传退化画面", GOLD),
        (xs[2], 3, "端侧约束", "装得下、加载不失败、不卡主线程、离线", BLUE),
    ]:
        rect(sh, x, 1.72, 3.86, 3.56, fill=WHITE, line=EDGE, radius=0.04)
        card_title(sh, x + 0.22, 1.92, num, title, None, color)
        text(sh, x + 0.22, 2.28, 3.4, 0.24, sub, size=8.5, color=SUB)

    # ① 几何 + 公式
    x = xs[0]
    tri = sh.add_shape(MSO_SHAPE.ISOSCELES_TRIANGLE, Inches(x + 0.48), Inches(2.62),
                       Inches(2.90), Inches(1.02))
    tri.fill.solid()
    tri.fill.fore_color.rgb = GREEN_L
    tri.line.color.rgb = GREEN
    tri.line.width = Pt(1.0)
    line(sh, x + 0.12, 3.64, x + 3.74, 3.64, color=INK, lw=1.25)
    line(sh, x + 1.93, 2.64, x + 1.93, 3.62, color=SUB, lw=0.9, arrow=True)
    text(sh, x + 2.00, 3.02, 0.7, 0.22, "1.0 m", size=7.5, color=SUB)
    text(sh, x + 1.72, 2.60, 0.55, 0.22, "60°", size=7.5, color=GREEN,
         align=PP_ALIGN.CENTER)
    text(sh, x + 1.45, 3.68, 1.0, 0.22, "1.15 m", size=7.5, color=GREEN,
         align=PP_ALIGN.CENTER)

    text(sh, x + 0.22, 3.96, 3.5, 0.24,
         f"2 × 1.0 × tan30° ÷ 640 = {mm_per_px:.2f} mm / px", size=8.6, color=INK)
    text(sh, x + 0.22, 4.26, 1.60, 0.26, "3 mm ÷ 1.80 mm/px =", size=8.8, color=SUB)
    text(sh, x + 1.86, 4.20, 1.60, 0.36, f"{spot_px:.2f} px", size=16, bold=True, color=RED)
    text(sh, x + 0.22, 4.66, 3.4, 0.24, f"再缩到模型输入 320 侧，只剩 {spot_px_320:.2f} px",
         size=8.6, bold=True, color=RED)
    text(sh, x + 0.22, 4.94, 3.4, 0.22, "结论：小目标在输入端已接近不可分", size=8, color=SUB)

    # ② 三条条形
    x = xs[1]
    bars = [("清晰集", 99.66, GREEN, "同一模型"),
            ("图传集", 72.90, RED, "仅清晰训练"),
            ("混训后", 99.08, GREEN, "降质增广")]
    y = 2.74
    for label, val, color, note in bars:
        text(sh, x + 0.22, y, 0.72, 0.24, label, size=8.8, color=INK)
        rect(sh, x + 0.95, y + 0.02, val / 100 * 1.75, 0.20, fill=color, line=None,
             radius=0.25)
        text(sh, x + 2.76, y - 0.01, 0.92, 0.26, f"{val:.2f}%", size=9, bold=True,
             color=color, align=PP_ALIGN.RIGHT)
        text(sh, x + 0.95, y + 0.24, 1.8, 0.20, note, size=7, color=SUB)
        y += 0.66

    text(sh, x + 0.22, 4.62, 2.4, 0.40, "−26.76 pp", size=19, bold=True, color=RED)
    text(sh, x + 0.22, 4.98, 3.2, 0.22, "仅换输入质量，精度断崖；降质增广后回到 99.08%",
         size=8, color=SUB)

    # ③ 端侧
    x = xs[2]
    rows = [("20.96 MB", "float32 单模型，APK 直装", GREEN),
            ("104 ms", "单帧推理，跑在后台 isolate", GREEN),
            ("0 依赖", "离线推理，不连网也能识别", BLUE)]
    y = 2.76
    for val, note, color in rows:
        text(sh, x + 0.22, y, 2.4, 0.34, val, size=15, bold=True, color=color)
        text(sh, x + 0.22, y + 0.32, 3.2, 0.22, note, size=8, color=SUB)
        y += 0.62

    rect(sh, x + 0.22, 4.66, 3.42, 0.56, fill=RED_L, line=RED, radius=0.06, lw=0.9)
    text(sh, x + 0.36, 4.73, 3.1, 0.22, "踩过的坑：fp16 装得下但加载不了", size=8,
         bold=True, color=RED)
    text(sh, x + 0.36, 4.95, 3.1, 0.22, "输入张量为 float16，CPU 卷积内核拒载", size=7.6,
         color=SUB)

    # 底部横幅
    rect(sh, 0.45, 5.46, 12.43, 0.94, fill=GREEN_D, line=None, radius=0.05)
    text(sh, 0.70, 5.60, 7.6, 0.30, "APP 模型测试：随拍随识别", size=13.5, bold=True,
         color=WHITE)
    text(sh, 0.70, 5.96, 7.4, 0.24, "不依赖网络，结果与数据留在本机；图传低清退化另按成像链路实验单独验证",
         size=8.5, color=PALE)
    for i, (val, note) in enumerate([("4 类", "病虫害识别"), ("104 ms", "单帧本地推理"),
                                     ("39 类", "扩展模型可选")]):
        cx = 8.55 + i * 1.48
        rect(sh, cx, 5.60, 1.36, 0.66, fill=RGBColor(0x2A, 0x8F, 0x55), line=GREEN,
             radius=0.08, lw=1.0)
        text(sh, cx, 5.65, 1.36, 0.30, val, size=12.5, bold=True, color=WHITE,
             align=PP_ALIGN.CENTER)
        text(sh, cx, 5.94, 1.36, 0.22, note, size=7, color=PALE, align=PP_ALIGN.CENTER)
    return slide


# ---------------------------------------------------------------- 训练与验证
def slide_metrics(prs, no):
    slide = page(prs, "训练与验证：曲线、混淆矩阵、自动化测试",
                 "100 轮训练 · 39 类 · 8300 张验证图 · flutter test 321 项全部通过",
                 page_no=no)
    sh = slide.shapes

    # KPI 行
    kpis = [("104 ms", "单帧本地推理（目标 < 200）", "Redmi 实测 360 帧均值", GREEN, GREEN_L),
            ("87–95%", "四类识别置信度区间", "现场 5 张演示图实测", GOLD, GOLD_L),
            ("13 个", "训练轮次产出权重", "runs/ 下带 best.pt", BLUE, BLUE_L),
            ("321 项", "自动化测试全部通过", "21 个文件 · 17 秒", GREEN, GREEN_L)]
    for i, (val, label, note, color, face) in enumerate(kpis):
        kpi(sh, 0.45 + i * 3.09, 1.68, 2.94, 1.02, val, label, note, color, face)

    # 左：训练曲线（原生折线图）
    rect(sh, 0.45, 2.88, 7.35, 3.72, fill=WHITE, line=EDGE, radius=0.03)
    text(sh, 0.68, 3.02, 6.0, 0.26, "① 训练曲线：验证集 top-1 准确率", size=11.5,
         bold=True, color=INK)
    text(sh, 0.68, 3.30, 6.6, 0.22, "终值 99.90% · 最高 99.90% · 验证损失 0.005 · 数据源 results.csv",
         size=8, color=SUB)

    rows = list(csv.DictReader((RUN / "results.csv").open(encoding="utf-8")))
    cd = CategoryChartData()
    cd.categories = [r["epoch"] for r in rows]
    cd.add_series("top-1 准确率", [float(r["metrics/accuracy_top1"]) * 100 for r in rows])
    gf = sh.add_chart(XL_CHART_TYPE.LINE, Inches(0.60), Inches(3.56),
                      Inches(7.05), Inches(2.86), cd)
    ch = gf.chart
    ch.has_title = False
    chart_style(ch)
    ser = ch.plots[0].series[0]
    ser.format.line.color.rgb = GREEN
    ser.format.line.width = Pt(1.9)
    ser.smooth = False
    va = ch.value_axis
    va.minimum_scale = 90
    va.maximum_scale = 100
    va.has_major_gridlines = True
    va.major_gridlines.format.line.color.rgb = EDGE
    va.major_gridlines.format.line.width = Pt(0.5)
    va.tick_labels.font.size = Pt(7)
    va.format.line.color.rgb = EDGE
    ca = ch.category_axis
    ca.visible = False          # 100 个 epoch 标签太密，轴整体隐藏
    text(sh, 6.10, 6.16, 1.5, 0.20, "1 → 100 轮", size=7, color=SUB,
         align=PP_ALIGN.RIGHT)

    # 右：自动化测试
    rect(sh, 7.98, 2.88, 4.90, 1.78, fill=WHITE, line=EDGE, radius=0.03)
    text(sh, 8.20, 3.02, 4.4, 0.26, "② 自动化测试：全部通过", size=11.5, bold=True, color=INK)
    text(sh, 8.20, 3.50, 1.55, 0.62, "321", size=32, bold=True, color=GREEN)
    text(sh, 9.58, 3.70, 1.5, 0.30, "/ 321 通过", size=12, bold=True, color=SUB)
    text(sh, 11.05, 3.46, 1.7, 0.24, "21 个测试文件", size=8, color=SUB)
    text(sh, 11.05, 3.72, 1.7, 0.24, "执行 17 秒", size=8, color=SUB)
    text(sh, 11.05, 3.98, 1.7, 0.24, "失败 / 跳过 0 / 0", size=8, color=SUB)
    text(sh, 8.20, 4.24, 4.4, 0.22, "单元测试 / Widget 测试 / 系统测试 三层覆盖", size=8,
         color=SUB)

    # 右下：用例分布（原生条形图）
    rect(sh, 7.98, 4.80, 4.90, 1.80, fill=WHITE, line=EDGE, radius=0.03)
    text(sh, 8.20, 4.92, 3.6, 0.22, "③ 用例数 TOP5 测试文件", size=8.5, color=SUB)
    counts = []
    for f in sorted((BASE.parent / "test").glob("*_test.dart")):
        n = len(re.findall(r"^\s*(?:testWidgets|test)\(",
                           f.read_text(encoding="utf-8"), re.MULTILINE))
        if n:
            counts.append((f.stem.replace("_test", ""), n))
    counts.sort(key=lambda x: -x[1])
    top = counts[:5]
    cd2 = CategoryChartData()
    cd2.categories = [n for n, _ in top][::-1]
    cd2.add_series("用例数", [c for _, c in top][::-1])
    gf2 = sh.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, Inches(8.10), Inches(5.12),
                       Inches(4.66), Inches(1.40), cd2)
    ch2 = gf2.chart
    ch2.has_title = False
    chart_style(ch2, font_size=7)
    ch2.plots[0].gap_width = 50
    s2 = ch2.plots[0].series[0]
    s2.format.fill.solid()
    s2.format.fill.fore_color.rgb = GREEN_M
    s2.has_data_labels = True
    s2.data_labels.show_value = True
    s2.data_labels.font.size = Pt(7)
    s2.data_labels.font.color.rgb = INK
    ch2.value_axis.visible = False
    ch2.value_axis.has_major_gridlines = False
    ch2.category_axis.tick_labels.font.size = Pt(7)
    ch2.category_axis.format.line.color.rgb = EDGE
    return slide


# ---------------------------------------------------------------- 数据闭环
def slide_loop(prs, no):
    slide = page(prs, "数据闭环：从一次识别到下一版模型",
                 "识别入库 → 低置信拦截 → 样本回流 → 再训练，全部在 App 与训练工具内闭环",
                 page_no=no)
    sh = slide.shapes

    steps = [
        ("识别结果", ["类别 · 置信度 · 耗时", "识别即入库，原图加密存 .ys"], GREEN, GREEN_L),
        ("低置信拦截", ["阈值 0.5", "低于阈值不入库，避免误判污染记录"], GOLD, GOLD_L),
        ("样本回流", ["127,404 训练 / 8,300 验证", "39 类，含 480p 降质增广"], BLUE, BLUE_L),
        ("再训练", ["13 轮次产出权重", "A/B 对照验证后再发版"], GREEN, GREEN_L),
    ]
    w, gap, y0, h = 2.95, 0.20, 1.72, 1.92
    for i, (title, lines, color, face) in enumerate(steps):
        x = 0.45 + i * (w + gap)
        rect(sh, x, y0, w, h, fill=face, line=color, radius=0.05, lw=1.1)
        badge(sh, x + 0.22, y0 + 0.20, i + 1, color)
        text(sh, x + 0.56, y0 + 0.22, 2.0, 0.26, title, size=11, bold=True, color=INK)
        text(sh, x + 0.22, y0 + 0.72, w - 0.42, 0.24, lines[0], size=8.8, color=INK)
        text(sh, x + 0.22, y0 + 1.02, w - 0.42, 0.60, lines[1], size=8, color=SUB,
             line_spacing=1.25)
        if i < 3:
            arrow = sh.add_shape(MSO_SHAPE.RIGHT_ARROW, Inches(x + w + 0.03),
                                 Inches(y0 + h / 2 - 0.07), Inches(0.14), Inches(0.14))
            arrow.fill.solid()
            arrow.fill.fore_color.rgb = color
            arrow.line.fill.background()

    # 回流箭头：从第 4 步底部绕回第 1 步
    y_ret = 3.82
    x_from = 0.45 + 3 * (w + gap) + w / 2      # 第 4 张卡片中心
    x_to = 0.45 + w / 2                        # 第 1 张卡片中心
    line(sh, x_from, y0 + h, x_from, y_ret, color=GREEN_M, lw=1.6)
    line(sh, x_from, y_ret, x_to, y_ret, color=GREEN_M, lw=1.6, arrow=True)
    line(sh, x_to, y_ret, x_to, y0 + h, color=GREEN_M, lw=1.6)
    text(sh, x_to + 0.30, y_ret + 0.06, 8.0, 0.22, "错例与现场画面持续回流，下一轮训练直接使用",
         size=8.4, bold=True, color=GREEN_D)

    # 左下
    rect(sh, 0.45, 4.18, 6.05, 2.34, fill=WHITE, line=EDGE, radius=0.03)
    text(sh, 0.68, 4.32, 5.4, 0.26, "数据闭环：用真实分布校正训练分布", size=11.5, bold=True,
         color=INK)
    text(sh, 0.68, 4.60, 5.5, 0.22, "清晰训练集与图传后的分布不一致，靠降质增广补齐", size=8,
         color=SUB)
    text(sh, 0.68, 4.94, 1.9, 0.42, "72.90%", size=21, bold=True, color=RED)
    text(sh, 0.68, 5.34, 1.9, 0.22, "仅清晰数据训练", size=7.5, color=SUB)
    arrow2 = sh.add_shape(MSO_SHAPE.RIGHT_ARROW, Inches(2.20), Inches(5.04),
                          Inches(0.55), Inches(0.18))
    arrow2.fill.solid()
    arrow2.fill.fore_color.rgb = SUB
    arrow2.line.fill.background()
    text(sh, 2.90, 4.94, 1.9, 0.42, "99.08%", size=21, bold=True, color=GREEN)
    text(sh, 2.90, 5.34, 2.0, 0.22, "降质混训后", size=7.5, color=SUB)
    text(sh, 4.70, 4.98, 1.7, 0.34, "+26.18 pp", size=13, bold=True, color=GOLD)
    text(sh, 4.70, 5.30, 1.8, 0.22, "480p 降质验证集", size=7.5, color=SUB)
    text(sh, 0.68, 5.66, 5.5, 0.22, "增广手段：σ=1.5 高斯噪声 · JPEG q=40 · 0.5 倍下采样",
         size=8, color=INK)
    text(sh, 0.68, 5.94, 5.5, 0.22, "干净集两组几乎持平（99.66% / 99.48%），提升来自数据而非网络",
         size=8, color=SUB)
    text(sh, 0.68, 6.20, 5.5, 0.22, "数据源 experiment_out/acc_data.json · 8,300 张全量验证",
         size=7, color=SUB)

    # 右下
    rect(sh, 6.68, 4.18, 6.20, 2.34, fill=WHITE, line=EDGE, radius=0.03)
    text(sh, 6.90, 4.32, 5.6, 0.26, "跨模块联动：识别结果不止用于展示", size=11.5, bold=True,
         color=INK)
    text(sh, 6.90, 4.60, 5.6, 0.22, "同一条记录驱动处方、喷洒与归档，形成可追溯的作业链", size=8,
         color=SUB)
    mods = [("识别", "问题类别"), ("处方", "用药建议"), ("喷洒", "变量作业"), ("归档", "工单记录")]
    bw, bgap = 1.28, 0.20
    for i, (name, note) in enumerate(mods):
        x = 6.90 + i * (bw + bgap)
        rect(sh, x, 4.98, bw, 0.84, fill=GREEN_L, line=GREEN, radius=0.07)
        text(sh, x, 5.10, bw, 0.28, name, size=9.5, bold=True, color=INK,
             align=PP_ALIGN.CENTER)
        text(sh, x, 5.40, bw, 0.22, note, size=7, color=SUB, align=PP_ALIGN.CENTER)
        if i < 3:
            ar = sh.add_shape(MSO_SHAPE.RIGHT_ARROW, Inches(x + bw + 0.03),
                              Inches(5.33), Inches(0.14), Inches(0.14))
            ar.fill.solid()
            ar.fill.fore_color.rgb = GREEN
            ar.line.fill.background()
    text(sh, 6.90, 6.02, 5.7, 0.22, "识别记录同时写入数据管理，可按地块、时间回溯，作为复核与再训练依据",
         size=8, color=SUB)
    text(sh, 6.90, 6.26, 5.7, 0.22, "低置信样本默认拦在入库之外，需要留存时把阈值调低即可",
         size=8, color=SUB)
    return slide


# ---------------------------------------------------------------- 模型转换
def slide_convert(prs, no):
    slide = page(prs, "模型转换：一条链路，四段产物",
                 "PyTorch → ONNX → TFLite → 运行时；同一输入张量喂三条链路，逐图比对",
                 page_no=no)
    sh = slide.shapes

    stages = [("PyTorch", "best.pt", "10.63 MB"), ("ONNX", "best.onnx", "20.96 MB"),
              ("TFLite", "best_float32", "20.96 MB"), ("运行时", "GPU/NNAPI/CPU", "104 ms")]
    for i, (name, sub, val) in enumerate(stages):
        x = 0.45 + i * 3.16
        ch = sh.add_shape(MSO_SHAPE.CHEVRON if i else MSO_SHAPE.PENTAGON,
                          Inches(x), Inches(1.72), Inches(3.10), Inches(0.96))
        ch.fill.solid()
        ch.fill.fore_color.rgb = GREEN_L if i < 3 else GOLD_L
        ch.line.color.rgb = GREEN if i < 3 else GOLD
        ch.line.width = Pt(1.0)
        text(sh, x + 0.42, 1.84, 2.4, 0.28, name, size=11.5, bold=True, color=INK)
        text(sh, x + 0.42, 2.14, 2.4, 0.22, sub, size=8, color=SUB)
        text(sh, x + 2.10, 2.14, 0.90, 0.22, val, size=8.5, bold=True,
             color=GREEN if i < 3 else GOLD, align=PP_ALIGN.RIGHT)

    # 一致性结论
    rect(sh, 0.45, 2.92, 4.55, 1.62, fill=GREEN_L, line=GREEN, radius=0.04, lw=1.1)
    text(sh, 0.68, 3.04, 3.9, 0.30, "5 / 5 一致", size=24, bold=True, color=GREEN)
    text(sh, 0.68, 3.46, 3.9, 0.22, "5 张验证图，三条链路 top-1 完全相同", size=8.5, color=INK)
    text(sh, 0.68, 3.74, 3.9, 0.22, "39 维概率向量最大偏差 2.9e-16（浮点噪声量级）", size=8.5,
         color=SUB)
    text(sh, 0.68, 4.02, 3.9, 0.22, "预处理与 App 端一致：整帧缩放 320 · RGB · ÷255", size=8,
         color=SUB)

    # 一致性表（原生表格）
    tbl_shape = sh.add_table(6, 5, Inches(0.45), Inches(4.86),
                             Inches(6.10), Inches(1.60))
    tbl = tbl_shape.table
    for i, wd in enumerate((0.55, 2.30, 1.05, 1.05, 1.15)):
        tbl.columns[i].width = Inches(wd)
    for r in tbl.rows:
        r.height = Inches(0.26)
    heads = ["#", "真实类别", "PyTorch", "ONNX", "TFLite"]
    data = [("1", "Apple · Apple_scab", "√", "√", "√"),
            ("2", "Corn · healthy", "√", "√", "√"),
            ("3", "Pepper · Bacterial_spot", "√", "√", "√"),
            ("4", "Strawberry · Leaf_scorch", "√", "√", "√"),
            ("5", "Tomato · Yellow_Leaf_Curl", "√", "√", "√")]
    for c, h in enumerate(heads):
        cell = tbl.cell(0, c)
        cell.text = ""
        cell.fill.solid()
        cell.fill.fore_color.rgb = GREEN_L
        p = cell.text_frame.paragraphs[0]
        r = p.add_run()
        r.text = h
        r.font.size = Pt(8)
        r.font.bold = True
        r.font.color.rgb = SUB
        r.font.name = K.FONT
        cell.margin_left = Inches(0.08)
        cell.margin_top = Inches(0.02)
        cell.margin_bottom = Inches(0.02)
    for ri, row in enumerate(data, 1):
        for c, val in enumerate(row):
            cell = tbl.cell(ri, c)
            cell.text = ""
            cell.fill.solid()
            cell.fill.fore_color.rgb = WHITE
            p = cell.text_frame.paragraphs[0]
            r = p.add_run()
            r.text = val
            r.font.size = Pt(8)
            r.font.color.rgb = GREEN if val == "√" else INK
            r.font.bold = val == "√"
            r.font.name = K.FONT
            cell.margin_left = Inches(0.08)
            cell.margin_top = Inches(0.01)
            cell.margin_bottom = Inches(0.01)

    # 右侧：后端回退
    rect(sh, 6.90, 2.92, 5.98, 3.64, fill=WHITE, line=EDGE, radius=0.03)
    text(sh, 7.12, 3.06, 5.4, 0.26, "运行时后端：逐级回退，原因全部打日志", size=11.5,
         bold=True, color=INK)
    text(sh, 7.12, 3.36, 5.6, 0.22, "真机实测（Redmi 22041216C / Android 14 / arm64-v8a）", size=8,
         color=SUB)
    backs = [("GPU Delegate", "不可用", RED, RED_L, "Unable to create interpreter"),
             ("NNAPI", "不可用", RED, RED_L, "驱动不接受该模型"),
             ("XNNPACK", "不可用", RED, RED_L, "该构建未编入"),
             ("CPU 多线程", "104 ms", GREEN, GREEN_L, "最终生效，360 帧均值")]
    y = 3.68
    for name, tag, color, face, note in backs:
        rect(sh, 7.12, y, 5.54, 0.58, fill=face, line=color, radius=0.06, lw=0.9)
        text(sh, 7.28, y + 0.08, 2.2, 0.24, name, size=9.2, bold=True, color=INK)
        text(sh, 7.28, y + 0.32, 3.4, 0.20, note, size=7.2, color=SUB)
        text(sh, 11.66, y + 0.16, 0.90, 0.24, tag, size=9, bold=True, color=color,
             align=PP_ALIGN.RIGHT)
        y += 0.68

    text(sh, 7.12, 6.28, 5.6, 0.22, "fp16 版本体积减半到 10.50 MB，但输入是 float16，CPU 内核拒载",
         size=7.6, color=SUB)
    return slide


# ---------------------------------------------------------------- 端侧推理
def slide_infer(prs, no):
    slide = page(prs, "端侧推理：输出归一化与异常回包",
                 "同一张图两种输入形态 · 概率输出与原始分数双兼容 · 请求 ID 配对",
                 page_no=no)
    sh = slide.shapes

    # 判定流程：两个判据 -> 分支结果
    for x, w, txt in ((0.45, 1.30, "输出总和 Σ"), (2.08, 1.95, "|Σ−1| ≤ 0.05 ?")):
        rect(sh, x, 1.70, w, 0.46, fill=RGBColor(0xF4, 0xF6, 0xF5), line=SUB,
             radius=0.12, lw=0.9)
        text(sh, x, 1.79, w, 0.24, txt, size=8.6, bold=True, color=SUB,
             align=PP_ALIGN.CENTER)
    for ax in (1.80, 4.08):
        ar = sh.add_shape(MSO_SHAPE.RIGHT_ARROW, Inches(ax), Inches(1.86),
                          Inches(0.24), Inches(0.14))
        ar.fill.solid()
        ar.fill.fore_color.rgb = SUB
        ar.line.fill.background()

    rect(sh, 4.36, 1.56, 2.55, 0.74, fill=WHITE, line=EDGE, radius=0.06)
    text(sh, 4.46, 1.62, 2.4, 0.24,
         [[("是", {"bold": True, "color": GREEN, "size": 8.2}),
           ("  Σ ≈ 1 → 直接用概率", {"color": INK, "size": 8.2})]])
    text(sh, 4.46, 1.88, 2.4, 0.24,
         [[("否", {"bold": True, "color": BLUE, "size": 8.2}),
           ("  Σ ≠ 1 → 补算稳定 softmax", {"color": INK, "size": 8.2})]])
    text(sh, 4.46, 2.10, 2.4, 0.18, "两条分支 top-1 必须一致", size=6.8, color=SUB)

    # 对比表
    tbl_shape = sh.add_table(4, 5, Inches(0.45), Inches(2.52), Inches(7.30), Inches(1.55))
    tbl = tbl_shape.table
    for i, wd in enumerate((1.90, 1.10, 1.40, 1.50, 1.10)):
        tbl.columns[i].width = Inches(wd)
    for r in tbl.rows:
        r.height = Inches(0.34)
    heads = ["输入形态", "输出总和", "走的计算", "top-1", "置信度"]
    rows = [("概率输出（本模型）", "1.000000", "直接使用", "Apple_scab", "1.0000", GREEN),
            ("原始分数（Softmax 前）", "0.588", "补算 softmax", "Apple_scab", "1.0000", BLUE),
            ("原始分数直接当概率", "0.588", "不做归一化", "Apple_scab", "41.13", RED)]
    for c, h in enumerate(heads):
        cell = tbl.cell(0, c)
        cell.text = ""
        cell.fill.solid()
        cell.fill.fore_color.rgb = GREEN_L
        p = cell.text_frame.paragraphs[0]
        r = p.add_run()
        r.text = h
        r.font.size = Pt(8.5)
        r.font.bold = True
        r.font.color.rgb = SUB
        r.font.name = K.FONT
    for ri, row in enumerate(rows, 1):
        for c, val in enumerate(row[:5]):
            cell = tbl.cell(ri, c)
            cell.text = ""
            cell.fill.solid()
            cell.fill.fore_color.rgb = WHITE
            p = cell.text_frame.paragraphs[0]
            r = p.add_run()
            r.text = val
            color = row[5] if c in (2, 4) else (SUB if c == 1 else INK)
            r.font.size = Pt(8.5)
            r.font.bold = c in (2, 4)
            r.font.color.rgb = color
            r.font.name = K.FONT

    text(sh, 0.45, 4.06, 7.3, 0.24,
         [[("第三行是关键：", {"bold": True, "color": INK}),
           ("若不做归一化，置信度会显示成 4113%，0.5 的采集阈值彻底失效", {"color": SUB})]],
         size=8.6)
    text(sh, 0.45, 4.34, 7.3, 0.24, "5 张验证图复查：两条分支 top-1 全部一致，本模型输出总和恒为 1.000000",
         size=8.6, bold=True, color=GREEN)
    text(sh, 0.45, 4.60, 7.3, 0.22, "实现位置 lib/services/model_inference_service.dart  _postProcess()  L259",
         size=7.2, color=SUB)

    # 右下：验证结论
    rect(sh, 0.45, 4.94, 7.30, 1.58, fill=WHITE, line=EDGE, radius=0.03)
    text(sh, 0.68, 5.06, 6.8, 0.24, "为什么必须做这一步", size=10.5, bold=True, color=INK)
    notes = [("0.588", "原始分数总和", "不归一化就不是概率", RED),
             ("4113%", "直接当概率的显示值", "阈值 0.5 等于失效", RED),
             ("1.000000", "归一化后总和", "本模型输出恒为 1", GREEN)]
    for i, (val, label, note, color) in enumerate(notes):
        cx = 0.68 + i * 2.40
        text(sh, cx, 5.38, 2.2, 0.34, val, size=15, bold=True, color=color)
        text(sh, cx, 5.72, 2.2, 0.22, label, size=7.8, bold=True, color=INK)
        text(sh, cx, 5.94, 2.2, 0.22, note, size=7.4, color=SUB)

    # 请求 ID 时序
    rect(sh, 8.05, 2.46, 4.83, 4.06, fill=WHITE, line=EDGE, radius=0.03)
    text(sh, 8.24, 2.60, 4.4, 0.24, "请求 ID 配对，异常也必须回包", size=10.5, bold=True,
         color=INK)
    xl, xr = 8.95, 11.90
    rect(sh, xl - 0.62, 3.00, 1.24, 0.30, fill=RGBColor(0xF4, 0xF6, 0xF5), line=EDGE,
         radius=0.10, lw=0.8)
    text(sh, xl - 0.62, 3.06, 1.24, 0.22, "主线程", size=7.6, bold=True, color=INK,
         align=PP_ALIGN.CENTER)
    rect(sh, xr - 0.72, 3.00, 1.44, 0.30, fill=RGBColor(0xF4, 0xF6, 0xF5), line=EDGE,
         radius=0.10, lw=0.8)
    text(sh, xr - 0.72, 3.06, 1.44, 0.22, "推理 isolate", size=7.6, bold=True, color=INK,
         align=PP_ALIGN.CENTER)
    steps = [(3.62, "send _Request(id=n)", GREEN, True),
             (4.22, "_Reply(id=n, result)", GREEN, False),
             (4.78, "_Error(id=n, msg)", RED, False),
             (5.30, "send _Request(n+1)", BLUE, True)]
    for y, label, color, to_right in steps:
        if to_right:
            line(sh, xl + 0.02, y, xr - 0.04, y, color=color, lw=1.3, arrow=True)
            text(sh, xl + 0.06, y - 0.24, 3.0, 0.18, label, size=7.2, color=color)
        else:
            line(sh, xr - 0.02, y, xl + 0.04, y, color=color, lw=1.3, arrow=True,
                 dash=label.startswith("_Error"))
            text(sh, xr - 0.06, y - 0.24, 3.0, 0.18, label, size=7.2, color=color,
                 align=PP_ALIGN.RIGHT)
    for i, (head, body) in enumerate([
            ("成功回包", "释放 pending，下一帧立即放行"),
            ("异常回包", "同样按 id 回包，pending 不残留"),
            ("没回包会怎样", "pending 永久占位，后续帧全被跳过")]):
        yy = 5.66 + i * 0.28
        text(sh, 8.24, yy, 0.16, 0.20, "·", size=11, bold=True, color=GREEN)
        text(sh, 8.42, yy, 1.0, 0.20, head, size=7.6, bold=True, color=INK)
        text(sh, 9.24, yy, 3.4, 0.20, body, size=7.4, color=SUB)
    return slide


# ---------------------------------------------------------------- 帧预算
def slide_budget(prs, no):
    slide = page(prs, "性能预算：界面 60 fps 与推理 1.6 次/秒解耦",
                 "推理慢不等于界面卡：抽样、跳帧、后台 isolate 三件事一起做",
                 page_no=no)
    sh = slide.shapes

    kpis = [("60 fps", "界面刷新频率", "16.7 ms 一帧", GREEN, GREEN_L),
            ("16.7 ms", "单帧渲染预算", "主线程可用时间", GREEN, GREEN_L),
            ("104 ms", "单帧推理耗时", "最慢 122 ms", GOLD, GOLD_L),
            ("6.2 ×", "推理占用的刷新周期", "每 600 ms 采样一次", BLUE, BLUE_L)]
    for i, (val, label, note, color, face) in enumerate(kpis):
        kpi(sh, 0.45 + i * 3.09, 1.68, 2.94, 1.02, val, label, note, color, face)

    # 时间轴
    rect(sh, 0.45, 2.88, 7.90, 3.72, fill=WHITE, line=EDGE, radius=0.03)
    text(sh, 0.68, 3.02, 6.8, 0.26, "① 三条时间线的错位：推理慢，但界面不等它", size=11.5,
         bold=True, color=INK)
    text(sh, 0.68, 3.30, 7.4, 0.22, "横轴 0–1300 ms，按代码 600 ms 采样间隔与实测 104 ms 绘制",
         size=8, color=SUB)

    x0, x1 = 1.55, 8.10
    span = x1 - x0
    lanes = [(4.28, "主线程"), (4.98, "相机"), (5.66, "推理 isolate")]
    for y, name in lanes:
        text(sh, 0.70, y - 0.10, 0.80, 0.22, name, size=8, color=INK, align=PP_ALIGN.RIGHT)
        line(sh, x0, y, x1, y, color=EDGE, lw=0.8)

    # 主线程连续带
    rect(sh, x0, 4.14, span, 0.28, fill=GREEN_M, line=None, radius=0.0,
         shape=MSO_SHAPE.RECTANGLE)
    for k in range(0, int(span / 0.10)):
        line(sh, x0 + k * 0.10, 4.16, x0 + k * 0.10, 4.40, color=GREEN, lw=0.4)
    text(sh, x0 + span / 2, 3.92, 4.0, 0.20, "每 16.7 ms 刷新一次，全程未被阻塞", size=7.4,
         color=GREEN_D, align=PP_ALIGN.CENTER)

    # 相机帧
    for k in range(0, 40):
        cxx = x0 + k * (span / 40)
        near = min(abs(k * (1300 / 40) - s * 600) for s in range(3)) < 40
        line(sh, cxx, 4.86, cxx, 5.10, color=GREEN if near else RGBColor(0xC9, 0xD2, 0xCB),
             lw=2.0 if near else 0.8)
    text(sh, x0 + span / 2, 5.18, 5.2, 0.20, "相机帧持续到达（示意），只有采样点那一帧被提交",
         size=7.4, color=SUB, align=PP_ALIGN.CENTER)

    # 推理块
    for k in range(3):
        bx = x0 + (k * 600 / 1300) * span
        bw = (104 / 1300) * span
        rect(sh, bx, 5.52, bw, 0.30, fill=GOLD, line=None, radius=0.0,
             shape=MSO_SHAPE.RECTANGLE)
        text(sh, bx, 5.58, bw, 0.20, f"{104} ms", size=6.6, color=WHITE,
             align=PP_ALIGN.CENTER)
        if k < 2:
            gx = bx + bw
            gw = (496 / 1300) * span
            line(sh, gx + 0.04, 5.82, gx + gw - 0.04, 5.82, color=SUB, lw=0.7, arrow=True)
            text(sh, gx, 5.86, gw, 0.18, "496 ms 空闲", size=6.6, color=SUB,
                 align=PP_ALIGN.CENTER)

    text(sh, 0.68, 6.28, 7.4, 0.22, "结论：单帧推理是渲染预算的 6 倍多，靠“抽样 + 跳帧”错开，而不是每帧都推理",
         size=8.4, color=INK)

    # 右：两张卡
    rect(sh, 8.55, 2.88, 4.33, 1.80, fill=WHITE, line=EDGE, radius=0.03)
    text(sh, 8.76, 3.02, 3.9, 0.26, "② 线程隔离", size=11, bold=True, color=INK)
    text(sh, 8.76, 3.30, 3.9, 0.22, "推理搬进常驻 isolate，主线程只剩渲染", size=8, color=SUB)
    for i, (name, note, color) in enumerate([("常驻 isolate", "建一次，反复用", GREEN),
                                             ("内部 4 线程", "TFLite 并行内核", GREEN),
                                             ("主线程 0 计算", "只拿结果画界面", BLUE)]):
        yy = 3.62 + i * 0.34
        text(sh, 8.76, yy, 0.16, 0.20, "·", size=12, bold=True, color=color)
        text(sh, 8.94, yy, 1.9, 0.20, name, size=8.8, bold=True, color=INK)
        text(sh, 10.70, yy, 2.0, 0.20, note, size=7.6, color=SUB)

    rect(sh, 8.55, 4.80, 4.33, 1.80, fill=WHITE, line=EDGE, radius=0.03)
    text(sh, 8.76, 4.94, 3.9, 0.26, "③ 帧积压控制", size=11, bold=True, color=INK)
    text(sh, 8.76, 5.22, 3.9, 0.22, "上一帧没算完，就直接丢弃新帧", size=8, color=SUB)
    rect(sh, 8.76, 5.52, 3.92, 0.50, fill=RED_L, line=RED, radius=0.06, lw=0.9)
    text(sh, 8.90, 5.58, 2.4, 0.20, "pending 非空", size=8.6, bold=True, color=RED)
    text(sh, 8.90, 5.80, 3.6, 0.20, "丢弃本帧，不排队 → 结果永远最新", size=7.4, color=SUB)
    rect(sh, 8.76, 6.08, 3.92, 0.42, fill=GREEN_L, line=GREEN, radius=0.06, lw=0.9)
    text(sh, 8.90, 6.12, 2.4, 0.20, "pending 为空", size=8.6, bold=True, color=GREEN)
    text(sh, 10.20, 6.14, 2.4, 0.20, "提交并回包", size=7.4, color=SUB)
    return slide


# ---------------------------------------------------------------- 成果闭环
def slide_summary(prs, no):
    slide = page(prs, "成果闭环：精度、可用性与作业链路",
                 "同一网络结构，唯一变量是训练数据；所有指标实测",
                 page_no=no)
    sh = slide.shapes

    # 左：原生分组柱状图
    rect(sh, 0.45, 1.72, 6.55, 3.80, fill=WHITE, line=EDGE, radius=0.03)
    text(sh, 0.68, 1.86, 5.8, 0.26, "① 精度恢复：降质训练把真实分布拉回来", size=11.5,
         bold=True, color=INK)
    text(sh, 0.68, 2.14, 6.2, 0.22,
         "8,300 张验证图 · 同一 yolo11s-cls 结构，只换训练数据 · 纵轴从 50% 起", size=8,
         color=SUB)

    cd = CategoryChartData()
    cd.categories = ["干净验证集", "480p 降质验证集"]
    cd.add_series("A 组：仅清晰数据训练", (99.66, 72.90))
    cd.add_series("B 组：降质混训", (99.48, 99.08))
    gf = sh.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(0.62), Inches(2.46),
                      Inches(6.20), Inches(2.86), cd)
    ch = gf.chart
    ch.has_title = False
    chart_style(ch, legend=True)
    ch.plots[0].gap_width = 90
    ch.plots[0].overlap = -10
    for s, color in zip(ch.plots[0].series, (RED, GREEN)):
        s.format.fill.solid()
        s.format.fill.fore_color.rgb = color
        s.has_data_labels = True
        s.data_labels.show_value = True
        s.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
        s.data_labels.font.size = Pt(8.5)
        s.data_labels.font.bold = True
        s.data_labels.font.color.rgb = INK
        s.data_labels.number_format = '0.00'
        s.data_labels.number_format_is_linked = False
    va = ch.value_axis
    va.minimum_scale = 50
    va.maximum_scale = 105
    va.has_major_gridlines = True
    va.major_gridlines.format.line.color.rgb = EDGE
    va.major_gridlines.format.line.width = Pt(0.5)
    va.tick_labels.font.size = Pt(7)
    va.format.line.color.rgb = EDGE
    ch.category_axis.tick_labels.font.size = Pt(8.5)
    ch.category_axis.format.line.color.rgb = EDGE

    # 右上
    rect(sh, 7.15, 1.72, 5.73, 1.80, fill=WHITE, line=EDGE, radius=0.03)
    text(sh, 7.38, 1.86, 5.2, 0.26, "② 端侧可用：能装、能跑、不卡界面", size=11.5,
         bold=True, color=INK)
    items = [("float32 · 20.96 MB", "全机型可加载", GREEN),
             ("后台常驻 isolate", "主线程不参与推理", BLUE),
             ("4 线程 · 104 ms/帧", "360 帧连续输出", GOLD)]
    y = 2.22
    for title, tag, color in items:
        text(sh, 7.38, y, 2.6, 0.24, title, size=9.2, bold=True, color=color)
        text(sh, 10.10, y, 2.6, 0.24, tag, size=8.6, color=INK)
        y += 0.40

    # 右下：作业闭环
    rect(sh, 7.15, 3.64, 5.73, 1.88, fill=WHITE, line=EDGE, radius=0.03)
    text(sh, 7.38, 3.78, 5.2, 0.26, "③ 作业闭环：识别到数据回流", size=11.5, bold=True,
         color=INK)
    steps = ["识别", "复核", "处方", "喷洒", "归档", "回流"]
    for i, name in enumerate(steps):
        cx = 7.38 + (i % 3) * 1.80
        cy = 4.14 + (i // 3) * 0.62
        face = GREEN_L if i < 5 else GOLD_L
        edge = GREEN if i < 5 else GOLD
        rect(sh, cx, cy, 1.34, 0.50, fill=face, line=edge, radius=0.08, lw=0.9)
        text(sh, cx, cy + 0.14, 1.34, 0.24, name, size=9.5, bold=True, color=INK,
             align=PP_ALIGN.CENTER)
        if i % 3 < 2:
            ar = sh.add_shape(MSO_SHAPE.RIGHT_ARROW, Inches(cx + 1.38), Inches(cy + 0.18),
                              Inches(0.26), Inches(0.14))
            ar.fill.solid()
            ar.fill.fore_color.rgb = SUB
            ar.line.fill.background()

    # 底部横幅
    rect(sh, 0.45, 5.74, 12.43, 0.82, fill=GREEN_D, line=None, radius=0.05)
    text(sh, 0.70, 5.94, 11.9, 0.34, "从一张田间图，到可验证、可部署、可迭代的本地识别能力",
         size=15, bold=True, color=WHITE, align=PP_ALIGN.CENTER)
    return slide


PARTS = {
    1: [slide_cover, slide_constraints, slide_metrics],
    2: [slide_cover, slide_constraints, slide_metrics, slide_loop, slide_convert,
        slide_infer, slide_budget, slide_summary],
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--part", type=int, default=1)
    ap.add_argument("--dest", default=str(DEST))
    args = ap.parse_args()

    prs = Presentation()
    prs.slide_width = Inches(K.SW)
    prs.slide_height = Inches(K.SH)

    for i, fn in enumerate(PARTS[args.part], 1):
        if fn is slide_cover:
            fn(prs)
        else:
            fn(prs, i)

    prs.save(args.dest)
    print(f"已生成: {args.dest}（{len(PARTS[args.part])} 页）")


if __name__ == "__main__":
    main()
