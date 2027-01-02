# -*- coding: utf-8 -*-
"""
============================================================
 
============================================================
   ④ py -3.12 demo.py                
   ⑤ py -3.12
   ⑥ from eval_lib import evaluate
   ⑦ evaluate("models/A.pt", "A")     
   ⑧ evaluate("models/A.pt", "B")     
   ⑨ evaluate("models/B.pt", "B")     
   ⑩ exit()                           

 
============================================================
"""
import os
import glob
import shutil
import cv2
import numpy as np

SRC = "samples"          # 原图（39 类 × 8 张 = 312 张）
A, B = "A", "B"          # 两个实验文件夹


# ---------------- 工具函数（已写好，不用动） ----------------
def read_img(path):
    """读图，兼容中文路径"""
    return cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)


def save_jpg(path, img, quality=40):
    """存成 JPEG，兼容中文路径；quality 就是压缩质量"""
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, quality])
    buf.tofile(path)


# ============================================================

#        os.makedirs(A, exist_ok=True)
#        os.makedirs(B, exist_ok=True)
# ============================================================
pass





# ============================================================

#        shutil.copytree(SRC, A, dirs_exist_ok=True)
#        shutil.copytree(SRC, B, dirs_exist_ok=True)
# ============================================================
pass




# ============================================================
# 
#        img = cv2.GaussianBlur(img, (5, 5), 1.5)   # 一次高斯模糊
#        save_jpg(p, img, 40)                       # 一次 JPEG 压缩，质量 40
#    （对应实验里的固定降质参数：σ = 1.5、JPEG 40）
# ============================================================
for p in sorted(glob.glob(B + "/*/*")):
    img = read_img(p)
    pass
    #一次高斯模糊

    




    


# ---------------- 结果自检（不用改） ----------------
print("A 文件夹图片数：", len(glob.glob(A + "/*/*")))
print("B 文件夹图片数：", len(glob.glob(B + "/*/*")))
print("完成。下一步输入：py -3.12   然后 from eval_lib import evaluate")


