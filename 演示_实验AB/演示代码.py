# -*- coding: utf-8 -*-
"""
============================================================
 云端田哨 · 现场演示代码（边讲边打）
============================================================
 运行位置：本文件夹（演示_实验AB）
 目录里应有：样本\（312 张原图，39 类 × 8 张）、模型\（两个 .pt）

 台上顺序（和稿子一一对应）：
   ① 建两个实验文件夹 A、B            → 你打 2 行
   ② 把训练原图分别拷进 A 和 B        → 你打 2 行
   ③ 对 B 里的图：高斯模糊 + JPEG 压缩 → 你打 2 行
   ④ 运行本文件                       → 终端输入：python 演示代码.py
   ⑤ 打开实验平台                     → 终端输入：python 平台.py

 小提示：
   · 每处 pass 就是留给你的空位；打完代码后 pass 留着删掉都行（留着也不报错）
   · 要打的内容都写在「照抄」注释里，照着敲即可，最多 6 行
============================================================
"""
import os
import glob
import shutil
import cv2
import numpy as np

SRC = "样本"          # 原图（39 类 × 8 张 = 312 张）
A, B = "实验A", "实验B"


# ---------------- 工具函数（已写好，不用动） ----------------
def read_img(path):
    """读图，兼容中文路径"""
    return cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)


def save_jpg(path, img, quality=40):
    """存成 JPEG，兼容中文路径；quality 就是压缩质量"""
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, quality])
    buf.tofile(path)


# ============================================================
# ① 建两个实验文件夹
#    照抄这两行：
#        os.makedirs(A, exist_ok=True)
#        os.makedirs(B, exist_ok=True)
# ============================================================
pass
os.makedirs(A, exist_ok=True)#存放清晰图
os.makedirs(B, exist_ok=True)#存放模糊图


# ============================================================
# ② 把训练原图分别拷进 A 和 B（连类别子文件夹一起拷）
#    照抄这两行：
#        shutil.copytree(SRC, A, dirs_exist_ok=True)
#        shutil.copytree(SRC, B, dirs_exist_ok=True)
# ============================================================
pass
shutil.copytree(SRC, A, dirs_exist_ok=True)#拷贝清晰图
shutil.copytree(SRC, B, dirs_exist_ok=True)#拷贝模糊图


# ============================================================
# ③ 对 B 里的每张图做一次降质：高斯模糊 + JPEG 压缩
#    循环已经写好，你只在 for 里面补两行（注意缩进 4 个空格）：
#        img = cv2.GaussianBlur(img, (5, 5), 1.5)   # 一次高斯模糊
#        save_jpg(p, img, 40)                       # 一次 JPEG 压缩，质量 40
#    （这两行对应实验里的固定降质参数：σ = 1.5、JPEG 40）
# ============================================================
for p in sorted(glob.glob(B + "/*/*")):
    img = read_img(p)
    pass


# ---------------- 结果自检（不用改） ----------------
print("A 文件夹图片数：", len(glob.glob(A + "/*/*")))
print("B 文件夹图片数：", len(glob.glob(B + "/*/*")))
print("完成。下一步在终端执行：python 平台.py")
