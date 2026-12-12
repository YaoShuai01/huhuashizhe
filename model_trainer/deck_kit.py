# -*- coding: utf-8 -*-
"""原生可编辑 PPT 的公共版式层（python-pptx）

所有元素都是 PowerPoint 原生对象：形状、文本框、图表、表格、连接线。
不贴整页图，改字改数改颜色都在 PPT 里直接做。
"""

from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

FONT = "Microsoft YaHei"

INK = RGBColor(0x1F, 0x2A, 0x24)
SUB = RGBColor(0x66, 0x75, 0x6C)
GREEN = RGBColor(0x2E, 0x9E, 0x5B)
GREEN_D = RGBColor(0x1B, 0x6B, 0x3D)
GREEN_L = RGBColor(0xEA, 0xF6, 0xEF)
GREEN_M = RGBColor(0x7F, 0xC8, 0xA0)
RED = RGBColor(0xD6, 0x45, 0x45)
RED_L = RGBColor(0xFB, 0xEC, 0xEC)
GOLD = RGBColor(0xB8, 0x86, 0x0B)
GOLD_L = RGBColor(0xFD, 0xF6, 0xE3)
BLUE = RGBColor(0x3D, 0x7B, 0xD6)
BLUE_L = RGBColor(0xEC, 0xF2, 0xFC)
EDGE = RGBColor(0xDC, 0xE6, 0xDF)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
PALE = RGBColor(0xB9, 0xDC, 0xC5)

SW = 13.333
SH = 7.5

TABS = ["总体设计", "飞控自研", "手机直控", "社区互联", "病虫识别", "精准喷药"]


def _font(run, size, bold=False, color=INK, name=FONT):
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color
    run.font.name = name
    rpr = run._r.get_or_add_rPr()
    for tag in ("a:ea", "a:cs"):
        el = rpr.find(qn(tag))
        if el is None:
            el = rpr.makeelement(qn(tag), {})
            rpr.append(el)
        el.set("typeface", name)


def text(shapes, x, y, w, h, content, size=10, bold=False, color=INK,
         align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, line_spacing=1.0, space_after=0):
    """content: str 或 [(文字, {size,bold,color}), ...] 或 [段落列表]"""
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
        if space_after:
            p.space_after = Pt(space_after)
        runs = item if isinstance(item, list) else [(item, {})]
        for txt, st in runs:
            r = p.add_run()
            r.text = txt
            _font(r, st.get("size", size), st.get("bold", bold),
                  st.get("color", color), st.get("name", FONT))
    return box


def rect(shapes, x, y, w, h, fill=WHITE, line=EDGE, lw=0.75, radius=None,
         shape=MSO_SHAPE.ROUNDED_RECTANGLE, shadow=False):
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
    sp.shadow.inherit = shadow
    sp.text_frame.word_wrap = True
    sp.text_frame.margin_left = 0
    sp.text_frame.margin_right = 0
    sp.text_frame.margin_top = 0
    sp.text_frame.margin_bottom = 0
    return sp


def shape_text(sp, content, size=10, bold=False, color=INK,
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


def line(shapes, x1, y1, x2, y2, color=EDGE, lw=1.0, dash=None, arrow=False):
    from pptx.enum.shapes import MSO_CONNECTOR

    conn = shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1),
                                Inches(x2), Inches(y2))
    conn.line.color.rgb = color
    conn.line.width = Pt(lw)
    if dash:
        from pptx.enum.dml import MSO_LINE_DASH_STYLE
        conn.line.dash_style = MSO_LINE_DASH_STYLE.DASH
    if arrow:
        ln = conn.line._get_or_add_ln()
        tail = ln.makeelement(qn("a:tailEnd"), {"type": "triangle", "w": "med", "len": "med"})
        ln.append(tail)
    return conn


def page(prs, title, subtitle="", section="病虫识别", page_no=None):
    """新建一页：绿色页眉 + 顶栏导航 + 标题 + 页码"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    sh = slide.shapes

    rect(sh, 0, 0, SW, 0.72, fill=GREEN, line=None, shape=MSO_SHAPE.RECTANGLE)
    rect(sh, 0.30, 0.13, 3.05, 0.46, fill=GREEN_D, line=None, radius=0.18)
    box = sh.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.30), Inches(0.13),
                       Inches(3.05), Inches(0.46))
    box.fill.solid()
    box.fill.fore_color.rgb = GREEN_D
    box.line.fill.background()
    box.adjustments[0] = 0.18
    shape_text(box, [[("二、技能链路", {"size": 15, "bold": True, "color": WHITE}),
                      ("    病虫识别", {"size": 11, "color": PALE})]])

    x = 4.0
    for i, tab in enumerate(TABS):
        active = tab == section
        w = 1.32 if active else 1.18
        text(sh, x, 0.22, w, 0.30, tab, size=11.5 if active else 10.5,
             bold=active, color=WHITE if active else PALE, align=PP_ALIGN.CENTER)
        if i < len(TABS) - 1:
            text(sh, x + w, 0.22, 0.16, 0.30, "|", size=10, color=PALE,
                 align=PP_ALIGN.CENTER)
        x += w + 0.16
        if i == 0:
            x -= 0.10

    text(sh, 0.45, 0.92, 9.6, 0.42, title, size=21, bold=True, color=INK)
    if subtitle:
        text(sh, 0.45, 1.36, 12.4, 0.28, subtitle, size=10, color=SUB)

    line(sh, 0.45, 7.12, 12.88, 7.12, color=EDGE, lw=0.9)
    if page_no is not None:
        text(sh, 12.2, 7.16, 0.7, 0.24, f"{page_no:02d}", size=9, color=SUB,
             align=PP_ALIGN.RIGHT)
    return slide


def kpi(sh, x, y, w, h, value, label, note, color, face):
    rect(sh, x, y, w, h, fill=face, line=EDGE, radius=0.10)
    text(sh, x + 0.20, y + 0.14, w - 0.4, 0.46, value, size=24, bold=True, color=color)
    text(sh, x + 0.20, y + 0.60, w - 0.4, 0.26, label, size=9.5, bold=True, color=INK)
    text(sh, x + 0.20, y + h - 0.38, w - 0.4, 0.24, note, size=8, color=SUB)


def badge(sh, x, y, num, color=GREEN, d=0.26):
    sp = sh.add_shape(MSO_SHAPE.OVAL, Inches(x), Inches(y), Inches(d), Inches(d))
    sp.fill.solid()
    sp.fill.fore_color.rgb = color
    sp.line.fill.background()
    shape_text(sp, str(num), size=8, bold=True, color=WHITE)


def card_title(sh, x, y, num, title, sub="", color=GREEN):
    badge(sh, x, y, num, color)
    text(sh, x + 0.36, y + 0.02, 3.4, 0.26, title, size=11.5, bold=True, color=INK)
    if sub:
        text(sh, x, y + 0.34, 4.6, 0.24, sub, size=8.5, color=SUB)
