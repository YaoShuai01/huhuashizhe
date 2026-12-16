# -*- coding: utf-8 -*-
"""把「技能要点·病虫识别」16 页做成原生可编辑 PPT

做法：
  · 模板（左栏、顶部导航、底部绿波）从源文件原样拷贝到每一页，保证还是同一本片子
  · 原来整页贴图的内容页全部重画成原生形状 / 文本框 / 图片 / 图表
  · 已有原生页（YOLO 训练、量化、σ、曲线、混淆）直接裁过来

用法：python build_editable_16.py
"""

import csv
import json
from copy import deepcopy
from pathlib import Path

import cv2
import numpy as np
from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import (XL_CHART_TYPE, XL_LEGEND_POSITION, XL_MARKER_STYLE,
                             XL_TICK_LABEL_POSITION, XL_TICK_MARK)
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

BASE = Path(r"c:\Users\user\Desktop\护花使者APP")
PPT = BASE / "ppt_work"
SRC = PPT / "exports" / "技能要点-虫害识别-新增4页.pptx"
OUT = BASE / "云端田哨_技能要点_16页_可编辑版.pptx"
ASSETS = PPT / "_assets"

FONT = "Microsoft YaHei"
INK = RGBColor(0x1B, 0x32, 0x27)
SUB = RGBColor(0x5F, 0x72, 0x68)
GREEN = RGBColor(0x2E, 0x9E, 0x5B)
GREEN_D = RGBColor(0x1F, 0x7A, 0x45)
GREEN_L = RGBColor(0xF2, 0xFA, 0xF5)
GREEN_M = RGBColor(0xCF, 0xE6, 0xD8)
RED = RGBColor(0xD6, 0x45, 0x45)
RED_L = RGBColor(0xFB, 0xEC, 0xEC)
RED_M = RGBColor(0xE8, 0xBF, 0xBF)
GOLD = RGBColor(0xB8, 0x86, 0x0B)
GOLD_L = RGBColor(0xFD, 0xF6, 0xE3)
BLUE = RGBColor(0x3D, 0x7B, 0xD6)
BLUE_L = RGBColor(0xEC, 0xF2, 0xFC)
EDGE = RGBColor(0xDC, 0xE6, 0xDF)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
GRAY_L = RGBColor(0xF3, 0xF6, 0xF4)
GRAY_M = RGBColor(0xD9, 0xE3, 0xDC)
GRAY_T = RGBColor(0xD0, 0xCE, 0xCE)
TAB_ON = RGBColor(0x92, 0xD0, 0x50)
PALE = RGBColor(0xBF, 0xE3, 0xCC)

SECTIONS = ["任务分析", "模型选型", "图像处理", "模型训练", "模型转换", "端侧推理"]
TAB_Y = [1.15, 2.09, 3.03, 3.97, 4.91, 5.85]

CX, CW = 2.20, 10.86      # 内容区
C_BOT = 6.42              # 内容区底边

TEMPLATE = []             # 从源文件拷来的模板形状 XML
SRC_PART = None           # 源文件首页 part（用于搬图片关系）
SRC_PRS = None            # 源文件（用于搬运原生页）


# ---------------------------------------------------------------- 基础形状
def _font(run, size, bold=False, color=INK, name=FONT):
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color
    run.font.name = name


def text(shapes, x, y, w, h, content, size=10, bold=False, color=INK,
         align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, line_spacing=1.0):
    box = shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = 0
    tf.margin_right = 0
    tf.margin_top = 0
    tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    paras = content if isinstance(content, list) else [content]
    for i, item in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = line_spacing
        runs = item if isinstance(item, list) else [(item, {})]
        for txt, st in runs:
            r = p.add_run()
            r.text = txt
            _font(r, st.get("size", size), st.get("bold", bold),
                  st.get("color", color), st.get("name", FONT))
    return box


def rect(shapes, x, y, w, h, fill=WHITE, line=None, lw=0.9, radius=None,
         shape=MSO_SHAPE.ROUNDED_RECTANGLE):
    sp = shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    if fill is None:
        sp.fill.background()
    else:
        sp.fill.solid()
        sp.fill.fore_color.rgb = fill
    if line is None:
        sp.line.fill.background()
    else:
        sp.line.color.rgb = line
        sp.line.width = Pt(lw)
    if radius is not None and shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        sp.adjustments[0] = radius
    sp.shadow.inherit = False
    tf = sp.text_frame
    tf.word_wrap = True
    tf.margin_left = 0
    tf.margin_right = 0
    tf.margin_top = 0
    tf.margin_bottom = 0
    return sp


def shape_text(sp, content, size=11, bold=False, color=INK,
               align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE):
    tf = sp.text_frame
    tf.vertical_anchor = anchor
    paras = content if isinstance(content, list) else [content]
    for i, item in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        runs = item if isinstance(item, list) else [(item, {})]
        for txt, st in runs:
            r = p.add_run()
            r.text = txt
            _font(r, st.get("size", size), st.get("bold", bold), st.get("color", color))


def line(shapes, x1, y1, x2, y2, color=EDGE, lw=1.0, dash=False, arrow=False):
    from pptx.enum.dml import MSO_LINE_DASH_STYLE
    from pptx.enum.shapes import MSO_CONNECTOR
    conn = shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1),
                                Inches(x2), Inches(y2))
    conn.line.color.rgb = color
    conn.line.width = Pt(lw)
    if dash:
        conn.line.dash_style = MSO_LINE_DASH_STYLE.DASH
    if arrow:
        ln = conn.line._get_or_add_ln()
        tail = ln.makeelement(qn("a:tailEnd"),
                              {"type": "triangle", "w": "med", "len": "med"})
        ln.append(tail)
    return conn


def pic(shapes, path, x, y, w, h):
    return shapes.add_picture(str(path), Inches(x), Inches(y), Inches(w), Inches(h))


def chart_style(chart, size=10):
    chart.font.size = Pt(size)
    chart.font.name = FONT
    chart.font.color.rgb = SUB


# ---------------------------------------------------------------- 模板
SNAP = {}
TAGS = None


def snapshot(prs, idx):
    """在删页之前，把源页的形状 XML 与 part 一起存下来"""
    s = prs.slides[idx]
    els = [deepcopy(el) for el in s.shapes._spTree.iterchildren() if el.tag in TAGS]
    SNAP[idx] = (s.part, els)


def apply_template(slide, src_part):
    tree = slide.shapes._spTree
    for el in TEMPLATE:
        el2 = deepcopy(el)
        for blip in el2.iter(qn("a:blip")):
            rid = blip.get(qn("r:embed"))
            if rid:
                image_part = src_part.related_part(rid)
                blip.set(qn("r:embed"), slide.part.relate_to(image_part, RT.IMAGE))
        tree.append(el2)


def new_page(prs, section):
    slide = prs.slides.add_slide(prs.slide_layouts[11])
    apply_template(slide, SRC_PART)
    k = SECTIONS.index(section)
    for i, name in enumerate(SECTIONS):
        sp = rect(slide.shapes, 0.10, TAB_Y[i], 1.81, 0.66,
                  fill=TAB_ON if i == k else GRAY_T, radius=0.12)
        shape_text(sp, name, size=18, bold=True, color=WHITE)
    return slide


def header(slide, title, note=""):
    sh = slide.shapes
    rect(sh, CX, 0.86, CW, 0.56, fill=GREEN_D, radius=0.05, line=None)
    text(sh, CX + 0.20, 0.90, 7.4, 0.48, title, size=19, bold=True, color=WHITE,
         anchor=MSO_ANCHOR.MIDDLE)
    if note:
        text(sh, CX + 7.6, 0.92, CW - 7.8, 0.44, note, size=9.5, color=GREEN_M,
             align=PP_ALIGN.RIGHT, anchor=MSO_ANCHOR.MIDDLE)


# ---------------------------------------------------------------- 素材
def fit(img, w_in, h_in, path, quality=92):
    """按目标比例中心裁切后存盘，避免图片被拉伸"""
    target = w_in / h_in
    h, w = img.shape[:2]
    if w / h > target:
        nw = int(h * target)
        x = (w - nw) // 2
        img = img[:, x:x + nw]
    else:
        nh = int(w / target)
        y = (h - nh) // 2
        img = img[y:y + nh, :]
    Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB)).save(path, quality=quality)
    return path


def prepare_assets():
    ASSETS.mkdir(parents=True, exist_ok=True)

    # p3 图传模糊
    clear = cv2.imread(r"D:/datasets/plantvillage_224/val/Potato___Early_blight/image (114).jpg")
    deg = cv2.imread(r"D:/datasets/pv_480p/val_480p/Potato___Early_blight/image (114).jpg")
    fit(clear, 1.02, 1.00, ASSETS / "p3_clear.png")
    fit(deg, 1.02, 1.00, ASSETS / "p3_480.png")
    # p3 局部放大：取清晰图与 480p 差异最大的区域
    g1 = cv2.cvtColor(clear, cv2.COLOR_BGR2GRAY).astype(np.float32)
    g2 = cv2.cvtColor(deg, cv2.COLOR_BGR2GRAY).astype(np.float32)
    d = cv2.blur(np.abs(g1 - g2), (72, 72))
    cy, cx = np.unravel_index(np.argmax(d), d.shape)
    p = 36
    box = clear[max(0, cy - p):cy + p, max(0, cx - p):cx + p]
    box2 = deg[max(0, cy - p):cy + p, max(0, cx - p):cx + p]
    Image.fromarray(cv2.cvtColor(box, cv2.COLOR_BGR2RGB)).resize(
        (256, 256), Image.LANCZOS).save(ASSETS / "p3_zoom_clear.png")
    Image.fromarray(cv2.cvtColor(box2, cv2.COLOR_BGR2RGB)).resize(
        (256, 256), Image.NEAREST).save(ASSETS / "p3_zoom_480.png")

    # p4 退化四级
    src = cv2.imread(r"D:/datasets/plantvillage_224/val/Tomato___Early_blight/image (1000).jpg")
    hh, ww = src.shape[:2]
    small = cv2.resize(src, (ww // 2, hh // 2), interpolation=cv2.INTER_AREA)
    s1 = cv2.resize(small, (ww, hh), interpolation=cv2.INTER_LINEAR)
    s2 = cv2.GaussianBlur(s1, (0, 0), 1.5)
    ok, buf = cv2.imencode(".jpg", s2, [cv2.IMWRITE_JPEG_QUALITY, 40])
    s3 = cv2.imdecode(buf, cv2.IMREAD_COLOR)
    for name, im in (("p4_1.png", src), ("p4_2.png", s1), ("p4_3.png", s2), ("p4_4.png", s3)):
        fit(im, 0.92, 1.00, ASSETS / name)

    # p5 A/B 同一片叶子
    c5 = cv2.imread(r"D:/datasets/plantvillage_224/val/Apple___Black_rot/image (124).jpg")
    d5 = cv2.imread(r"D:/datasets/pv_480p/val_480p/Apple___Black_rot/image (124).jpg")
    fit(c5, 0.92, 1.00, ASSETS / "p5_clear.png")
    fit(d5, 0.92, 1.00, ASSETS / "p5_480.png")

    # p2 成像几何：从源文件第 5 页抠出四张实拍图
    prs = Presentation(SRC)
    names = ["p2_big.png", "p2_s1.png", "p2_s2.png", "p2_s3.png"]
    k = 0
    for sh in prs.slides[4].shapes:
        if sh.shape_type == 13 and k < 4:
            (ASSETS / names[k]).write_bytes(sh.image.blob)
            k += 1


# ---------------------------------------------------------------- 第 1 页 模型选型
def icon_transformer(sh, x, y, s):
    pts = [(x + 0.12 + 0.36 * i, y + 0.12 + 0.36 * j) for i in range(4) for j in range(4)]
    for a, b in ((0, 15), (3, 12), (1, 14), (4, 11), (7, 13), (2, 13)):
        line(sh, pts[a][0], pts[a][1], pts[b][0], pts[b][1], color=RED, lw=1.1)
    for px, py in pts:
        sp = rect(sh, px - 0.045, py - 0.045, 0.09, 0.09, fill=RED, line=None,
                  shape=MSO_SHAPE.OVAL)


def icon_gnn(sh, x, y, s):
    nodes = [(0.16, 0.18), (0.46, 0.10), (0.80, 0.22), (0.22, 0.56),
             (0.58, 0.48), (0.86, 0.62), (0.44, 0.86)]
    edges = [(0, 1), (1, 2), (0, 3), (3, 4), (4, 5), (1, 4), (4, 6), (3, 6)]
    for a, b in edges:
        line(sh, x + nodes[a][0] * s, y + nodes[a][1] * s,
             x + nodes[b][0] * s, y + nodes[b][1] * s, color=SUB, lw=1.1)
    for i, (px, py) in enumerate(nodes):
        rect(sh, x + px * s - 0.055, y + py * s - 0.055, 0.11, 0.11, fill=WHITE,
             line=RED if i % 2 == 0 else SUB, lw=1.3, shape=MSO_SHAPE.OVAL)


def icon_cnn(sh, x, y, s):
    cell, gap = 0.165, 0.024
    for i in range(5):
        for j in range(5):
            rect(sh, x + i * (cell + gap) * s / 0.95, y + j * (cell + gap) * s / 0.95,
                 cell * s / 0.95, cell * s / 0.95, fill=GRAY_L, line=EDGE, lw=0.6,
                 shape=MSO_SHAPE.RECTANGLE, radius=None)
    rect(sh, x + (cell + gap) * s / 0.95 - 0.02, y + (cell + gap) * s / 0.95 - 0.02,
         (cell * 3 + gap * 2) * s / 0.95 + 0.04, (cell * 3 + gap * 2) * s / 0.95 + 0.04,
         fill=None, line=GREEN, lw=2.2, shape=MSO_SHAPE.RECTANGLE)


def p1_selection(prs):
    s = new_page(prs, "模型选型")
    header(s, "模型选型：为什么是 CNN", "320 输入 · 39 类 · 离线 · 手机 CPU")
    sh = s.shapes

    cards = [("Transformer", "手机扛不住", "不采用", RED, WHITE, icon_transformer, False),
             ("GNN", "任务不对口", "不采用", RED, WHITE, icon_gnn, False),
             ("CNN", "局部特征对口", "采用", GREEN, GREEN_L, icon_cnn, True)]
    for i, (name, phrase, verdict, color, face, icon, picked) in enumerate(cards):
        x = CX + i * 3.75
        rect(sh, x, 1.55, 3.36, 2.35, fill=face,
             line=GREEN if picked else EDGE, lw=2.0 if picked else 1.1, radius=0.04)
        icon(sh, x + 0.20, 1.75, 1.05)
        text(sh, x + 1.45, 1.85, 1.85, 0.42, name, size=19, bold=True, color=INK)
        text(sh, x + 1.45, 2.32, 1.85, 0.32, phrase, size=13, color=color)
        chip = rect(sh, x + 1.45, 2.85, 1.02, 0.40, fill=face, line=color, lw=1.3,
                    radius=0.30)
        shape_text(chip, verdict, size=11.5, bold=True, color=color)

    # 算力曲线
    rect(sh, CX, 4.05, CW, 1.72, fill=WHITE, line=EDGE, lw=1.1, radius=0.03)
    text(sh, CX + 0.22, 4.12, 4.6, 0.30, "输入放大，算力怎么涨", size=14, bold=True, color=INK)
    text(sh, CX + CW - 2.6, 4.14, 2.4, 0.26, "以 320 输入为 1", size=9.5, color=SUB,
         align=PP_ALIGN.RIGHT)

    cd = CategoryChartData()
    cd.categories = ["160", "224", "320", "448", "640"]
    cd.add_series("Transformer", (0.06, 0.24, 1.0, 3.84, 16.0))
    cd.add_series("CNN", (0.25, 0.49, 1.0, 1.96, 4.0))
    gf = sh.add_chart(XL_CHART_TYPE.LINE_MARKERS, Inches(CX + 0.18), Inches(4.38),
                      Inches(CW - 0.36), Inches(1.32), cd)
    ch = gf.chart
    chart_style(ch, 9)
    ch.has_legend = True
    ch.legend.position = XL_LEGEND_POSITION.TOP
    ch.legend.include_in_layout = False
    ch.value_axis.maximum_scale = 18.0
    ch.value_axis.minimum_scale = 0.0
    ch.value_axis.major_unit = 8.0
    ch.value_axis.major_gridlines.format.line.color.rgb = RGBColor(0xEE, 0xF2, 0xEF)
    ch.value_axis.format.line.color.rgb = EDGE
    ch.category_axis.format.line.color.rgb = EDGE
    ch.value_axis.major_tick_mark = XL_TICK_MARK.NONE
    for ser, color, marker in ((ch.series[0], RED, XL_MARKER_STYLE.CIRCLE),
                               (ch.series[1], GREEN, XL_MARKER_STYLE.SQUARE)):
        ser.format.line.color.rgb = color
        ser.format.line.width = Pt(2.2)
        ser.smooth = False
        ser.marker.style = marker
        ser.marker.size = 7
        ser.marker.format.fill.solid()
        ser.marker.format.fill.fore_color.rgb = color
        ser.marker.format.line.color.rgb = color

    # 底部结论带
    rect(sh, CX, 5.92, CW, 0.50, fill=GREEN_D, line=None, radius=0.16)
    text(sh, CX + 0.24, 5.99, 3.6, 0.36, "先算得动，再谈精度", size=15, bold=True,
         color=WHITE, anchor=MSO_ANCHOR.MIDDLE)
    for i, (val, lab) in enumerate([("5.49 M", "参数"), ("20.96 MB", "体积"),
                                    ("104 ms", "单帧"), ("99.9%", "准确率")]):
        x = 6.55 + i * 1.62
        text(sh, x, 5.98, 1.55, 0.26, val, size=13.5, bold=True, color=WHITE,
             anchor=MSO_ANCHOR.MIDDLE)
        text(sh, x, 6.20, 1.55, 0.20, lab, size=8.5, color=PALE)


# ---------------------------------------------------------------- 第 2 页 成像几何
def p2_geometry(prs):
    s = new_page(prs, "图像处理")
    header(s, "成像几何标定：小目标在输入端还剩几个像素", "无人机图传 · 航高 1 m · 640 宽")
    sh = s.shapes

    # 左：光路三角
    text(sh, 2.95, 1.46, 0.90, 0.22, "无人机", size=9.5, color=SUB, align=PP_ALIGN.RIGHT)
    rect(sh, 3.95, 1.76, 1.05, 0.15, fill=GRAY_M, line=None, radius=0.20)
    line(sh, 3.85, 1.84, 3.15, 1.84, color=INK, lw=2.0)
    line(sh, 5.10, 1.84, 5.80, 1.84, color=INK, lw=2.0)
    line(sh, 3.15, 1.76, 3.15, 1.92, color=INK, lw=2.0)
    line(sh, 5.80, 1.76, 5.80, 1.92, color=INK, lw=2.0)

    tri = sh.build_freeform(Inches(4.47), Inches(2.06), scale=1.0)
    tri.add_line_segments([(Inches(2.95), Inches(4.30)),
                           (Inches(6.00), Inches(4.30)),
                           (Inches(4.47), Inches(2.06))], close=True)
    tri = tri.convert_to_shape()
    tri.fill.solid()
    tri.fill.fore_color.rgb = GREEN_L
    tri.line.color.rgb = GREEN
    tri.line.width = Pt(1.2)
    tri.shadow.inherit = False

    line(sh, 2.70, 4.32, 6.25, 4.32, color=INK, lw=1.6)
    text(sh, 4.55, 2.18, 0.62, 0.24, "60°", size=9.5, color=GREEN, bold=True)
    line(sh, 6.40, 2.06, 6.40, 4.30, color=GOLD, lw=1.2, arrow=True)
    box = text(sh, 6.46, 2.92, 0.9, 0.26, "1.0 m", size=10, color=GOLD, bold=True)
    box.rotation = 270

    # 地面上的叶子
    rect(sh, 4.38, 4.20, 0.52, 0.18, fill=GREEN_M, line=GREEN, lw=1.0,
         shape=MSO_SHAPE.OVAL)
    text(sh, 3.05, 4.34, 1.20, 0.24, "15 cm 的叶子", size=9, color=SUB)
    line(sh, 2.70, 4.62, 6.25, 4.62, color=SUB, lw=0.9, arrow=True)
    text(sh, 2.70, 4.66, 4.2, 0.24, "地面 1.15 m = 图传 640 px", size=9.5, color=SUB)

    text(sh, CX, 5.02, 5.6, 0.36, "1.15 m ÷ 640 px = 1.8 mm/px", size=20, bold=True,
         color=INK)
    text(sh, CX, 5.40, 5.4, 0.24, "每 1 个像素，对应地面 1.8 毫米", size=9.5, color=SUB)

    rect(sh, CX, 5.70, 5.40, 0.72, fill=GREEN_L, line=GREEN_M, lw=1.0, radius=0.03)
    text(sh, CX + 0.16, 5.76, 3.0, 0.22, "尺度换算", size=9.5, bold=True, color=GREEN_D)
    text(sh, CX + 0.16, 5.98, 3.6, 0.22, "15 × 8 cm 油菜叶 ≈ 83 × 44 px", size=11,
         color=INK)
    text(sh, CX + 0.16, 6.18, 4.4, 0.22, "3 mm 病斑 ≈ 1.7 px，已接近单像素", size=11,
         bold=True, color=RED)
    text(sh, 5.95, 6.14, 1.60, 0.20, "缩到 320 输入只剩 0.83 px", size=8.5, color=SUB,
         align=PP_ALIGN.RIGHT)

    # 右：实拍
    pic(sh, ASSETS / "p2_big.png", 7.80, 1.50, 5.22, 2.88)
    text(sh, 7.80, 4.42, 5.22, 0.22, "小目标在图传画面中的尺度变化", size=8.5, color=SUB,
         align=PP_ALIGN.CENTER)
    caps = ["田间图传", "病斑局部放大", "真实画面"]
    for i, cap in enumerate(caps):
        x = 7.80 + i * 1.80
        pic(sh, ASSETS / f"p2_s{i + 1}.png", x, 4.70, 1.66, 1.50)
        text(sh, x, 6.24, 1.66, 0.20, cap, size=8, color=SUB, align=PP_ALIGN.CENTER)


# ---------------------------------------------------------------- 第 3 页 图传抹平
def p3_blur(prs):
    s = new_page(prs, "图像处理")
    header(s, "图传把叶子抹平了", "同一片黑腐病叶 · 同一个模型")
    sh = s.shapes

    for i, (title, img, zoom, cap, color, face) in enumerate([
            ("清晰原图", "p3_clear.png", "p3_zoom_clear.png", "细节还在", GREEN, GREEN_L),
            ("480p 图传画面", "p3_480.png", "p3_zoom_480.png", "糊成一片", RED, RED_L)]):
        x = CX + i * 3.52
        rect(sh, x, 1.50, 3.30, 4.42, fill=WHITE, line=color, lw=1.6, radius=0.04)
        rect(sh, x + 0.70, 1.56, 1.90, 0.28, fill=color, line=None, radius=0.30)
        text(sh, x + 0.70, 1.60, 1.90, 0.22, title, size=10, bold=True, color=WHITE,
             align=PP_ALIGN.CENTER)
        pic(sh, ASSETS / img, x + 0.15, 1.95, 3.00, 2.20)
        pic(sh, ASSETS / zoom, x + 0.15, 4.25, 1.15, 1.15)
        text(sh, x + 1.40, 4.38, 1.75, 0.30, "放大 4 倍", size=8.5, color=SUB)
        text(sh, x + 1.40, 4.64, 1.80, 0.32, cap, size=13.5, bold=True, color=color)
        if i == 0:
            a = sh.add_shape(MSO_SHAPE.RIGHT_ARROW, Inches(5.53), Inches(3.10),
                             Inches(0.16), Inches(0.18))
            a.fill.solid()
            a.fill.fore_color.rgb = SUB
            a.line.fill.background()

    # 右：两件事同时掉了
    rect(sh, 9.20, 1.50, 3.86, 4.42, fill=WHITE, line=EDGE, lw=1.1, radius=0.04)
    text(sh, 9.42, 1.64, 3.4, 0.28, "两件事同时掉了", size=12.5, bold=True, color=INK)

    text(sh, 9.42, 2.06, 3.4, 0.22, "边缘起伏（相邻像素差）", size=8.5, color=SUB)
    text(sh, 9.42, 2.26, 1.9, 0.60, "13%", size=34, bold=True, color=RED)
    text(sh, 11.10, 2.52, 1.85, 0.24, "只剩这么多", size=10, color=INK)
    text(sh, 9.42, 2.86, 3.4, 0.20, "93 对图实测中位数", size=8, color=SUB)

    text(sh, 9.42, 3.16, 3.4, 0.22, "识别准确率", size=8.5, color=SUB)
    text(sh, 9.42, 3.36, 2.8, 0.60, "70.43%", size=32, bold=True, color=RED)
    text(sh, 11.35, 3.56, 1.60, 0.24, "原本 99.15%", size=9.5, color=SUB)
    text(sh, 9.42, 3.96, 3.2, 0.24, "掉 28.7 个点", size=11, bold=True, color=RED)
    text(sh, 9.42, 4.30, 3.4, 0.24, "模型结构、体积、推理耗时都没动", size=9, color=SUB)
    line(sh, 9.42, 4.70, 12.84, 4.70, color=EDGE, lw=1.0)
    text(sh, 9.42, 4.86, 3.4, 0.44,
         [[("同一模型、同一输入尺寸，", {"size": 10, "color": INK}),
           ("只换了画面清晰度", {"size": 10, "bold": True, "color": RED})]])

    rect(sh, CX, 6.00, CW, 0.42, fill=GREEN_D, line=None, radius=0.20)
    text(sh, CX + 0.24, 6.03, 6.0, 0.36, "模型没变笨，是画面先糊了", size=14, bold=True,
         color=WHITE, anchor=MSO_ANCHOR.MIDDLE)


# ---------------------------------------------------------------- 第 4 页 退化增强
def p4_degrade(prs):
    s = new_page(prs, "模型训练")
    header(s, "把图传的损伤搬进训练集", "同一张图 · 三种退化 · 标签不变")
    sh = s.shapes

    steps = [("01", "原图", "清晰样本", GREEN_D, "p4_1.png"),
             ("02", "缩到 0.5", "边缘出现锯齿", GOLD, "p4_2.png"),
             ("03", "模糊 σ1.5", "纹理糊成一片", RED, "p4_3.png"),
             ("04", "JPEG 40", "出现块状伪影", RED, "p4_4.png")]
    for i, (num, name, cap, color, img) in enumerate(steps):
        x = CX + i * 2.14
        text(sh, x, 1.48, 0.45, 0.24, num, size=11, bold=True, color=color)
        text(sh, x + 0.42, 1.48, 1.5, 0.24, name, size=10.5, bold=True, color=INK)
        pic(sh, ASSETS / img, x, 1.86, 1.86, 2.10)
        text(sh, x, 4.04, 1.86, 0.22, cap, size=8.5, color=SUB)
        if i < 3:
            a = sh.add_shape(MSO_SHAPE.RIGHT_ARROW, Inches(x + 1.88), Inches(2.82),
                             Inches(0.20), Inches(0.16))
            a.fill.solid()
            a.fill.fore_color.rgb = RGBColor(0xA9, 0xBD, 0xB1)
            a.line.fill.background()

    # 右：换来了什么
    rect(sh, 10.90, 1.46, 2.16, 2.82, fill=GREEN_L, line=GREEN_M, lw=1.0, radius=0.03)
    text(sh, 11.04, 1.56, 1.9, 0.22, "480p 上换来了什么", size=9.5, bold=True,
         color=GREEN_D)
    text(sh, 11.04, 1.86, 1.6, 0.20, "没加退化", size=8, color=SUB)
    text(sh, 11.04, 2.06, 1.7, 0.30, "70.43%", size=14, bold=True, color=RED)
    text(sh, 11.04, 2.44, 1.6, 0.20, "加了退化", size=8, color=SUB)
    text(sh, 11.04, 2.64, 1.9, 0.40, "98.63%", size=20, bold=True, color=GREEN_D)
    text(sh, 11.04, 3.10, 1.8, 0.24, "+28.2 个点", size=11.5, bold=True, color=GREEN_D)

    # 底部数据带
    rect(sh, CX, 4.40, CW, 1.55, fill=GREEN_L, line=None, radius=0.03)
    text(sh, CX + 0.30, 4.62, 2.4, 0.50, "47,146", size=26, bold=True, color=INK)
    text(sh, CX + 0.30, 5.20, 2.4, 0.24, "原始训练图", size=11, color=SUB)
    line(sh, CX + 2.90, 4.92, CX + 4.10, 4.92, color=GREEN, lw=2.0, arrow=True)
    text(sh, CX + 2.86, 4.60, 1.9, 0.24, "每张加 2 个糊版", size=9.5, bold=True,
         color=GREEN_D)
    text(sh, CX + 4.35, 4.62, 2.6, 0.50, "127,404", size=26, bold=True, color=GREEN_D)
    text(sh, CX + 4.35, 5.20, 2.4, 0.24, "训练集", size=11, color=SUB)
    text(sh, CX + 7.10, 4.62, 3.5, 0.30, "标签一个没改", size=14, bold=True, color=INK)
    text(sh, CX + 7.10, 4.98, 3.6, 0.24, "只是多了同一张图的糊版", size=10.5, color=SUB)


# ---------------------------------------------------------------- 第 5 页 A/B 认错
def p5_ab(prs):
    s = new_page(prs, "模型训练")
    header(s, "同一片叶子，图传之后就认错了", "A/B 对照 · 8300 张验证图")
    sh = s.shapes

    for i, (img, cap, color) in enumerate([
            ("p5_clear.png", "清晰原图", GREEN),
            ("p5_480.png", "480p 图传画面（同一张）", RED)]):
        x = CX + i * 2.62
        rect(sh, x, 1.50, 2.42, 2.55, fill=WHITE, line=color, lw=1.4, radius=0.04)
        pic(sh, ASSETS / img, x + 0.10, 1.58, 2.22, 2.02)
        text(sh, x + 0.10, 3.70, 2.22, 0.24, cap, size=8.5, color=color,
             align=PP_ALIGN.CENTER)
        if i == 0:
            a = sh.add_shape(MSO_SHAPE.RIGHT_ARROW, Inches(4.63), Inches(2.70),
                             Inches(0.18), Inches(0.18))
            a.fill.solid()
            a.fill.fore_color.rgb = SUB
            a.line.fill.background()

    # 右：两组答案
    rect(sh, 7.55, 1.50, 5.51, 2.55, fill=WHITE, line=EDGE, lw=1.1, radius=0.04)
    text(sh, 7.75, 1.62, 5.0, 0.26, "同一个模型、同一张图，两组的答案", size=11, bold=True,
         color=INK)
    text(sh, 7.75, 1.98, 5.0, 0.22, "A 组（只学过清晰图）", size=9, color=SUB)
    text(sh, 7.75, 2.22, 3.4, 0.32,
         [[("认成 ", {"size": 15, "color": RED}),
           ("苹果锈病", {"size": 15, "bold": True, "color": RED})]])
    text(sh, 9.72, 2.30, 2.2, 0.24, "答案错了，而且很自信", size=8, color=SUB)
    text(sh, 12.30, 2.20, 0.60, 0.30, "98.6%", size=14, bold=True, color=RED,
         align=PP_ALIGN.RIGHT)
    line(sh, 7.75, 2.72, 12.84, 2.72, color=EDGE, lw=0.9)
    text(sh, 7.75, 2.84, 5.0, 0.22, "B 组（混过 480p 画面）", size=9, color=SUB)
    text(sh, 7.75, 3.08, 4.6, 0.32,
         [[("认对 ", {"size": 15, "color": GREEN_D}),
           ("苹果黑腐病", {"size": 15, "bold": True, "color": GREEN_D})]])

    # 下：整体柱状
    rect(sh, CX, 4.22, 6.40, 1.68, fill=WHITE, line=EDGE, lw=1.1, radius=0.03)
    text(sh, CX + 0.20, 4.30, 5.4, 0.24, "放回 8300 张验证图上看整体", size=10.5,
         bold=True, color=INK)
    cd = CategoryChartData()
    cd.categories = ["A 组·清晰", "A 组·480p", "B 组·清晰", "B 组·480p"]
    cd.add_series("准确率", (99.66, 72.90, 99.48, 99.08))
    gf = sh.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(CX + 0.10),
                      Inches(4.52), Inches(6.20), Inches(1.30), cd)
    ch = gf.chart
    chart_style(ch, 8)
    ch.has_title = False
    ch.has_legend = False
    ch.value_axis.maximum_scale = 110
    ch.value_axis.minimum_scale = 0
    ch.value_axis.major_unit = 50
    ch.value_axis.major_gridlines.format.line.color.rgb = RGBColor(0xEE, 0xF2, 0xEF)
    ch.value_axis.format.line.color.rgb = EDGE
    ch.category_axis.format.line.color.rgb = EDGE
    ch.value_axis.major_tick_mark = XL_TICK_MARK.NONE
    plot = ch.plots[0]
    plot.gap_width = 90
    plot.has_data_labels = True
    dl = plot.data_labels
    dl.number_format = '0.0"%"'
    dl.number_format_is_linked = False
    dl.font.size = Pt(9)
    dl.font.bold = True
    dl.position = 2  # outside end
    cols = [RED, RED, GREEN, GREEN]
    for i, c in enumerate(cols):
        pt = ch.series[0].points[i]
        pt.format.fill.solid()
        pt.format.fill.fore_color.rgb = c

    # 右：+26.2
    text(sh, 8.85, 4.55, 2.9, 0.70, "+26.2", size=40, bold=True, color=GREEN_D)
    text(sh, 8.90, 5.28, 3.0, 0.24, "个百分点", size=11, color=SUB)
    text(sh, 8.90, 5.56, 4.0, 0.24, "A 组在 480p 上只剩 72.9%，混训后的 B 组回到 99.1%",
         size=8.5, color=SUB)

    rect(sh, CX, 6.02, CW, 0.40, fill=GREEN_D, line=None, radius=0.20)
    text(sh, CX + 0.24, 6.05, 7.0, 0.34, "卡住精度的是输入画质，不是模型容量",
         size=13.5, bold=True, color=WHITE, anchor=MSO_ANCHOR.MIDDLE)


# ---------------------------------------------------------------- 第 7 页 数据闭环
def p7_loop(prs):
    s = new_page(prs, "模型转换")
    header(s, "一次识别，怎么变成下一版模型", "39 类 · 数据闭环")
    sh = s.shapes

    donut = sh.add_shape(MSO_SHAPE.DONUT, Inches(3.80), Inches(1.72),
                         Inches(3.40), Inches(3.40))
    donut.fill.solid()
    donut.fill.fore_color.rgb = RGBColor(0xE4, 0xF2, 0xE9)
    donut.line.color.rgb = GREEN_M
    donut.line.width = Pt(1.0)
    donut.shadow.inherit = False
    donut.adjustments[0] = 0.055

    badge = rect(sh, 4.70, 2.62, 1.60, 1.60, fill=WHITE, line=GREEN_M, lw=1.4,
                 shape=MSO_SHAPE.OVAL)
    text(sh, 4.80, 2.78, 1.40, 0.45, "+26.2", size=25, bold=True, color=GREEN_D,
         align=PP_ALIGN.CENTER)
    text(sh, 4.80, 3.24, 1.40, 0.22, "个百分点", size=9.5, color=SUB,
         align=PP_ALIGN.CENTER)
    text(sh, 4.80, 3.50, 1.40, 0.22, "一圈闭环", size=9.5, bold=True, color=GREEN_D,
         align=PP_ALIGN.CENTER)

    nodes = [("01", "识别", "每次巡检记一条", 4.70, 1.45),
             ("02", "拦截", "置信度 < 0.5 才留", 7.05, 3.12),
             ("03", "回流", "127,404 张训练", 4.70, 4.72),
             ("04", "再训练", "13 版 · A/B 发布", 2.70, 3.12)]
    for num, name, sub, x, y in nodes:
        rect(sh, x, y, 1.68, 0.78, fill=WHITE, line=EDGE, lw=1.0, radius=0.06)
        rect(sh, x + 0.14, y + 0.16, 0.40, 0.26, fill=GREEN_L, line=None, radius=0.30)
        text(sh, x + 0.14, y + 0.19, 0.40, 0.20, num, size=9, bold=True, color=GREEN_D,
             align=PP_ALIGN.CENTER)
        text(sh, x + 0.62, y + 0.14, 0.95, 0.26, name, size=11.5, bold=True, color=INK)
        text(sh, x + 0.14, y + 0.50, 1.45, 0.20, sub, size=7.5, color=SUB)

    # 右：数据
    rect(sh, 8.95, 1.50, 4.11, 4.05, fill=WHITE, line=EDGE, lw=1.1, radius=0.04)
    text(sh, 9.15, 1.64, 4.2, 0.24, "480p 验证集", size=9.5, color=SUB)
    text(sh, 9.15, 1.86, 3.0, 0.55, "72.90%", size=28, bold=True, color=RED)
    text(sh, 9.15, 2.42, 4.0, 0.22, "没加退化数据", size=8.5, color=SUB)
    line(sh, 9.15, 2.72, 10.60, 2.72, color=GREEN, lw=2.0, arrow=True)
    text(sh, 9.15, 2.84, 4.0, 0.24, "加了回流 + 退化", size=9, color=SUB)
    text(sh, 9.15, 3.12, 3.6, 0.60, "99.08%", size=34, bold=True, color=GREEN_D)
    line(sh, 9.15, 3.86, 12.86, 3.86, color=EDGE, lw=1.0)
    text(sh, 9.15, 3.98, 4.2, 0.22, "训练 127,404 张 · 验证 8,300 张", size=9, color=SUB)
    text(sh, 9.15, 4.24, 4.2, 0.22, "结构、体积、耗时都没变", size=9, color=SUB)

    rect(sh, CX, 5.85, CW, 0.42, fill=GREEN_D, line=None, radius=0.20)
    text(sh, CX + 0.24, 5.88, 6.0, 0.36, "识别即入库，入库即可回流", size=14, bold=True,
         color=WHITE, anchor=MSO_ANCHOR.MIDDLE)
    text(sh, 11.30, 5.94, 1.55, 0.24, "每一版模型都从现场长出来", size=8, color=PALE,
         align=PP_ALIGN.RIGHT)


# ---------------------------------------------------------------- 第 9 页 模型转换
def p9_convert(prs):
    s = new_page(prs, "模型转换")
    header(s, "模型转换：三条链路，一张不差", "5 张验证图 · 200 DPI 出图")
    sh = s.shapes

    kpis = [("5/5", "判定一致", 1.95), ("2.9e-16", "概率最大偏差", 1.95),
            ("104 ms", "真机单帧 · 原 484 ms", 1.55)]
    for i, (big, label, w) in enumerate(kpis):
        x = CX + i * 3.62
        rect(sh, x, 1.48, 3.36, 1.10, fill=GREEN_L, line=GREEN_M, lw=1.2, radius=0.04)
        text(sh, x + 0.20, 1.56, 2.9, 0.50, big, size=24, bold=True,
             color=GREEN_D if i < 2 else INK)
        text(sh, x + 0.20, 2.12, 3.0, 0.24, label, size=9.5, color=SUB)

    rect(sh, CX, 2.76, CW, 1.50, fill=WHITE, line=GREEN_M, lw=1.2, radius=0.03)
    text(sh, CX + 0.18, 2.84, 2.0, 0.22, "体积链路", size=9, color=SUB)
    chain = [("PyTorch", 10.63, "fp16 权重", 0.42), ("ONNX", 20.96, "fp32 中间格式", 3.95),
             ("TFLite", 20.96, "fp32 端侧模型", 7.48)]
    for name, mb, tag, dx in chain:
        x = CX + dx
        text(sh, x, 3.10, 1.5, 0.24, name, size=10.5, bold=True, color=INK)
        text(sh, x + 1.05, 3.05, 1.6, 0.30, f"{mb:.2f} MB", size=14.5, bold=True,
             color=GREEN_D)
        rect(sh, x, 3.48, 2.55, 0.16, fill=RGBColor(0xE4, 0xF2, 0xE9), radius=0.08)
        rect(sh, x, 3.48, 2.55 * mb / 21.0, 0.16, fill=GREEN, radius=0.08)
        text(sh, x, 3.74, 2.5, 0.22, tag, size=8.5, color=SUB)
    text(sh, CX + 3.62, 3.10, 0.30, 0.26, "→", size=14, color=GREEN)
    text(sh, CX + 7.15, 3.10, 0.30, 0.26, "→", size=14, color=GREEN)

    text(sh, CX, 4.40, 1.6, 0.26, "加速后端", size=10.5, bold=True, color=INK)
    text(sh, 10.20, 4.43, 2.66, 0.22, "本机无 GPU，三个加速器都不可用", size=8.5,
         color=SUB, align=PP_ALIGN.RIGHT)
    backs = [("GPU", False, 0.00), ("NNAPI", False, 1.72), ("XNNPACK", False, 3.44),
             ("CPU · 104 ms", True, 5.95)]
    for name, ok, dx in backs:
        x = CX + dx
        if ok:
            sp = rect(sh, x, 4.70, 3.10, 0.44, fill=GREEN, line=None, radius=0.30)
            shape_text(sp, name, size=11.5, bold=True, color=WHITE)
        else:
            sp = rect(sh, x, 4.70, 1.50, 0.44, fill=RED_L, line=RED, lw=1.2, radius=0.30)
            shape_text(sp, name + " ×", size=11.5, bold=True, color=RED)

    rect(sh, CX, 5.55, 6.60, 0.52, fill=GREEN_D, line=None, radius=0.26)
    text(sh, CX + 0.26, 5.59, 6.0, 0.44, "只付出内存，不付出精度", size=15, bold=True,
         color=WHITE, anchor=MSO_ANCHOR.MIDDLE)
    text(sh, 9.10, 5.70, 3.75, 0.24, "fp16 版 10.50 MB 更小，本机 CPU 拒载", size=8.5,
         color=SUB, align=PP_ALIGN.RIGHT)


# ---------------------------------------------------------------- 第 10 页 帧预算
def p10_budget(prs):
    s = new_page(prs, "端侧推理")
    header(s, "端侧推理：帧预算与任务调度", "界面 60 fps 与推理 1.6 次/秒解耦")
    sh = s.shapes

    kpis = [("60 fps", "界面刷新频率", "16.7 ms 一帧", GREEN, GREEN_L),
            ("16.7 ms", "单帧渲染预算", "主线程可用时间", GREEN, GREEN_L),
            ("104 ms", "单帧推理耗时", "最慢 122 ms", GOLD, GOLD_L),
            ("6.2 ×", "推理占用的刷新周期", "每 600 ms 采样一次", BLUE, BLUE_L)]
    for i, (val, label, note, color, face) in enumerate(kpis):
        x = CX + i * 2.76
        rect(sh, x, 1.46, 2.60, 0.86, fill=face, line=EDGE, lw=1.0, radius=0.06)
        text(sh, x + 0.16, 1.52, 2.2, 0.34, val, size=17, bold=True, color=color)
        text(sh, x + 0.16, 1.88, 2.3, 0.20, label, size=8.5, bold=True, color=INK)
        text(sh, x + 0.16, 2.08, 2.3, 0.18, note, size=7.5, color=SUB)

    # 时间线
    rect(sh, CX, 2.46, 6.55, 3.62, fill=WHITE, line=EDGE, lw=1.0, radius=0.03)
    text(sh, CX + 0.20, 2.54, 6.0, 0.24, "① 三条时间线的错位：推理慢，但界面不等它", size=10.5,
         bold=True, color=INK)
    text(sh, CX + 0.20, 2.80, 6.0, 0.20, "横轴 0–1300 ms，按代码 600 ms 采样间隔与实测 104 ms 绘制",
         size=7.5, color=SUB)

    x0, x1 = CX + 0.95, CX + 6.15
    lanes = [(3.40, "主线程"), (4.10, "相机"), (4.80, "推理 isolate")]
    for y, name in lanes:
        text(sh, CX + 0.10, y - 0.10, 0.80, 0.22, name, size=8, color=INK,
             align=PP_ALIGN.RIGHT)
        line(sh, x0, y, x1, y, color=EDGE, lw=0.9)

    # 主线程渲染带
    xx = x0
    while xx < x1:
        rect(sh, xx, 3.30, 0.42, 0.20, fill=GREEN_M, line=None,
             shape=MSO_SHAPE.RECTANGLE, radius=None)
        xx += 0.48
    text(sh, x0 + 0.06, 3.06, 4.6, 0.20, "每 16.7 ms 刷新一次，全程未被阻塞", size=7.5,
         color=GREEN_D)

    # 相机帧
    xx = x0 + 0.30
    while xx < x1:
        line(sh, xx, 3.96, xx, 4.24, color=GOLD, lw=1.0)
        xx += 0.62

    # 推理块
    for bx in (x0 + 0.30, x0 + 2.15, x0 + 4.00):
        rect(sh, bx, 4.62, 1.20, 0.36, fill=BLUE_L, line=BLUE, lw=1.0, radius=0.06)
        text(sh, bx, 4.68, 1.20, 0.24, "104 ms", size=8, bold=True, color=BLUE,
             align=PP_ALIGN.CENTER)
        line(sh, bx + 1.20, 4.80, bx + 1.45, 4.80, color=SUB, lw=0.8, arrow=True)
    text(sh, x0 + 1.60, 5.02, 2.0, 0.20, "496 ms 空窗", size=7.5, color=SUB)
    text(sh, x0 + 3.50, 5.02, 2.0, 0.20, "496 ms 空窗", size=7.5, color=SUB)

    text(sh, CX + 0.20, 5.36, 6.1, 0.52,
         [[("结论：", {"size": 8, "bold": True, "color": INK}),
           ("单帧推理是渲染预算的 6 倍多，靠“抽样 + 跳帧”错开，而不是每秒硬推理 60 次",
            {"size": 8, "color": SUB})]])
    text(sh, CX + 0.20, 5.78, 6.1, 0.20,
         "数据源：v3132_frames.log（360 帧）· model_test_page.dart · inference_benchmark = 600",
         size=7, color=SUB)

    # 右卡
    rect(sh, 8.95, 2.46, 4.11, 1.86, fill=WHITE, line=EDGE, lw=1.0, radius=0.03)
    text(sh, 9.15, 2.54, 3.7, 0.24, "② 线程隔离", size=10.5, bold=True, color=INK)
    for i, (head, body) in enumerate([("常驻 isolate", "推理常驻后台，主线程只取结果"),
                                      ("内驱 4 线程", "TFLite 并行内核"),
                                      ("主线程 0 计算", "只拿来画界面")]):
        text(sh, 9.15, 2.86 + i * 0.44, 3.7, 0.40,
             [[("· " + head, {"size": 9, "bold": True, "color": GREEN_D})],
              [(body, {"size": 8, "color": SUB})]])

    rect(sh, 8.95, 4.44, 4.11, 1.64, fill=WHITE, line=EDGE, lw=1.0, radius=0.03)
    text(sh, 9.15, 4.52, 3.7, 0.24, "③ 帧积压控制", size=10.5, bold=True, color=INK)
    text(sh, 9.15, 4.82, 3.7, 0.20, "上一帧没算完，就直接丢弃新帧", size=8, color=SUB)
    rect(sh, 9.15, 5.08, 3.71, 0.38, fill=RED_L, line=RED, lw=1.0, radius=0.10)
    text(sh, 9.25, 5.12, 3.5, 0.30,
         [[("pending 非空", {"size": 8, "bold": True, "color": RED}),
           ("　丢弃新帧，不排队追最新帧", {"size": 8, "color": SUB})]])
    rect(sh, 9.15, 5.52, 3.71, 0.38, fill=GREEN_L, line=GREEN_M, lw=1.0, radius=0.10)
    text(sh, 9.25, 5.56, 3.5, 0.30,
         [[("pending 为空", {"size": 8, "bold": True, "color": GREEN_D}),
           ("　提交本帧，算完立即回包", {"size": 8, "color": SUB})]])


# ---------------------------------------------------------------- 第 11 页 归一化
def p11_infer(prs):
    s = new_page(prs, "端侧推理")
    header(s, "端侧推理：输出归一化与异常回包", "39 类 · 输入 320×320 · 概率 / 原始分数双兼容")
    sh = s.shapes

    text(sh, CX, 1.50, 2.0, 0.24, "① 归一化", size=10.5, bold=True, color=GREEN_D)
    text(sh, CX, 1.86, 4.6, 0.24, "没归一化 · 原始分数直接当概率", size=10, color=SUB)
    text(sh, CX, 2.10, 3.2, 0.72, "4113%", size=40, bold=True, color=RED)
    text(sh, CX + 2.10, 2.30, 2.6, 0.26, "0.5 阈值彻底失效", size=11.5, bold=True,
         color=INK)
    text(sh, CX + 2.10, 2.60, 2.6, 0.22, "低置信样本本应被拦下", size=8.5, color=SUB)

    line(sh, CX, 3.05, 7.55, 3.05, color=EDGE, lw=1.0)

    text(sh, CX, 3.16, 4.6, 0.24, "归一化后 · 本模型输出 Σ = 1.000000", size=10, color=SUB)
    text(sh, CX, 3.40, 3.2, 0.72, "1.0000", size=40, bold=True, color=GREEN_D)
    text(sh, CX + 2.35, 3.60, 2.6, 0.26, "置信度可当阈值用", size=11.5, bold=True,
         color=INK)
    text(sh, CX + 2.35, 3.90, 2.7, 0.22, "恒在 (0, 1]，可直接比 0.5", size=8.5, color=SUB)
    text(sh, CX, 4.30, 5.2, 0.24, "两条分支 top-1 完全一致：归一化只改置信度，不改结论",
         size=9, color=SUB)

    # 右：消息气泡
    text(sh, 8.05, 1.50, 2.4, 0.24, "② 异常回包", size=10.5, bold=True, color=GREEN_D)
    text(sh, 8.05, 1.86, 1.6, 0.22, "主线程", size=8.5, bold=True, color=SUB)
    text(sh, 11.85, 1.86, 1.05, 0.22, "推理 isolate", size=8.5, bold=True, color=SUB,
         align=PP_ALIGN.RIGHT)

    msgs = [(8.05, 2.55, "send _Request(id=7)", GRAY_L, GRAY_M, INK),
            (9.85, 2.75, "_Reply(id=7, result)", GREEN_L, GREEN_M, GREEN_D),
            (10.15, 2.45, "_Error(id=8, msg)", RED_L, RED_M, RED),
            (8.05, 2.55, "send _Request(id=9)", GRAY_L, GRAY_M, INK)]
    for i, (x, w, txt, face, edge, color) in enumerate(msgs):
        y = 2.10 + i * 0.75
        sp = rect(sh, x, y, w, 0.54, fill=face, line=edge, lw=1.0, radius=0.16)
        shape_text(sp, [[(txt, {"size": 9, "color": color, "name": "Consolas"})]],
                   align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.MIDDLE)
        sp.text_frame.margin_left = Inches(0.14)

    text(sh, 8.05, 5.10, 4.9, 0.22, "成功、异常都回包 → pending 不会永久占位", size=9,
         color=SUB)

    line(sh, CX, 5.55, 12.86, 5.55, color=EDGE, lw=1.0)
    text(sh, CX, 5.72, 1.6, 0.44, "360 帧", size=22, bold=True, color=GREEN_D)
    text(sh, CX + 1.55, 5.78, 5.4, 0.24, "真机连续输出，异常分支未触发永久等待", size=10,
         color=INK)
    text(sh, 9.20, 5.80, 3.66, 0.22, "真机 Redmi 22041216C · Android 14 · 帧间隔 0.62 s",
         size=8, color=SUB, align=PP_ALIGN.RIGHT)


# ---------------------------------------------------------------- 第 12 页 指标证据
def p12_metrics(prs):
    s = new_page(prs, "端侧推理")
    header(s, "端侧推理：指标、训练过程与验证证据", "39 类 · 320×320 · 手机本地推理 · 不依赖网络")
    sh = s.shapes

    run_dir = BASE / "model_trainer" / "runs" / "run_100-40-320"
    rows = list(csv.DictReader((run_dir / "results.csv").open(encoding="utf-8")))
    acc = [round(float(r["metrics/accuracy_top1"]) * 100, 2) for r in rows]

    kpis = [("104 ms", "单帧本地推理（目标 < 200）", "Redmi 实测 360 帧均值", GREEN, GREEN_L),
            ("87–95%", "四类识别置信度区间", "现场 5 张演示图实测", GOLD, GOLD_L),
            ("13 个", "训练轮次产出权重", "runs/ 下带 best.pt 的目录", BLUE, BLUE_L),
            ("321 项", "自动化测试全部通过", "flutter test · 17 秒", GREEN, GREEN_L)]
    for i, (val, label, note, color, face) in enumerate(kpis):
        x = CX + i * 2.72
        rect(sh, x, 1.46, 2.56, 0.86, fill=face, line=EDGE, lw=1.0, radius=0.06)
        text(sh, x + 0.16, 1.51, 2.2, 0.34, val, size=16, bold=True, color=color)
        text(sh, x + 0.16, 1.87, 2.3, 0.20, label, size=7.8, bold=True, color=INK)
        text(sh, x + 0.16, 2.07, 2.3, 0.18, note, size=7.2, color=SUB)

    # ① 训练曲线
    rect(sh, CX, 2.46, 5.10, 1.92, fill=WHITE, line=EDGE, lw=1.0, radius=0.03)
    text(sh, CX + 0.16, 2.52, 4.6, 0.22, "① 训练曲线：100 轮，验证集 top-1 准确率", size=9,
         bold=True, color=INK)
    cd = CategoryChartData()
    cd.categories = [str(i + 1) for i in range(len(acc))]
    cd.add_series("top-1", tuple(acc))
    gf = sh.add_chart(XL_CHART_TYPE.LINE, Inches(CX + 0.10), Inches(2.74),
                      Inches(4.90), Inches(1.24), cd)
    ch = gf.chart
    chart_style(ch, 6)
    ch.has_title = False
    ch.has_legend = False
    ch.value_axis.minimum_scale = 92
    ch.value_axis.maximum_scale = 100
    ch.value_axis.major_unit = 2
    ch.value_axis.major_tick_mark = XL_TICK_MARK.NONE
    ch.category_axis.major_tick_mark = XL_TICK_MARK.NONE
    ch.category_axis.tick_label_position = XL_TICK_LABEL_POSITION.NONE
    ch.value_axis.major_gridlines.format.line.color.rgb = RGBColor(0xEE, 0xF2, 0xEF)
    ch.value_axis.format.line.color.rgb = EDGE
    ch.category_axis.format.line.color.rgb = EDGE
    ser = ch.series[0]
    ser.smooth = False
    ser.format.line.color.rgb = GREEN
    ser.format.line.width = Pt(1.6)
    text(sh, CX + 0.16, 4.02, 4.8, 0.20,
         f"最好 {max(acc):.2f}% · 最低 {min(acc):.2f}% · 最终 {acc[-1]:.2f}%", size=7.5,
         color=SUB)

    # ② 混淆矩阵
    rect(sh, 7.50, 2.46, 5.36, 1.92, fill=WHITE, line=EDGE, lw=1.0, radius=0.03)
    text(sh, 7.66, 2.52, 5.0, 0.22, "② 混淆矩阵（39 类，归一化）", size=9, bold=True,
         color=INK)
    cm = run_dir / "confusion_matrix_normalized.png"
    if cm.exists():
        pic(sh, cm, 8.05, 2.72, 1.95, 1.58)
    text(sh, 10.20, 2.80, 2.6, 0.60, "对角线明显、非对角线几乎无颜色，说明类间不混淆",
         size=8, color=SUB, line_spacing=1.3)

    # ③ 自动化测试
    rect(sh, CX, 4.48, 5.10, 1.60, fill=WHITE, line=EDGE, lw=1.0, radius=0.03)
    text(sh, CX + 0.16, 4.54, 4.6, 0.22, "③ 自动化测试：全部通过", size=9, bold=True, color=INK)
    text(sh, CX + 0.16, 4.78, 1.7, 0.40, "321", size=22, bold=True, color=GREEN_D)
    text(sh, CX + 0.95, 4.86, 1.6, 0.24, "/ 321 通过", size=9, color=SUB)
    text(sh, CX + 0.16, 5.22, 2.2, 0.20, "单元测试 20 个 · 17.9 s", size=7.2, color=SUB)
    text(sh, CX + 0.16, 5.42, 2.2, 0.20, "失败 / 跳过 0 / 0", size=7.2, color=SUB)
    counts = [("unit", 89), ("widget", 50), ("system", 42), ("screenshots", 28),
              ("integration", 27), ("classroom", 10)]
    for i, (name, n) in enumerate(counts):
        y = 4.76 + i * 0.20
        text(sh, CX + 2.30, y, 1.15, 0.18, name, size=6.5, color=SUB)
        rect(sh, CX + 3.35, y + 0.03, 1.05 * n / 89, 0.10, fill=GREEN_M, radius=0.3)
        text(sh, CX + 4.45, y, 0.40, 0.18, str(n), size=6.5, color=SUB,
             align=PP_ALIGN.RIGHT)

    # ④ 真机实测
    rect(sh, 7.50, 4.48, 5.36, 1.60, fill=WHITE, line=EDGE, lw=1.0, radius=0.03)
    text(sh, 7.66, 4.54, 5.0, 0.22, "④ 真机实测：单帧耗时与四类置信度", size=9, bold=True,
         color=INK)
    text(sh, 7.66, 4.78, 5.1, 0.20, "360 帧均值 104 ms（最慢 122 ms）", size=7.2, color=SUB)
    demo = [("健康", 95), ("菜青虫", 92), ("菜青虫②", 88), ("霜霉病", 90), ("白菜螟", 87)]
    for i, (name, v) in enumerate(demo):
        x = 7.86 + i * 0.98
        h = 0.66 * v / 100
        rect(sh, x, 5.96 - h, 0.50, h, fill=GREEN_M, line=None,
             shape=MSO_SHAPE.RECTANGLE, radius=None)
        text(sh, x - 0.02, 5.96 - h + 0.05, 0.54, 0.18, f"{v}%", size=7, bold=True,
             color=GREEN_D, align=PP_ALIGN.CENTER)
        text(sh, x - 0.14, 5.10, 0.78, 0.18, name, size=7.2, color=SUB,
             align=PP_ALIGN.CENTER)


# ---------------------------------------------------------------- 第 13 页 精度可用性
def p13_summary(prs):
    s = new_page(prs, "端侧推理")
    header(s, "端侧推理：精度、可用性与作业闭环", "同一网络结构 · 唯一变量是训练数据")
    sh = s.shapes

    # 左：精度恢复
    rect(sh, CX, 1.46, 5.25, 4.10, fill=WHITE, line=EDGE, lw=1.0, radius=0.03)
    text(sh, CX + 0.18, 1.54, 4.9, 0.24, "① 精度恢复：降质训练把真实图传分布拉回来",
         size=9.5, bold=True, color=INK)
    text(sh, CX + 0.18, 1.78, 4.9, 0.20, "8300 张验证集 · 同一 YOLO11s-cls 结构，只换训练数据",
         size=7.2, color=SUB)

    cd = CategoryChartData()
    cd.categories = ["A·清晰", "A·480p", "B·清晰", "B·480p"]
    cd.add_series("准确率", (99.66, 72.90, 99.48, 99.08))
    gf = sh.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(CX + 0.12),
                      Inches(2.02), Inches(5.00), Inches(2.10), cd)
    ch = gf.chart
    chart_style(ch, 7.5)
    ch.has_title = False
    ch.has_legend = False
    ch.value_axis.minimum_scale = 60
    ch.value_axis.maximum_scale = 100
    ch.value_axis.major_unit = 10
    ch.value_axis.major_tick_mark = XL_TICK_MARK.NONE
    ch.category_axis.major_tick_mark = XL_TICK_MARK.NONE
    ch.category_axis.tick_label_position = XL_TICK_LABEL_POSITION.NONE
    ch.value_axis.major_gridlines.format.line.color.rgb = RGBColor(0xEE, 0xF2, 0xEF)
    ch.value_axis.format.line.color.rgb = EDGE
    ch.category_axis.format.line.color.rgb = EDGE
    plot = ch.plots[0]
    plot.gap_width = 110
    plot.has_data_labels = True
    dl = plot.data_labels
    dl.number_format = '0.0"%"'
    dl.number_format_is_linked = False
    dl.font.size = Pt(7.5)
    dl.font.bold = True
    for i, c in enumerate([RED, RED, GREEN, GREEN]):
        pt = ch.series[0].points[i]
        pt.format.fill.solid()
        pt.format.fill.fore_color.rgb = c

    text(sh, CX + 0.18, 4.20, 1.4, 0.40, "+26.18", size=20, bold=True, color=GREEN_D)
    text(sh, CX + 1.42, 4.30, 1.2, 0.22, "个百分点", size=8.5, color=SUB)
    text(sh, CX + 0.18, 4.62, 4.9, 0.40,
         "降质集：A 组 72.90% → B 组 99.08%；清晰集几乎没掉（99.66% → 99.48%），"
         "说明提升来自数据分布而非网络容量", size=7.5, color=SUB, line_spacing=1.25)
    text(sh, CX + 0.18, 5.20, 4.9, 0.20, "降质方式 σ=1.5 高斯噪声 + JPEG q=40 + 0.5 倍下采样",
         size=7, color=SUB)

    # 右上：端侧可用
    rect(sh, 7.62, 1.46, 5.24, 1.96, fill=WHITE, line=EDGE, lw=1.0, radius=0.03)
    text(sh, 7.80, 1.54, 4.9, 0.24, "② 端侧可用：能装、能跑、不卡界面", size=9.5,
         bold=True, color=INK)
    items = [("float32 · 20.96 MB", "全机型可加载", GREEN),
             ("fp16 版本 10.50 MB", "输入 float16，CPU 内核拒载，故不采用", RED),
             ("后台常驻 isolate", "推理全程独立，主线程不参与", GREEN_D),
             ("4 线程 · 104 ms/帧", "360 帧均值，帧间隔 0.62 s", GOLD)]
    for i, (head, body, color) in enumerate(items):
        y = 1.84 + i * 0.38
        text(sh, 7.80, y, 2.35, 0.20, head, size=8, bold=True, color=color)
        text(sh, 7.80, y + 0.18, 4.8, 0.18, body, size=7, color=SUB)

    # 右下：作业闭环
    rect(sh, 7.62, 3.56, 5.24, 2.00, fill=WHITE, line=EDGE, lw=1.0, radius=0.03)
    text(sh, 7.80, 3.64, 4.9, 0.24, "③ 作业闭环：从识别到数据回流", size=9.5,
         bold=True, color=INK)
    text(sh, 7.80, 3.88, 4.9, 0.20, "每一步都在 App 内落库，可追溯、可复核、可再训练",
         size=7, color=SUB)
    flow = ["识别", "复核", "处方", "喷洒", "归档", "回流"]
    for i, name in enumerate(flow):
        row, col = divmod(i, 3)
        x = 7.80 + col * 1.66
        y = 4.14 + row * 0.62
        sp = rect(sh, x, y, 1.30, 0.40, fill=GREEN_L, line=GREEN_M, lw=1.0, radius=0.10)
        shape_text(sp, name, size=8.5, bold=True, color=GREEN_D)
        if col < 2:
            line(sh, x + 1.32, y + 0.20, x + 1.64, y + 0.20, color=GREEN_M, lw=1.0,
                 arrow=True)
    line(sh, 11.85, 4.54, 11.85, 4.74, color=GREEN_M, lw=1.0, arrow=True)
    text(sh, 7.80, 5.42, 4.9, 0.18, "回流：现场复核结果与错例回到数据集，进入下一轮训练",
         size=6.8, color=SUB)

    rect(sh, CX, 5.90, CW, 0.42, fill=GREEN_D, line=None, radius=0.20)
    text(sh, CX + 0.24, 5.93, 9.4, 0.36, "从一张田间图，到可验证、可部署、可迭代的本地识别能力",
         size=12.5, bold=True, color=WHITE, anchor=MSO_ANCHOR.MIDDLE)


# ---------------------------------------------------------------- 复制源文件里的原生页
def copy_page(prs, idx, section):
    part, els = SNAP[idx]
    slide = prs.slides.add_slide(prs.slide_layouts[11])
    tree = slide.shapes._spTree
    for el in els:
        el2 = deepcopy(el)
        for blip in el2.iter(qn("a:blip")):
            rid = blip.get(qn("r:embed"))
            if rid:
                image_part = part.related_part(rid)
                blip.set(qn("r:embed"), slide.part.relate_to(image_part, RT.IMAGE))
        tree.append(el2)

    # 旧栏目块删掉，按新规范重画
    for shp in list(slide.shapes):
        try:
            if abs(shp.left / 914400 - 0.10) < 0.06 and abs(shp.width / 914400 - 1.81) < 0.12:
                shp._element.getparent().remove(shp._element)
        except TypeError:
            pass
    k = SECTIONS.index(section)
    for i, name in enumerate(SECTIONS):
        sp = rect(slide.shapes, 0.10, TAB_Y[i], 1.81, 0.66,
                  fill=TAB_ON if i == k else GRAY_T, radius=0.12)
        shape_text(sp, name, size=18, bold=True, color=WHITE)
    return slide


# ---------------------------------------------------------------- 主流程
def build():
    global TEMPLATE, SRC_PART, TAGS, SRC_PRS
    prs = Presentation(SRC)
    TAGS = (qn("p:sp"), qn("p:grpSp"), qn("p:pic"), qn("p:graphicFrame"),
            qn("p:cxnSp"))
    for i in (0, 8, 10, 17, 18, 19):
        snapshot(prs, i)
    SRC_PART, els0 = SNAP[0]
    TEMPLATE = [els0[i] for i in (0, 1, 2, 10)]

    id_list = prs.slides._sldIdLst
    for sld in list(id_list):
        prs.part.drop_rel(sld.rId)
        id_list.remove(sld)

    prepare_assets()

    p1_selection(prs)
    p2_geometry(prs)
    p3_blur(prs)
    p4_degrade(prs)
    p5_ab(prs)
    copy_page(prs, 8, "模型训练")
    p7_loop(prs)
    copy_page(prs, 10, "模型转换")
    p9_convert(prs)
    p10_budget(prs)
    p11_infer(prs)
    p12_metrics(prs)
    p13_summary(prs)
    copy_page(prs, 17, "模型训练")
    copy_page(prs, 18, "模型训练")
    copy_page(prs, 19, "模型训练")

    # 重排 id，避免重复
    for s in prs.slides:
        for i, c in enumerate(s.shapes._spTree.iter(qn("p:cNvPr"))):
            c.set("id", str(i + 1))

    prs.save(OUT)
    print("saved", OUT, len(prs.slides), "slides")


if __name__ == "__main__":
    build()
