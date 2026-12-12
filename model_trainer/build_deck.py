# -*- coding: utf-8 -*-
"""把七张报告图装配成「病虫识别」章节 PPT（16:9 整页铺图）

用法：python build_deck.py
输出：云端田哨_病虫识别_图表版.pptx
"""

from pathlib import Path

from pptx import Presentation
from pptx.util import Inches

BASE = Path(__file__).resolve().parent
OUT = BASE / "runs" / "convert_exp"
DEST = BASE.parent / "云端田哨_病虫识别_图表版.pptx"

SLIDES = [
    ("章节封面_病虫识别.png", "封面",
     "这一章讲病虫识别：先讲清楚为什么难，再讲我们怎么解决、拿什么证明。"),
    ("三大约束报告图.png", "任务分析",
     "三个约束：图传 640×480、航高 1 米、60 度视场，3 毫米病斑落到图上只有 1.66 个像素，"
     "再缩到模型输入只剩 0.83 像素。第二是分布错位，清晰集 99.66%，图传集直接掉到 72.90%。"
     "第三是端侧约束，fp16 版本装得下但加载不了，最后选 float32。"),
    ("数据闭环报告图.png", "数据闭环",
     "四步闭环：识别即入库、低置信按 0.5 阈值拦在库外、数据集 127404 张训练 8300 张验证、"
     "13 轮训练后用 A/B 工具验证再发版。"),
    ("端侧推理指标报告图.png", "训练与验证",
     "训练 100 轮终值 99.90%，第 2 轮起就稳在 99% 以上；39 类混淆矩阵对角线基本全满；"
     "flutter test 321 项全部通过，17 秒。"),
    ("模型转换实验报告图.png", "模型转换",
     "PyTorch 到 ONNX 到 TFLite，5 张验证图三条链路 top-1 全部一致，39 维概率向量最大偏差 2.9e-16。"
     "真机上 GPU 和 NNAPI 都不可用，日志里有完整降级原因。"),
    ("端侧推理实验报告图.png", "端侧推理",
     "输出先判总和：接近 1 直接用，不接近就补算稳定 softmax。如果直接把原始分数当概率，"
     "置信度会显示成 4113%，0.5 的采集阈值等于作废。异常按请求 ID 回包，不会把主线程挂死。"),
    ("帧预算与调度报告图.png", "性能预算",
     "60 fps 意味着 16.7 毫秒一帧，推理要 104 毫秒，是预算的 6 倍多。所以我们不是每帧都推理，"
     "而是 600 毫秒采样一次，推理放在常驻 isolate 里，主线程只渲染。"),
    ("端侧推理成果闭环图.png", "成果闭环",
     "最后收口：同一网络结构，只换训练数据，降质集从 72.90% 回到 99.08%，提升 26.18 个百分点。"
     "端侧 20.96 MB、104 毫秒、离线可用，形成完整闭环。"),
]


def main():
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    for name, title, note in SLIDES:
        img = OUT / name
        if not img.exists():
            raise FileNotFoundError(f"缺少图片: {img}")
        slide = prs.slides.add_slide(blank)
        slide.shapes.add_picture(str(img), 0, 0,
                                 width=prs.slide_width, height=prs.slide_height)
        slide.notes_slide.notes_text_frame.text = note

    prs.save(DEST)
    print(f"已生成: {DEST}")
    print(f"  共 {len(prs.slides.__iter__.__self__._sldIdLst)} 页")


if __name__ == "__main__":
    main()
