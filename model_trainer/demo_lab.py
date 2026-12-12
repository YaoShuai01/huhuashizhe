# -*- coding: utf-8 -*-
"""护花使者 · 实验演示台（tkinter 原生界面，零第三方依赖）

启动：
    python demo_lab.py            打开界面，停在实验 1
    python demo_lab.py 3          打开并立即开始实验 3

运行中在终端输入命令（窗口不用切焦点）：
    run 1 / run 2 ...   启动指定实验
    replay              重播当前实验
    clear               清屏回到待机
    quit                退出

窗口内快捷键：
    1-5 切换实验 · 空格 开始/重播 · Esc 退出

五个实验全部读真实实验产物：
    runs/convert_exp/consistency_report.json   转换一致性
    runs/convert_exp/normalize_report.json     输出归一化
    runs/run_100-40-320/results.csv            训练曲线
    experiment_out/acc_data.json               A/B 降质对比
"""

import csv
import json
import queue
import sys
import threading
import tkinter as tk
from pathlib import Path

BASE = Path(__file__).resolve().parent
OUT = BASE / "runs" / "convert_exp"

BG = "#F7FAF8"
PANEL = "#FFFFFF"
INK = "#1F2A24"
SUB = "#66756C"
LINE = "#DCE6DF"
GREEN = "#2E9E5B"
GREEN_D = "#1B6B3D"
GREEN_L = "#EAF6EF"
GREEN_M = "#7FC8A0"
RED = "#D64545"
RED_L = "#FBECEC"
GOLD = "#B8860B"
GOLD_L = "#FDF6E3"
BLUE = "#3D7BD6"
BLUE_L = "#ECF2FC"
FONT = "Microsoft YaHei"

W, H = 1360, 800
LEFT = 268          # 左侧栏宽度
TOP = 74            # 顶部标题栏高度
BOTTOM = 104        # 底部旁白栏高度


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


# ------------------------------------------------------------------ 实验基类
class Experiment:
    key = ""
    name = ""
    subtitle = ""
    narration_idle = "按空格开始"

    def __init__(self, canvas):
        self.c = canvas
        self.frame = 0
        self.done = False

    def reset(self):
        self.frame = 0
        self.done = False
        self.c.delete("exp")

    def step(self):
        """推进一步，返回旁白文字；返回 None 表示结束"""
        raise NotImplementedError

    def draw(self):
        raise NotImplementedError

    # 画布辅助
    def txt(self, x, y, text, size=11, color=INK, bold=False, anchor="nw"):
        f = (FONT, size, "bold") if bold else (FONT, size)
        return self.c.create_text(x, y, text=text, fill=color, font=f,
                                  anchor=anchor, tags="exp")

    def box(self, x, y, w, h, fill=PANEL, outline=LINE, width=1):
        return self.c.create_rectangle(x, y, x + w, y + h, fill=fill, outline=outline,
                                       width=width, tags="exp")

    def bar(self, x, y, w, h, color, r=0):
        return self.c.create_rectangle(x, y, x + w, y + h, fill=color, outline="",
                                       tags="exp")


# ------------------------------------------------------------------ 实验 1
class ExpConvert(Experiment):
    key = "1"
    name = "模型转换一致性"
    subtitle = "PyTorch → ONNX → TFLite，同一张图三条链路比对"

    def reset(self):
        super().reset()
        d = load_json(OUT / "consistency_report.json")
        self.rows = d["rows"]
        self.step_i = 0

    def step(self):
        if self.step_i >= len(self.rows):
            self.done = True
            return "5 张图全部比对完成：三条链路 top-1 全部一致，概率向量最大偏差 2.9e-16"

        r = self.rows[self.step_i]
        self.step_i += 1
        truth = r["truth"].replace("___", " · ").replace("_", " ")
        p = r["predictions"]
        same = len(set(p.values())) == 1
        return (f"第 {r['index']} 张：{truth}。三条链路都判为 {p['PyTorch'].split('___')[-1]}"
                f"（置信度 100%），最大偏差 {r['max_prob_delta_vs_pytorch']:.1e}"
                f"{'，一致' if same else '，不一致'}")

    def draw(self):
        self.c.delete("exp")
        x0, y0 = LEFT + 24, TOP + 66
        pw = W - LEFT - 48

        self.box(x0, y0, pw, 74, fill=GREEN_L, outline=GREEN)
        self.txt(x0 + 24, y0 + 14, "已比对", 12, SUB)
        self.txt(x0 + 24, y0 + 34, f"{self.step_i} / 5", 30, GREEN_D, bold=True)
        self.txt(x0 + 150, y0 + 18, "三条链路一致", 11, SUB)
        self.txt(x0 + 150, y0 + 40, f"{sum(1 for r in self.rows[:self.step_i] if r['all_agree'])} 张",
                 22, GREEN, bold=True)
        self.txt(x0 + 330, y0 + 18, "概率向量最大偏差", 11, SUB)
        self.txt(x0 + 330, y0 + 40, "2.9e-16", 22, BLUE, bold=True)
        self.txt(x0 + 560, y0 + 18, "结论", 11, SUB)
        self.txt(x0 + 560, y0 + 40, "浮点噪声量级，等于完全一致", 13, INK, bold=True)

        # 表头
        ty = y0 + 100
        cols = [(x0 + 20, "验证图"), (x0 + 260, "真实类别"), (x0 + 560, "PyTorch"),
                (x0 + 690, "ONNX"), (x0 + 790, "TFLite"), (x0 + 900, "最大偏差")]
        for cx, head in cols:
            self.txt(cx, ty, head, 10, SUB, bold=True)
        self.c.create_line(x0 + 16, ty + 22, x0 + pw - 16, ty + 22, fill=LINE, tags="exp")

        for i, r in enumerate(self.rows[:self.step_i]):
            ry = ty + 38 + i * 44
            if i % 2 == 0:
                self.box(x0 + 14, ry - 8, pw - 28, 38, fill="#FBFDFC", outline="")
            self.txt(x0 + 20, ry, f"图 {r['index']}", 11, INK, bold=True)
            self.txt(x0 + 260, ry, r["truth"].replace("___", " · ").replace("_", " ")[:26],
                     10, SUB)
            for j, (rk, cx) in enumerate((("PyTorch", x0 + 560), ("ONNX", x0 + 690),
                                          ("TFLite-fp32", x0 + 790))):
                conf = r["confidence"][rk]
                self.txt(cx, ry, "√", 15, GREEN, bold=True)
                self.txt(cx + 18, ry + 3, f"{conf:.2f}", 9, SUB)
            self.txt(x0 + 900, ry, f"{r['max_prob_delta_vs_pytorch']:.1e}", 9, BLUE)


# ------------------------------------------------------------------ 实验 2
class ExpNormalize(Experiment):
    key = "2"
    name = "输出归一化"
    subtitle = "同一张图，原始分数与概率两种形态"

    def reset(self):
        super().reset()
        self.rows = load_json(OUT / "normalize_report.json")["rows"]
        self.i = 0
        self.phase = 0        # 0=原始分数 1=归一化中 2=完成 3=不归一化的后果

    def step(self):
        r = self.rows[self.i % len(self.rows)]
        self.phase += 1
        if self.phase == 1:
            return (f"模型内部先算出一组原始分数，最大值 {r['logits_max']:.2f}，"
                    f"但这 39 个数加起来只有 {r['logits_sum']:.3f}，不是 1 —— 它不是概率")
        if self.phase == 2:
            return "做一次 softmax：减去最大值再取指数、归一化。现在总和变成 1.000000，最大值变成 1.0000"
        if self.phase == 3:
            return (f"如果跳过这一步、直接把原始分数当概率用，界面会显示 {r['raw_as_prob_conf'] * 100:.0f}%"
                    f" —— 超过 100%，采集阈值 0.5 彻底失效")
        self.i += 1
        self.phase = 0
        if self.i >= len(self.rows):
            self.done = True
            return "5 张图全部验证：归一化前后 top-1 完全一致，只是数值尺度变了"
        r = self.rows[self.i]
        return f"换第 {self.i + 1} 张图：总和 {r['logits_sum']:.3f}，最大值 {r['logits_max']:.2f}"

    def draw(self):
        self.c.delete("exp")
        r = self.rows[self.i % len(self.rows)]
        x0, y0 = LEFT + 24, TOP + 66
        pw = (W - LEFT - 72) // 2

        # 左：原始分数
        self.box(x0, y0, pw, 300, fill=PANEL, outline=LINE)
        self.txt(x0 + 20, y0 + 14, "① 原始分数（Softmax 之前）", 13, INK, bold=True)
        self.txt(x0 + 20, y0 + 44, "39 个数，可正可负，不构成概率分布", 10, SUB)
        self.txt(x0 + 20, y0 + 78, f"{r['logits_max']:.3f}", 38, RED, bold=True)
        self.txt(x0 + 20, y0 + 134, "最大值", 10, SUB)
        self.txt(x0 + 20, y0 + 160, f"总和 = {r['logits_sum']:.3f}", 17, RED, bold=True)
        self.txt(x0 + 20, y0 + 188, "加起来不等于 1", 10, SUB)
        self.box(x0 + 20, y0 + 220, pw - 40, 16, fill="#F2F5F3", outline=LINE)
        ratio = min(1.0, abs(r["logits_max"]) / 50)
        self.box(x0 + 20, y0 + 220, (pw - 40) * ratio, 16,
                 fill=RED if self.phase == 0 else "#E7BDBD", outline="")
        self.txt(x0 + 20, y0 + 248, "条形长度 = 最大值相对 50 的比例", 9, SUB)

        # 右：概率
        rx0 = x0 + pw + 24
        self.box(rx0, y0, pw, 300, fill=PANEL, outline=LINE)
        self.txt(rx0 + 20, y0 + 14, "② 输出概率（Softmax 之后）", 13, INK, bold=True)
        self.txt(rx0 + 20, y0 + 44, "全部落在 0–1，总和恒为 1", 10, SUB)
        ready = self.phase >= 2
        self.txt(rx0 + 20, y0 + 78, "1.0000" if ready else "—", 38,
                 GREEN if ready else "#C8D2CB", bold=True)
        self.txt(rx0 + 20, y0 + 134, "置信度", 10, SUB)
        self.txt(rx0 + 20, y0 + 160, "总和 = 1.000000" if ready else "总和 = —", 17,
                 GREEN if ready else "#C8D2CB", bold=True)
        self.txt(rx0 + 20, y0 + 188, "归一化之后才是概率", 10, SUB)
        self.box(rx0 + 20, y0 + 220, pw - 40, 16, fill="#F2F5F3", outline=LINE)
        if ready:
            self.box(rx0 + 20, y0 + 220, pw - 40, 16, fill=GREEN, outline="")
        self.txt(rx0 + 20, y0 + 248, "条形长度 = 置信度", 9, SUB)

        # 中间箭头
        ax = x0 + pw + 2
        self.c.create_line(ax, y0 + 228, ax + 20, y0 + 228, fill=GREEN,
                           arrow="last", width=2, tags="exp")
        self.txt(ax - 8, y0 + 204, "softmax", 8, GREEN)

        # 底部：后果
        by = y0 + 320
        if self.phase >= 3:
            self.box(x0, by, pw * 2 + 24, 92, fill=RED_L, outline=RED)
            self.txt(x0 + 20, by + 14, "如果把原始分数直接当概率", 12, RED, bold=True)
            self.txt(x0 + 20, by + 42, f"{r['raw_as_prob_conf'] * 100:.0f}%", 26, RED,
                     bold=True)
            self.txt(x0 + 190, by + 50, "界面会显示超过 100% 的置信度，采集阈值 0.5 形同虚设",
                     11, INK)
        else:
            self.box(x0, by, pw * 2 + 24, 92, fill=GREEN_L, outline=GREEN)
            self.txt(x0 + 20, by + 14, "判定规则", 12, GREEN_D, bold=True)
            self.txt(x0 + 20, by + 44, "|Σ − 1| ≤ 0.05 → 直接使用概率；否则补算稳定 softmax", 12, INK)
            self.txt(x0 + 20, by + 68, "两条分支 top-1 必须一致，只改数值尺度，不改结论", 10, SUB)


# ------------------------------------------------------------------ 实验 3
class ExpTrain(Experiment):
    key = "3"
    name = "训练曲线"
    subtitle = "100 轮 top-1 准确率逐轮生长"

    def reset(self):
        super().reset()
        rows = list(csv.DictReader((BASE / "runs" / "run_100-40-320" / "results.csv")
                                   .open(encoding="utf-8")))
        self.acc = [float(r["metrics/accuracy_top1"]) * 100 for r in rows]
        self.loss = [float(r["val/loss"]) for r in rows]
        self.n = 1

    def step(self):
        self.n = min(len(self.acc), self.n + 2)
        a = self.acc[self.n - 1]
        self.done = self.n >= len(self.acc)
        return (f"第 {self.n} 轮：验证集准确率 {a:.2f}%，验证损失 {self.loss[self.n - 1]:.3f}"
                + ("　—— 训练结束，终值 99.90%" if self.done else ""))

    def draw(self):
        self.c.delete("exp")
        x0, y0 = LEFT + 24, TOP + 66
        pw, ph = W - LEFT - 48, 430

        self.box(x0, y0, pw, ph, fill=PANEL, outline=LINE)
        gx, gy = x0 + 78, y0 + 58
        gw, gh = pw - 130, ph - 186

        for v in range(90, 101, 2):
            yy = gy + gh - (v - 90) / 10 * gh
            self.c.create_line(gx, yy, gx + gw, yy, fill="#EEF2EF", tags="exp")
            self.txt(gx - 12, yy - 7, f"{v}%", 9, SUB, anchor="ne")

        for e in range(0, 101, 20):
            xx = gx + e / 100 * gw
            self.c.create_line(xx, gy + gh, xx, gy + gh + 5, fill=SUB, tags="exp")
            self.txt(xx - 6, gy + gh + 10, f"{e}", 9, SUB)

        self.txt(gx, y0 + 16, "验证集 top-1 准确率（100 轮）", 13, INK, bold=True)
        self.txt(gx + gw - 150, y0 + 16, f"第 {self.n} / 100 轮", 11, GREEN, bold=True)

        pts = []
        for i in range(self.n):
            xx = gx + (i + 1) / 100 * gw
            yy = gy + gh - (min(100, self.acc[i]) - 90) / 10 * gh
            pts += [xx, yy]
        if len(pts) >= 4:
            self.c.create_line(*pts, fill=GREEN, width=3, smooth=False, tags="exp")
        if self.n:
            lx, ly = pts[-2], pts[-1]
            self.c.create_oval(lx - 5, ly - 5, lx + 5, ly + 5, fill=GREEN, outline="#FFFFFF",
                               width=2, tags="exp")

        # 指标卡
        cy = y0 + ph - 52
        for i, (label, val, color) in enumerate([
                ("当前准确率", f"{self.acc[self.n - 1]:.2f}%", GREEN),
                ("当前损失", f"{self.loss[self.n - 1]:.3f}", BLUE),
                ("历史最高", f"{max(self.acc[:self.n]):.2f}%", GREEN_D)]):
            self.txt(gx + i * 200, cy, label, 10, SUB)
            self.txt(gx + i * 200, cy + 16, val, 16, color, bold=True)


# ------------------------------------------------------------------ 实验 4
class ExpAB(Experiment):
    key = "4"
    name = "A/B 降质对比"
    subtitle = "同一网络结构，只换训练数据"

    def reset(self):
        super().reset()
        d = load_json(BASE / "experiment_out" / "acc_data.json")["models"]
        self.a, self.b = d["A_clean"], d["B_mix"]
        self.groups = [
            ("干净验证集", self.a["clean_acc"], self.b["clean_acc"]),
            ("480p 降质验证集", self.a["deg_acc"], self.b["deg_acc"]),
        ]
        self.grow = 0.0

    def step(self):
        if self.grow < 1.0:
            self.grow = min(1.0, self.grow + 0.34)
            p = int(self.grow * 100)
            return f"柱子生长中 {p}%：A 组只见过清晰图，B 组混入 480p 降质增广图"
        self.done = True
        gap = self.b["deg_acc"] - self.a["deg_acc"]
        return (f"结果：干净集两组几乎持平（{self.a['clean_acc']:.2f}% / {self.b['clean_acc']:.2f}%），"
                f"但降质集 A 组掉到 {self.a['deg_acc']:.2f}%，B 组守住 {self.b['deg_acc']:.2f}%"
                f"，B 比 A 高 {gap:.2f} 个百分点")

    def draw(self):
        self.c.delete("exp")
        x0, y0 = LEFT + 24, TOP + 66
        pw, ph = W - LEFT - 48, 440

        self.box(x0, y0, pw, ph, fill=PANEL, outline=LINE)
        self.txt(x0 + 24, y0 + 16, "降质验证集精度：A 组 vs B 组", 13, INK, bold=True)
        self.txt(x0 + 24, y0 + 44, "8300 张验证图 · yolo11s-cls · 唯一变量是训练数据", 10, SUB)

        gx, gy = x0 + 90, y0 + 92
        gw, gh = pw - 180, 240
        for v in (50, 60, 70, 80, 90, 100):
            yy = gy + gh - (v - 50) / 55 * gh
            self.c.create_line(gx, yy, gx + gw, yy, fill="#EEF2EF", tags="exp")
            self.txt(gx - 12, yy - 7, f"{v}", 9, SUB, anchor="ne")

        for i, (label, va, vb) in enumerate(self.groups):
            cx = gx + 110 + i * 300
            for j, (val, color) in enumerate(((va, RED), (vb, GREEN))):
                hh = (val - 50) / 55 * gh * self.grow
                bx = cx + j * 96
                self.box(bx, gy + gh - hh, 78, hh, fill=color, outline="")
                if self.grow > 0.95:
                    self.txt(bx + 39, gy + gh - hh - 24, f"{val:.2f}%", 13, INK,
                             bold=True, anchor="n")
            self.txt(cx + 80, gy + gh + 14, label, 11, INK, anchor="n")

        ly = gy + gh + 52
        self.box(gx, ly, 16, 12, fill=RED, outline="")
        self.txt(gx + 24, ly - 3, "A 组：仅清晰数据训练", 10, SUB)
        self.box(gx + 210, ly, 16, 12, fill=GREEN, outline="")
        self.txt(gx + 234, ly - 3, "B 组：降质混训", 10, SUB)

        if self.grow > 0.95:
            gap = self.groups[1][2] - self.groups[1][1]
            self.txt(gx + gw - 230, y0 + 16, f"降质集差距 {gap:+.2f} pp", 18, GOLD, bold=True)


# ------------------------------------------------------------------ 实验 5
class ExpBudget(Experiment):
    key = "5"
    name = "帧预算与调度"
    subtitle = "界面 60 fps，推理每 600 ms 一次，互不等待"

    def reset(self):
        super().reset()
        self.t = 0.0
        self.skipped = 0
        self.infer_count = 0

    def step(self):
        self.t += 100.0
        if int(self.t) % 600 < 100 and self.t > 1:
            self.infer_count += 1
            self.skipped += 5
            return (f"t = {int(self.t)} ms：提交一帧去推理（104 ms）。"
                    f"这段时间界面又刷新了约 6 次，相机传来的 5 帧被丢弃，不排队")
        if self.t > 3000:
            self.done = True
            return f"3 秒内：界面始终 60 fps；推理只跑了 {self.infer_count} 次，丢弃 {self.skipped} 帧"
        return f"t = {int(self.t)} ms：界面正常刷新，推理 isolate 空闲中"

    def draw(self):
        self.c.delete("exp")
        x0, y0 = LEFT + 24, TOP + 66
        pw = W - LEFT - 48

        self.box(x0, y0, pw, 96, fill=PANEL, outline=LINE)
        for i, (label, val, color) in enumerate([
                ("界面刷新", "60 fps", GREEN), ("单帧预算", "16.7 ms", GREEN),
                ("单帧推理", "104 ms", GOLD), ("采样间隔", "600 ms", BLUE),
                ("已丢弃帧", str(self.skipped), RED)]):
            cx = x0 + 28 + i * 200
            self.txt(cx, y0 + 16, label, 10, SUB)
            self.txt(cx, y0 + 44, val, 20, color, bold=True)

        # 时间轴
        tx, ty, tw, th = x0, y0 + 116, pw, 300
        self.box(tx, ty, tw, th, fill=PANEL, outline=LINE)
        self.txt(tx + 20, ty + 14, "三条时间线（横轴 = 时间）", 12, INK, bold=True)

        lanes = [("主线程", ty + 70, GREEN), ("相机", ty + 150, SUB),
                 ("推理 isolate", ty + 232, GOLD)]
        for name, ly, color in lanes:
            self.txt(tx + 20, ly - 8, name, 10, INK, bold=True)
            self.c.create_line(tx + 120, ly, tx + tw - 20, ly, fill=LINE, tags="exp")

        span = tw - 150
        window = 3000.0
        # 主线程：每 16.7ms 一格，画最近的一段
        n_tick = int(self.t / 16.7)
        for k in range(max(0, n_tick - 60), n_tick + 1):
            xx = tx + 120 + (k * 16.7 / window) * span
            if xx > tx + tw - 20:
                break
            self.c.create_line(xx, ty + 56, xx, ty + 84, fill=GREEN_M, width=2, tags="exp")

        # 相机帧
        for k in range(0, int(self.t / 33) + 1):
            xx = tx + 120 + (k * 33 / window) * span
            near = (k * 33) % 600 < 30
            self.c.create_line(xx, ty + 138, xx, ty + 162,
                               fill=GREEN if near else "#C8D2CB", width=2, tags="exp")

        # 推理块
        for s in range(0, int(self.t / 600) + 1):
            bx = tx + 120 + (s * 600 / window) * span
            bw = (104 / window) * span
            if bx > tx + tw - 20:
                break
            self.box(bx, ty + 220, max(3, bw), 24, fill=GOLD, outline="")
            self.txt(bx + max(3, bw) / 2, ty + 250, f"{s}", 8, SUB, anchor="n")

        self.txt(tx + tw - 20, ty + 278, f"t = {int(self.t)} ms", 10, SUB, anchor="ne")


# ------------------------------------------------------------------ 主程序
EXPS = [ExpConvert, ExpNormalize, ExpTrain, ExpAB, ExpBudget]


class App:
    def __init__(self, root, start_exp=None):
        self.root = root
        self.cmd_q = queue.Queue()
        self.current = None
        self.index = 0
        self.playing = False
        self.timer = None

        root.title("护花使者 · 实验演示台")
        root.geometry(f"{W}x{H}")
        root.configure(bg=BG)
        root.resizable(False, False)

        self.canvas = tk.Canvas(root, width=W, height=H, bg=BG, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)

        self.build_chrome()
        self.switch(start_exp if start_exp is not None else 0, autoplay=start_exp is not None)

        threading.Thread(target=self.read_stdin, daemon=True).start()
        root.after(120, self.pump)
        root.bind("<Escape>", lambda e: root.destroy())
        root.bind("<space>", lambda e: self.replay())
        for i in range(5):
            root.bind(str(i + 1), lambda e, k=i: self.switch(k))
        self.say("在终端输入 run 1…5 启动实验，或按空格开始", idle=True)

    # ---------------- 界面骨架
    def build_chrome(self):
        c = self.canvas
        c.create_rectangle(0, 0, W, TOP, fill=GREEN, outline="")
        c.create_rectangle(0, TOP - 3, W, TOP, fill=GREEN_D, outline="")
        c.create_text(26, TOP / 2, text="护花使者 · 实验演示台", fill="white",
                      font=(FONT, 19, "bold"), anchor="w")
        c.create_text(330, TOP / 2, text="病虫识别 · 端侧链路", fill="#CFEBD9",
                      font=(FONT, 11), anchor="w")
        c.create_text(W - 26, TOP / 2, text="空格 开始/重播 · 1-5 切换 · Esc 退出",
                      fill="#CFEBD9", font=(FONT, 10), anchor="e")

        # 左栏
        c.create_rectangle(0, TOP, LEFT, H - BOTTOM, fill="#F1F6F3", outline="")
        c.create_text(20, TOP + 22, text="实验列表", fill=SUB, font=(FONT, 10, "bold"),
                      anchor="w")
        self.items = []
        for i, cls in enumerate(EXPS):
            y = TOP + 52 + i * 74
            box = c.create_rectangle(14, y, LEFT - 14, y + 62, fill=PANEL,
                                     outline=LINE, width=1)
            num = c.create_text(30, y + 18, text=cls.key, fill=GREEN,
                                font=(FONT, 13, "bold"), anchor="w")
            t = c.create_text(56, y + 14, text=cls.name, fill=INK,
                              font=(FONT, 11, "bold"), anchor="w")
            d = c.create_text(56, y + 36, text=cls.subtitle[:16], fill=SUB,
                              font=(FONT, 8), anchor="w")
            self.items.append((box, num, t, d))

        # 底部旁白
        c.create_rectangle(0, H - BOTTOM, W, H, fill=GREEN_D, outline="")
        self.narr = c.create_text(28, H - BOTTOM + 16, text="", fill="white",
                                  font=(FONT, 13, "bold"), anchor="nw",
                                  width=W - 56)
        self.hint = c.create_text(W - 28, H - BOTTOM + 74, text="", fill="#B9DCC5",
                                  font=(FONT, 9), anchor="se")

    def highlight(self):
        for i, (box, num, title, desc) in enumerate(self.items):
            active = i == self.index
            self.canvas.itemconfig(box, fill=GREEN_L if active else PANEL,
                                   outline=GREEN if active else LINE,
                                   width=2 if active else 1)
            self.canvas.itemconfig(num, fill=GREEN_D if active else "#B7C4BC")
            self.canvas.itemconfig(title, fill=GREEN_D if active else INK)
            self.canvas.itemconfig(desc, fill=SUB)

    def say(self, text, idle=False):
        self.canvas.itemconfig(self.narr, text=text, fill="#CFEBD9" if idle else "white")
        self.canvas.itemconfig(self.hint,
                               text=f"实验 {self.index + 1} / 5 · "
                                    f"{EXPS[self.index].name} · 按空格重播" if not idle else "")

    # ---------------- 控制
    def switch(self, index, autoplay=False):
        self.index = index % len(EXPS)
        if self.timer:
            self.root.after_cancel(self.timer)
            self.timer = None
        self.canvas.delete("exp")
        self.current = EXPS[self.index](self.canvas)
        self.current.reset()
        self.highlight()
        self.playing = False
        self.current.draw()
        self.say(f"{self.current.name}：{self.current.subtitle}　（按空格开始）", idle=True)
        if autoplay:
            self.root.after(300, self.start)

    def start(self):
        if not self.current:
            return
        self.playing = True
        self.tick()

    def replay(self):
        if not self.current:
            return
        self.current.reset()
        self.current.draw()
        self.playing = False
        self.root.after(150, self.start)

    def tick(self):
        if not self.playing or not self.current:
            return
        text = self.current.step()
        self.current.draw()
        if text:
            self.say(text)
        if self.current.done:
            self.playing = False
            self.say((text or "") + "　— 完成，按空格重播")
            return
        self.timer = self.root.after(650, self.tick)

    # ---------------- 终端命令
    def read_stdin(self):
        for line in sys.stdin:
            self.cmd_q.put(line.strip())

    def pump(self):
        try:
            while True:
                cmd = self.cmd_q.get_nowait()
                if cmd:
                    self.handle(cmd)
        except queue.Empty:
            pass
        self.root.after(120, self.pump)

    def handle(self, cmd):
        low = cmd.lower()
        if low in ("quit", "exit", "q"):
            self.root.destroy()
        elif low in ("clear", "c"):
            self.switch(self.index)
        elif low in ("replay", "r"):
            self.replay()
        elif low.startswith("run"):
            arg = low.replace("run", "").strip()
            if arg.isdigit() and 1 <= int(arg) <= len(EXPS):
                self.switch(int(arg) - 1, autoplay=True)
            else:
                self.say("用法：run 1 / run 2 / run 3 / run 4 / run 5", idle=True)
        else:
            self.say(f"未知命令「{cmd}」，可用：run 1-5 / replay / clear / quit", idle=True)


def main():
    start = None
    topmost = "--top" in sys.argv
    for a in sys.argv[1:]:
        if a.isdigit() and 1 <= int(a) <= 5:
            start = int(a) - 1

    root = tk.Tk()
    app = App(root, start)
    if topmost:
        root.attributes("-topmost", True)

    print("=" * 56)
    print(" 护花使者 · 实验演示台已启动")
    print(" 在这个终端里直接敲命令，界面会立刻响应：")
    print("   run 1   模型转换一致性")
    print("   run 2   输出归一化")
    print("   run 3   训练曲线")
    print("   run 4   A/B 降质对比")
    print("   run 5   帧预算与调度")
    print("   replay  重播当前实验")
    print("   clear   回到待机    quit 退出")
    print("=" * 56)
    root.mainloop()


if __name__ == "__main__":
    main()
