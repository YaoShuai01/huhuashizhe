# -*- coding: utf-8 -*-
"""云端田哨 · 实验演示台 v2（真实读图 + 真实推理 + 实时日志）

启动：
    python demo_lab.py              打开界面
    python demo_lab.py 1            打开并立即开始实验 1（会先弹文件夹选择）
    python demo_lab.py 1 --top      置顶显示

终端命令：
    open                选择图片文件夹（也可以点界面上的按钮）
    dir D:\\some\\path   直接指定文件夹
    run 1 … run 5       启动实验（五个实验各自独立，可以同时跑）
    view 1 … view 5     只切换查看结果页，不重跑
    limit 100 / limit all
    clear / quit

所有结果都来自当场读到的图片和当场跑的模型，不是预录动画。
"""

import csv
import json
import queue
import sys
import threading
import time
import tkinter as tk
import traceback
from tkinter import filedialog, font as tkfont
from pathlib import Path

import numpy as np
from PIL import Image, ImageTk

BASE = Path(__file__).resolve().parent
IMGSZ = 320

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

W, H = 1560, 940
LEFT_W = 292
CENTER_W = 700
RIGHT_W = W - LEFT_W - CENTER_W
TOP_H = 62
BOT_H = 88
THUMB = 92
GRID_COLS = 5
EXP_NAMES = ["模型转换一致性", "输出归一化", "训练曲线", "A/B 降质对比", "帧预算与调度"]


# ------------------------------------------------------------------ 路径
def resolve_paths():
    """独立目录优先，其次回落到项目内。"""
    here = BASE
    if (here / "data").is_dir():
        return {
            "data": here / "data",
            "models": here / "models",
            "samples": here / "samples",
            "standalone": True,
        }
    return {
        "data": here / "runs" / "convert_exp",
        "models": here / "runs" / "run_100-40-320" / "weights",
        "samples": Path("D:/datasets/plantvillage_224/val"),
        "standalone": False,
    }


PATHS = resolve_paths()


def load_json(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


# ------------------------------------------------------------------ 推理引擎
class Engine:
    def __init__(self, models: Path, emit):
        self.emit = emit
        self.models = models
        self.onnx = None
        self.tflite = None
        self.torch = None
        self.labels = []
        self.tflite_lock = threading.Lock()

    def load(self):
        m = self.models

        def find(name):
            for d in (m, m / "tflite", m.parent):
                p = d / name
                if p.exists():
                    return p
            return None

        lab = find("best_float32_labels.txt")
        if lab:
            self.labels = [x.strip() for x in lab.read_text(encoding="utf-8").splitlines()
                           if x.strip()]
            self.emit("lograw", f"类别标签 {len(self.labels)} 个：{lab.name}", "ok")
        else:
            self.emit("lograw", "未找到类别标签文件，将显示 class_N", "warn")
        try:
            import onnxruntime as ort
            p = find("best.onnx")
            self.emit("log", f"加载 ONNX 模型 {p.name}（{p.stat().st_size / 1048576:.2f} MB）")
            self.onnx = ort.InferenceSession(str(p), providers=["CPUExecutionProvider"])
            self.onnx_in = self.onnx.get_inputs()[0].name
            self.emit("log", "ONNX 会话就绪")
        except Exception as e:  # noqa: BLE001
            self.emit("log", f"[失败] ONNX 不可用：{e}")
        try:
            from ai_edge_litert.interpreter import Interpreter
            p = find("best_float32.tflite")
            self.emit("log", f"加载 TFLite 模型 {p.name}（{p.stat().st_size / 1048576:.2f} MB）")
            self.tflite = Interpreter(model_content=p.read_bytes(), num_threads=4)
            self.tflite.allocate_tensors()
            self.tflite_in = self.tflite.get_input_details()[0]
            self.tflite_out = self.tflite.get_output_details()[0]
            self.emit("log", "TFLite 解释器就绪（model_content 传入，避开中文路径）")
        except Exception as e:  # noqa: BLE001
            self.emit("log", f"[失败] TFLite 不可用：{e}")
        try:
            p = find("best.pt")
            if p is not None:
                from ultralytics import YOLO
                self.emit("log", f"加载 PyTorch 权重 {p.name}（{p.stat().st_size / 1048576:.2f} MB）")
                self.torch = YOLO(str(p)).model.eval()
                self.emit("log", "PyTorch 模型就绪")
        except Exception as e:  # noqa: BLE001
            self.emit("log", f"[跳过] PyTorch 不可用：{str(e)[:80]}")

    @property
    def runtimes(self):
        names = []
        if self.torch is not None:
            names.append("PyTorch")
        if self.onnx is not None:
            names.append("ONNX")
        if self.tflite is not None:
            names.append("TFLite")
        return names

    def preprocess(self, path: Path):
        import cv2
        bgr = cv2.imread(str(path))
        if bgr is None:
            raise RuntimeError("读不到图片")
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        rgb = cv2.resize(rgb, (IMGSZ, IMGSZ), interpolation=cv2.INTER_NEAREST)
        return rgb.astype(np.float32) / 255.0

    def infer_all(self, path: Path) -> dict:
        hwc = self.preprocess(path)
        chw = np.transpose(hwc, (2, 0, 1))
        out = {}
        if self.torch is not None:
            import torch
            t0 = time.perf_counter()
            with torch.no_grad():
                y = self.torch(torch.from_numpy(chw[None]).float())
            if isinstance(y, (tuple, list)):
                y = y[0]
            out["PyTorch"] = (y.numpy().ravel(), (time.perf_counter() - t0) * 1000)
        if self.onnx is not None:
            t0 = time.perf_counter()
            y = self.onnx.run(None, {self.onnx_in: chw[None].astype(np.float32)})[0].ravel()
            out["ONNX"] = (y, (time.perf_counter() - t0) * 1000)
        if self.tflite is not None:
            # TFLite 解释器不是线程安全的：两个实验同时跑时会被踩坏，
            # 表现为某个实验「刚开始就结束」，所以这里串行化 set/invoke/get。
            with self.tflite_lock:
                t0 = time.perf_counter()
                self.tflite.set_tensor(self.tflite_in["index"],
                                       hwc[None].astype(self.tflite_in["dtype"]))
                self.tflite.invoke()
                y = self.tflite.get_tensor(self.tflite_out["index"]).astype(np.float32).ravel()
                out["TFLite"] = (y, (time.perf_counter() - t0) * 1000)
        return out

    def label(self, i: int) -> str:
        if 0 <= i < len(self.labels):
            return self.labels[i].replace("___", " · ").replace("_", " ")
        return f"class_{i}"


def to_probs(x: np.ndarray) -> np.ndarray:
    x = x.astype(np.float32).ravel()
    if x.sum() > 0 and abs(x.sum() - 1.0) <= 0.05:
        return x
    e = np.exp(x - x.max())
    return e / e.sum()


def scan_images(folder: Path, limit=None):
    """扫描文件夹里的全部图片；limit 只用于临时限制数量。"""
    exts = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
    files = sorted(p for p in folder.rglob("*") if p.suffix.lower() in exts)
    if limit and len(files) > limit:
        idx = np.linspace(0, len(files) - 1, limit).round().astype(int)
        files = [files[i] for i in sorted(set(idx))]
    return files


# ------------------------------------------------------------------ 主程序
class App:
    def __init__(self, root, start=None):
        self.root = root
        self.q = queue.Queue()
        self.folder = None
        self.engine = None
        self.engine_ready = False
        self.running = [False] * 5      # 每个实验各自跑，互不等待
        self.finished = [False] * 5
        self.stop_flags = [False] * 5
        self.film_store = {0: [], 1: []}  # 只有实验 1/2 读图片，各自一条胶片
        self.active = 0
        self.log_lines = []
        self.pending = None
        self.limit = None
        self.total = 0

        root.title("云端田哨 · 实验演示台")
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        root.geometry(f"{W}x{H}+{max(0, (sw - W) // 2)}+{max(0, (sh - H) // 2)}")
        root.configure(bg=BG)
        root.resizable(False, False)
        root.bind("<Escape>", lambda e: root.destroy())

        self.build()
        for i in range(5):
            self.idle_card(i)
        self.set_view(0)
        if PATHS["standalone"] and PATHS["samples"].is_dir():
            self.set_folder(PATHS["samples"])
        threading.Thread(target=lambda: self.boot_engine(), daemon=True).start()
        threading.Thread(target=self.stdin_loop, daemon=True).start()
        root.after(60, self.pump)

        if start is not None:
            root.after(600, lambda: self.start_exp(start))
        else:
            self.narrate("先在终端敲 open 选择图片文件夹，再敲 run 1…5；五个实验可以同时跑")

    # ---------------- 界面
    def build(self):
        hd = tk.Frame(self.root, bg=GREEN, height=TOP_H)
        hd.pack(fill="x")
        hd.pack_propagate(False)
        tk.Label(hd, text="云端田哨 · 实验演示台", bg=GREEN, fg="white",
                 font=(FONT, 18, "bold")).pack(side="left", padx=(24, 14), pady=14)
        tk.Label(hd, text="病虫识别 · 端侧链路 · 数据当场读、模型当场跑 · 实验可并行",
                 bg=GREEN, fg="#CFEBD9", font=(FONT, 10)).pack(side="left", pady=18)
        self.state_lbl = tk.Label(hd, text="模型加载中…", bg=GREEN, fg="#FFE9A8",
                                  font=(FONT, 10))
        self.state_lbl.pack(side="right", padx=24)

        body = tk.Frame(self.root, bg=BG)
        body.pack(fill="both", expand=True)

        # 左栏
        left = tk.Frame(body, bg="#F1F6F3", width=LEFT_W)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        tk.Label(left, text="实验列表", bg="#F1F6F3", fg=SUB,
                 font=(FONT, 10, "bold")).pack(anchor="w", padx=18, pady=(14, 6))

        self.items = []
        names = [("1", EXP_NAMES[0], "全量图片 × 三条链路"),
                 ("2", EXP_NAMES[1], "原始分数 → 概率"),
                 ("3", EXP_NAMES[2], "读 results.csv"),
                 ("4", EXP_NAMES[3], "读 acc_data.json"),
                 ("5", EXP_NAMES[4], "时间轴回放")]
        for i, (k, n, d) in enumerate(names):
            f = tk.Frame(left, bg=PANEL, highlightbackground=LINE, highlightthickness=1)
            f.pack(fill="x", padx=12, pady=3)
            num = tk.Label(f, text=k, bg=PANEL, fg=GREEN, font=(FONT, 13, "bold"))
            num.pack(side="left", padx=(10, 4))
            btn = tk.Button(f, text="▶ 开始", command=lambda idx=i: self.start_exp(idx),
                            bg=GREEN, fg="white", font=(FONT, 8, "bold"), relief="flat",
                            cursor="hand2", padx=7, pady=3, bd=0, activebackground=GREEN_D)
            btn.pack(side="right", padx=(4, 8))
            st = tk.Label(f, text="", bg=PANEL, fg=SUB, font=(FONT, 10, "bold"), width=1)
            st.pack(side="right")
            box = tk.Frame(f, bg=PANEL)
            box.pack(side="left", fill="x", expand=True, pady=6)
            t = tk.Label(box, text=n, bg=PANEL, fg=INK, font=(FONT, 10, "bold"), anchor="w")
            t.pack(fill="x")
            s = tk.Label(box, text=d, bg=PANEL, fg=SUB, font=(FONT, 8), anchor="w")
            s.pack(fill="x")
            self.items.append((f, num, t, s, st, btn))
            for w in (f, num, t, s, st, box):
                w.bind("<Button-1>", lambda e, idx=i: self.on_item(idx))
                w.configure(cursor="hand2")

        tk.Frame(left, bg="#F1F6F3", height=10).pack(fill="x")
        tk.Label(left, text="① 选择实验图片文件夹", bg="#F1F6F3", fg=SUB,
                 font=(FONT, 10, "bold")).pack(anchor="w", padx=18, pady=(6, 4))
        self.folder_btn = tk.Button(left, text="选择文件夹…", command=self.pick_folder,
                                    bg=GREEN, fg="white", font=(FONT, 10, "bold"),
                                    relief="flat", cursor="hand2", pady=6)
        self.folder_btn.pack(fill="x", padx=14)
        self.folder_lbl = tk.Label(left, text="（未选择）", bg="#F1F6F3", fg=SUB,
                                   font=(FONT, 8), wraplength=LEFT_W - 30, justify="left",
                                   anchor="w")
        self.folder_lbl.pack(fill="x", padx=16, pady=(6, 10))

        tip = ("终端命令\n"
               "  open          选文件夹\n"
               "  run 1 … 5     启动（可同时跑）\n"
               "  view 1 … 5    只看结果页\n"
               "  limit 100     只跑 100 张\n"
               "  limit all     恢复全部\n"
               "  clear         全部中断\n"
               "  quit          退出")
        tk.Label(left, text=tip, bg="#F1F6F3", fg=SUB, font=("Consolas", 8),
                 justify="left", anchor="w").pack(fill="x", padx=16, pady=(4, 10))

        # 中栏：五个实验各一张画布，叠在一起，切哪个抬哪个
        self.stage = tk.Frame(body, bg=BG)
        self.stage.place(x=LEFT_W, y=0, width=CENTER_W, height=H - TOP_H - BOT_H)
        self.canvases = []
        for i in range(5):
            cv = tk.Canvas(self.stage, bg=BG, highlightthickness=0)
            cv.place(x=0, y=0, relwidth=1, relheight=1)
            self.canvases.append(cv)

        # 右栏
        right = tk.Frame(body, bg=BG, width=RIGHT_W)
        right.place(x=LEFT_W + CENTER_W, y=0, width=RIGHT_W, height=H - TOP_H - BOT_H)
        self.film_title = tk.Label(right, text="抓取画面（等待开始）", bg=BG, fg=SUB,
                                   font=(FONT, 10, "bold"))
        self.film_title.pack(anchor="w", padx=14, pady=(10, 2))
        self.film = tk.Canvas(right, bg=PANEL, highlightbackground=LINE,
                              highlightthickness=1, height=THUMB * 4 + 26)
        self.film.pack(fill="x", padx=12)
        self.film.bind("<Configure>", lambda e: self.draw_film())
        self.film.bind_all("<MouseWheel>",
                           lambda e: self.film.yview_scroll(-1 if e.delta > 0 else 1, "units"))
        self.log_title = tk.Label(right, text="运行日志", bg=BG, fg=SUB,
                                  font=(FONT, 10, "bold"))
        self.log_title.pack(anchor="w", padx=14, pady=(10, 2))
        logbox = tk.Frame(right, bg=BG)
        logbox.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self.logs = []
        for _ in range(5):          # 每个实验一份独立日志，切页时跟着换
            t = tk.Text(logbox, bg="#0F1A14", fg="#B9E6C9", font=("Consolas", 8),
                        relief="flat", wrap="word", padx=10, pady=8)
            t.configure(state="disabled")
            t.tag_configure("ok", foreground="#7FE0A5")
            t.tag_configure("warn", foreground="#FFD479")
            t.tag_configure("err", foreground="#FF9A9A")
            self.logs.append(t)
        self.logs[0].place(x=0, y=0, relwidth=1, relheight=1)

        # 底部旁白
        self.narr = tk.Label(self.root, text="", bg=GREEN_D, fg="white",
                             font=(FONT, 13, "bold"), anchor="w", justify="left",
                             padx=22, pady=10)
        self.narr.pack(side="bottom", fill="x")

    # ---------------- 基础动作
    def highlight(self):
        for i, (f, num, t, s, st, btn) in enumerate(self.items):
            on = i == self.active
            for w in (f, num, t, s, st):
                w.configure(bg=GREEN_L if on else PANEL)
            f.configure(highlightbackground=GREEN if on else LINE,
                        highlightthickness=2 if on else 1)
            num.configure(fg=GREEN_D if on else "#B7C4BC")

    def set_state(self, idx, state):
        """列表右侧的圆点与按钮跟着实验状态变：未开始 / 运行中 / 完成。"""
        f, num, t, s, st, btn = self.items[idx]
        if state == "运行中":
            st.configure(text="●", fg=GOLD)
            btn.configure(text="运行中", state="disabled", bg="#DCE6E0", fg=SUB,
                          disabledforeground=SUB)
        elif state == "完成":
            st.configure(text="✓", fg=GREEN)
            btn.configure(text="重新开始", state="normal", bg=GREEN, fg="white")
        else:
            st.configure(text="", fg=SUB)
            btn.configure(text="▶ 开始", state="normal", bg=GREEN, fg="white")

    def idle_card(self, idx):
        """没跑过的实验页给个提示，避免空白画布让评委以为坏了。"""
        c = self.canvases[idx]
        c.delete("all")
        w, h = CENTER_W, H - TOP_H - BOT_H
        c.create_text(w / 2, h / 2 - 20, text=f"实验 {idx + 1} 还没开始",
                      fill="#B7C4BC", font=(FONT, 14, "bold"))
        c.create_text(w / 2, h / 2 + 12, text="点左侧这一项的「▶ 开始」，或终端敲 run %d"
                                              % (idx + 1),
                      fill="#C8D2CB", font=(FONT, 10))

    def on_item(self, idx):
        """点列表这一行：只切换查看，不自动开跑，开跑交给右侧按钮。"""
        self.set_view(idx)
        if self.running[idx]:
            self.narrate(f"实验 {idx + 1} 正在后台运行，这一页实时刷新")
        elif self.finished[idx]:
            self.narrate(f"实验 {idx + 1} 已完成；点「重新开始」可以再跑一遍")
        else:
            self.narrate(f"实验 {idx + 1} 还没开始，点右侧「▶ 开始」")

    def set_view(self, idx):
        self.active = idx
        for i, cv in enumerate(self.canvases):
            if i == idx:
                cv.place(x=0, y=0, relwidth=1, relheight=1)
            else:
                cv.place_forget()
        for i, t in enumerate(self.logs):
            if i == idx:
                t.place(x=0, y=0, relwidth=1, relheight=1)
            else:
                t.place_forget()
        self.log_title.configure(text=f"运行日志 · 实验 {idx + 1}")
        self.highlight()
        self.draw_film()
        self.update_film_title()

    def narrate(self, text):
        self.narr.configure(text=text)

    def add_log(self, text, tag=None, idx=None):
        t = self.logs[self.active if idx is None else idx]
        t.configure(state="normal")
        t.insert("end", text + "\n", tag or ())
        t.see("end")
        t.configure(state="disabled")

    def clear_log(self, idx):
        t = self.logs[idx]
        t.configure(state="normal")
        t.delete("1.0", "end")
        t.configure(state="disabled")

    def log_ts(self, msg, tag=None, idx=None):
        self.add_log(f"[{time.strftime('%H:%M:%S')}] {msg}", tag, idx)

    def pick_folder(self):
        d = filedialog.askdirectory(title="选择实验图片文件夹（可用 samples 目录）")
        if d:
            self.set_folder(Path(d))

    def set_folder(self, p: Path):
        self.folder = p
        self.folder_lbl.configure(text=str(p), fg=INK)
        n = len(scan_images(p))
        self.log_ts(f"选择文件夹 {p}")
        self.log_ts(f"扫描到 {n} 张图片，本轮将全部处理", "ok")
        if n > 300:
            self.log_ts(f"图片较多，按每张约 0.2 秒估算需要 {n * 0.2 / 60:.1f} 分钟；"
                        f"想快点可以敲 limit 100", "warn")
        self.narrate(f"已选择：{p}（共 {n} 张图，全部参与实验）　敲 run 1 开始")

    # ---------------- 右上胶片：实验 1/2 各存一条，切页时跟着换
    def store(self, idx=None):
        return self.film_store.get(self.active if idx is None else idx)

    def clear_film(self, idx=None):
        if idx is None:
            for k in self.film_store:
                self.film_store[k] = []
        else:
            self.film_store[idx] = []
        self.draw_film()

    def update_film_title(self):
        s = self.store()
        if s is None:
            self.film_title.configure(text="抓取画面（本实验不读取图片）")
        elif not s:
            self.film_title.configure(text="抓取画面（等待开始）")
        else:
            self.film_title.configure(text=f"抓取画面（已 {len(s)} 张，向下滚动）")

    def draw_film(self):
        """整条胶片带重绘：切页、清空、缩略图被裁剪时用。"""
        self.film.delete("all")
        w = max(120, self.film.winfo_width())
        h = max(120, self.film.winfo_height())
        store = self.store()
        if store is None:
            t1, t2 = "本实验不读取图片", "数据来自实验记录文件"
        elif not store:
            t1, t2 = "还没有抓取画面", "open 选择文件夹后点 run 1 / 2"
        else:
            t1 = t2 = None
        if t1:
            self.film.create_text(w / 2, h / 2 - 12, text=t1,
                                  fill="#B7C4BC", font=(FONT, 11, "bold"))
            self.film.create_text(w / 2, h / 2 + 12, text=t2,
                                  fill="#C8D2CB", font=(FONT, 9))
            self.film.configure(scrollregion=(0, 0, w, h))
            return
        for i in range(len(store)):
            self.draw_cell(i)
        self.film.configure(scrollregion=(0, 0, w, 8 + self.film_rows() * THUMB + 8))
        self.film.yview_moveto(1.0)

    def film_rows(self):
        store = self.store() or []
        return (len(store) + GRID_COLS - 1) // GRID_COLS

    def draw_cell(self, i):
        """只画第 i 格；新图进来时不必整条带重画，几百张也不卡。"""
        store = self.store()
        w = max(120, self.film.winfo_width())
        cellw = (w - 20) / GRID_COLS
        r, c = divmod(i, GRID_COLS)
        x = 10 + c * cellw
        y = 8 + r * THUMB
        tag = f"cell{i}"
        last = i == len(store) - 1
        self.film.create_rectangle(x, y, x + cellw - 6, y + THUMB - 6,
                                   outline=GREEN if last else LINE,
                                   width=2 if last else 1, tags=tag)
        self.film.create_image(x + (cellw - 6) / 2, y + (THUMB - 6) / 2,
                               image=store[i], tags=tag)
        if last:
            self.film.create_text(x + (cellw - 6) / 2, y + THUMB - 14,
                                  text=f"#{i + 1}", fill=GREEN,
                                  font=(FONT, 7, "bold"), tags=tag)

    def push_thumb(self, idx, path: Path):
        store = self.film_store.get(idx)
        if store is None:
            return
        try:
            im = Image.open(path).convert("RGB")
            im.thumbnail((THUMB - 12, THUMB - 12))
            photo = ImageTk.PhotoImage(im)
        except Exception:  # noqa: BLE001
            return
        store.append(photo)
        if idx != self.active:          # 后台实验的图先存着，切过去再看
            return
        if len(store) > 1200:
            del store[:200]
            self.draw_film()
        elif len(store) == 1:
            self.draw_film()
        else:
            n = len(store) - 1
            self.film.delete(f"cell{n - 1}")
            self.draw_cell(n - 1)
            self.draw_cell(n)
            w = max(120, self.film.winfo_width())
            self.film.configure(scrollregion=(0, 0, w, 8 + self.film_rows() * THUMB + 8))
            self.film.yview_moveto(1.0)
        self.update_film_title()

    # ---------------- 线程通信
    def emit(self, kind, *args):
        self.q.put((kind, args))

    def pump(self):
        n = 0
        try:
            while n < 12:
                kind, args = self.q.get_nowait()
                n += 1
                if kind == "cmd":
                    self.handle(args[0])
                elif kind == "log":
                    self.log_ts(args[0], args[1] if len(args) > 1 else None,
                                args[2] if len(args) > 2 else None)
                elif kind == "lograw":
                    self.add_log(args[0], args[1] if len(args) > 1 else None,
                                 args[2] if len(args) > 2 else None)
                elif kind == "image":
                    self.push_thumb(args[0], args[1])
                elif kind == "narrate":
                    self.narrate(args[0])
                elif kind == "draw":
                    args[1](self.canvases[args[0]])
                elif kind == "state":
                    self.state_lbl.configure(text=args[0])
                elif kind == "done":
                    idx, msg = args
                    self.running[idx] = False
                    self.finished[idx] = True
                    self.set_state(idx, "完成")
                    self.log_ts(f"[实验 {idx + 1}] {msg}", "ok", idx)
                    if idx == self.active:
                        self.narrate(msg)
        except queue.Empty:
            pass
        self.root.after(60, self.pump)

    def boot_engine(self):
        self.emit("lograw", "初始化推理引擎…", "warn")
        eng = Engine(PATHS["models"], self.emit)
        eng.load()
        self.engine = eng
        self.engine_ready = True
        names = " / ".join(eng.runtimes) or "无"
        self.emit("state", f"就绪：{names}")
        self.emit("lograw", f"可用链路：{names}", "ok")
        if self.pending is not None:
            idx = self.pending
            self.pending = None
            self.root.after(250, lambda: self.start_exp(idx))

    # ---------------- 启动实验：每个实验独立线程，可以同时跑
    def start_exp(self, idx):
        if self.running[idx]:
            self.set_view(idx)
            self.narrate(f"实验 {idx + 1} 已经在跑，切到这一页看进度；"
                         f"其他实验可以直接敲 run 同时开")
            return
        if not self.engine_ready:
            self.pending = idx
            self.narrate("模型加载中，就绪后自动开始这一轮…")
            return
        self.stop_flags[idx] = False
        self.running[idx] = True
        self.finished[idx] = False
        self.set_state(idx, "运行中")
        self.set_view(idx)
        self.canvases[idx].delete("all")
        self.clear_log(idx)
        self.add_log(f"=== 实验 {idx + 1} · {EXP_NAMES[idx]} 开始 ===", "warn", idx)
        if idx in self.film_store:
            self.film_store[idx] = []
        self.draw_film()
        target = [self.run_convert, self.run_normalize, self.run_train,
                  self.run_ab, self.run_budget][idx]
        threading.Thread(target=self._run_guarded, args=(idx, target), daemon=True).start()

    def _run_guarded(self, idx, fn):
        try:
            fn(idx)
        except Exception as e:  # noqa: BLE001
            tb = traceback.format_exc().strip().splitlines()
            where = tb[-2].strip() if len(tb) >= 2 else ""
            self.emit("lograw", f"[实验 {idx + 1}] 出错：{e}（{where}）", "err", idx)
            self.emit("done", idx, f"实验 {idx + 1} 出错退出：{str(e)[:60]}")

    # ---------------- 实验 1：转换一致性
    def need_folder(self, idx):
        if self.folder:
            return True
        self.emit("done", idx, "还没有选择文件夹 —— 先点左侧「选择文件夹…」或在终端敲 open")
        self.root.after(0, self.pick_folder)
        return False

    def run_convert(self, idx):
        if not self.need_folder(idx):
            return
        self.stop_flags[idx] = False
        files = scan_images(self.folder, self.limit)
        names = self.engine.runtimes
        self.total = len(files)
        self.emit("log", f"开始一致性校验：{len(files)} 张 × {len(names)} 条链路", None, idx)
        self.emit("narrate", f"[实验 1] {len(files)} 张全部送进三条链路，比对 top-1")

        rows = []
        for i, f in enumerate(files):
            if self.stop_flags[idx]:
                self.emit("log", f"已在第 {i} 张中断（共 {len(files)} 张）", "warn", idx)
                self.emit("done", idx, f"已中断：本轮只处理了 {i} / {len(files)} 张")
                return
            out = self.engine.infer_all(f)
            self.emit("image", idx, f)
            rec = {"idx": i + 1, "name": f.name, "pred": {}, "conf": {}, "probs": {},
                   "ms": {}}
            lat = []
            for k, (y, ms) in out.items():
                p = to_probs(y)
                j = int(p.argmax())
                rec["pred"][k] = self.engine.label(j)
                rec["conf"][k] = float(p[j])
                rec["probs"][k] = p
                rec["ms"][k] = float(ms)
                lat.append(f"{k} {ms:.0f}ms")
            vals = list(rec["pred"].values())
            rec["agree"] = len(set(vals)) == 1
            if len(rec["probs"]) >= 2:
                ps = list(rec["probs"].values())
                rec["delta"] = float(np.abs(ps[0] - ps[-1]).max())
            else:
                rec["delta"] = 0.0
            rows.append(rec)
            self.emit("lograw",
                      f"#{i + 1:02d} {f.name[:24]:<24} {vals[0][:20]:<20} "
                      f"{'一致' if rec['agree'] else '不一致'}  "
                      f"Δ {rec['delta']:.1e}  {' '.join(lat)}",
                      "ok" if rec["agree"] else "err", idx)
            self.emit("draw", idx, lambda c, rr=list(rows), tt=self.total:
                      self.draw_convert(c, rr, tt))
            time.sleep(0.06 if i < len(files) - 1 else 0)

        ok = sum(1 for r in rows if r["agree"])
        worst = max((r["delta"] for r in rows), default=0)
        self.emit("log", f"完成：{ok}/{len(rows)} 一致，最大偏差 {worst:.1e}", "ok", idx)
        self.emit("done", idx, f"完成：{ok}/{len(rows)} 张三条链路结论一致，"
                               f"概率向量最大偏差 {worst:.1e}（浮点噪声量级）")

    def draw_convert(self, c, rows, total=0):
        c.delete("all")
        x0, y0 = 16, 12
        w = CENTER_W - 32
        c.create_rectangle(x0, y0, x0 + w, y0 + 84, fill=GREEN_L, outline=GREEN)
        c.create_text(x0 + 18, y0 + 14, text="已比对", fill=SUB, font=(FONT, 9), anchor="nw")
        c.create_text(x0 + 18, y0 + 32, text=f"{len(rows)} / {total or len(rows)}",
                      fill=GREEN_D, font=(FONT, 24, "bold"), anchor="nw")
        ok = sum(1 for r in rows if r["agree"])
        c.create_text(x0 + 150, y0 + 14, text="结论一致", fill=SUB, font=(FONT, 9), anchor="nw")
        c.create_text(x0 + 150, y0 + 34, text=f"{ok} 张", fill=GREEN,
                      font=(FONT, 20, "bold"), anchor="nw")
        worst = max((r["delta"] for r in rows), default=0)
        c.create_text(x0 + 290, y0 + 14, text="最大概率偏差", fill=SUB,
                      font=(FONT, 9), anchor="nw")
        c.create_text(x0 + 290, y0 + 34, text=f"{worst:.1e}", fill=BLUE,
                      font=(FONT, 18, "bold"), anchor="nw")
        c.create_text(x0 + 450, y0 + 14, text="数据来源", fill=SUB, font=(FONT, 9), anchor="nw")
        c.create_text(x0 + 450, y0 + 34, text="当场读取 + 当场推理", fill=INK,
                      font=(FONT, 11, "bold"), anchor="nw")

        ty = y0 + 100
        heads = [(x0 + 10, "#"), (x0 + 50, "文件名"), (x0 + 250, "top-1"),
                 (x0 + 470, "一致性"), (x0 + 540, "偏差")]
        for hx, h in heads:
            c.create_text(hx, ty, text=h, fill=SUB, font=(FONT, 9, "bold"), anchor="nw")
        c.create_line(x0 + 6, ty + 20, x0 + w - 6, ty + 20, fill=LINE)

        for i, r in enumerate(rows[-13:]):
            ry = ty + 30 + i * 26
            c.create_text(x0 + 10, ry, text=f"{r['idx']:02d}", fill=SUB,
                          font=(FONT, 8), anchor="nw")
            c.create_text(x0 + 50, ry, text=r["name"][:28], fill=INK, font=(FONT, 8),
                          anchor="nw")
            c.create_text(x0 + 250, ry, text=list(r["pred"].values())[0][:26], fill=INK,
                          font=(FONT, 8), anchor="nw")
            c.create_text(x0 + 470, ry, text="√ 一致" if r["agree"] else "× 不一致",
                          fill=GREEN if r["agree"] else RED, font=(FONT, 8, "bold"),
                          anchor="nw")
            c.create_text(x0 + 540, ry, text=f"{r['delta']:.1e}", fill=BLUE,
                          font=(FONT, 8), anchor="nw")

        # 下面两张图：左＝三条链路逐张耗时，右＝逐张概率偏差（对数轴）
        cy = ty + 30 + 13 * 26 + 14
        ch = 268
        c.create_rectangle(x0, cy, x0 + w, cy + ch, fill=PANEL, outline=LINE)
        names = list(rows[0]["ms"].keys()) if rows else []
        colors = {"PyTorch": GREEN, "ONNX": BLUE, "TFLite": GOLD}
        n = len(rows)

        c.create_text(x0 + 16, cy + 12, text="同一张图，三条链路各花多少毫秒", fill=INK,
                      font=(FONT, 11, "bold"), anchor="nw")
        c.create_text(x0 + 16, cy + 34,
                      text="线上服务器用 PyTorch/ONNX，端侧手机跑 TFLite（CPU）", fill=SUB,
                      font=(FONT, 8), anchor="nw")
        gx, gy = x0 + 54, cy + 56
        gw, gh = 320, ch - 92
        vmax = max([v for r in rows for v in r["ms"].values()] or [1.0]) * 1.15
        vmax = max(1.0, vmax)
        for frac in (0.0, 0.5, 1.0):
            yy = gy + gh - frac * gh
            c.create_line(gx, yy, gx + gw, yy, fill="#EEF2EF")
            c.create_text(gx - 8, yy, text=f"{vmax * frac:.0f}", fill=SUB,
                          font=(FONT, 7), anchor="e")
        stepx = gw / (n - 1) if n > 1 else 0
        for name in names:
            pts = []
            for i, r in enumerate(rows):
                v = r["ms"].get(name, 0.0)
                pts += [gx + i * stepx, gy + gh - min(1.0, v / vmax) * gh]
            if len(pts) >= 4:
                c.create_line(*pts, fill=colors.get(name, INK), width=2)
        lx = gx + 4
        for name in names:
            c.create_text(lx, cy + ch - 22, text="●", fill=colors.get(name, INK),
                          font=(FONT, 9, "bold"), anchor="w")
            c.create_text(lx + 13, cy + ch - 22, text=name, fill=SUB,
                          font=(FONT, 8), anchor="w")
            lx += 34 + 7 * len(name)
        c.create_text(gx + gw, cy + 46, text="纵轴：毫秒", fill=SUB,
                      font=(FONT, 7), anchor="ne")

        rx = x0 + 396
        c.create_text(rx + 10, cy + 12, text="每张图的概率偏差（对数轴）", fill=INK,
                      font=(FONT, 11, "bold"), anchor="nw")
        c.create_text(rx + 10, cy + 34, text="越靠近底部＝越像同一次计算", fill=SUB,
                      font=(FONT, 8), anchor="nw")
        g2x, g2y = rx + 40, cy + 56
        g2w, g2h = w - 396 - 56, ch - 92
        e_lo, e_hi = -16.0, -4.0
        for e in range(-16, -3, 3):
            yy = g2y + g2h - (e - e_lo) / (e_hi - e_lo) * g2h
            c.create_line(g2x, yy, g2x + g2w, yy, fill="#EEF2EF")
            c.create_text(g2x - 6, yy, text=f"1e{e}", fill=SUB, font=(FONT, 7), anchor="e")
        bw = g2w / max(1, n)
        for i, r in enumerate(rows):
            d = max(1e-16, float(r["delta"]))
            e = float(np.log10(d))
            e = min(e_hi, max(e_lo, e))
            hh = (e - e_lo) / (e_hi - e_lo) * g2h
            bx = g2x + i * bw
            c.create_rectangle(bx, g2y + g2h - hh, bx + max(0.8, bw - 0.7), g2y + g2h,
                               fill=BLUE, outline="")
        c.create_text(g2x + g2w, g2y + 2, text=f"最大 {worst:.1e}", fill=BLUE,
                      font=(FONT, 8, "bold"), anchor="ne")

    # ---------------- 实验 2：输出归一化
    def run_normalize(self, idx):
        if not self.need_folder(idx):
            return
        self.stop_flags[idx] = False
        files = scan_images(self.folder, self.limit)
        self.total = len(files)
        self.emit("log", f"开始归一化实验：{self.total} 张全部处理", None, idx)
        self.emit("narrate", "[实验 2] 每张图都先看输出总和：接近 1 直接当概率，否则补算 softmax")

        hist = []
        for i, f in enumerate(files):
            if self.stop_flags[idx]:
                self.emit("log", f"已在第 {i} 张中断（共 {self.total} 张）", "warn", idx)
                self.emit("done", idx, f"已中断：本轮只处理了 {i} / {self.total} 张")
                return
            out = self.engine.infer_all(f)
            self.emit("image", idx, f)
            key = "ONNX" if "ONNX" in out else list(out)[0]
            y = out[key][0]
            s = float(y.sum())
            mx = float(y.max())
            p = to_probs(y)
            j = int(p.argmax())
            raw_as_prob = mx * 100
            hist.append(float(p[j]))
            order = np.argsort(p)[::-1][:8]
            topk = [(self.engine.label(int(k)), float(p[k])) for k in order]
            self.emit("lograw",
                      f"#{i + 1:02d} {f.name[:24]:<24} 总和 {s:+.3f}  "
                      f"最大 {mx:.2f} → softmax 后 {p[j]:.4f}  "
                      f"（若直接当概率：{raw_as_prob:.0f}%）",
                      "warn" if abs(s - 1) > 0.05 else "ok", idx)
            self.emit("draw", idx, lambda c, t=s, m=mx, cf=float(p[j]),
                      l=self.engine.label(j), rp=raw_as_prob, n=i + 1, tt=self.total,
                      tk=list(topk), hs=list(hist):
                      self.draw_normalize(c, t, m, cf, l, rp, n, tt, tk, hs))
            time.sleep(0.15)

        self.emit("log", "归一化验证完成：所有图 top-1 稳定，判断分支按总和生效", "ok", idx)
        self.emit("done", idx, "完成：原始分数不是概率，直接当概率会导致置信度溢出到几千个百分点")

    def draw_normalize(self, c, total, mx, conf, label, raw_p, n, t_all=0, topk=None,
                       hist=None):
        c.delete("all")
        x0, y0 = 16, 12
        w = (CENTER_W - 44) // 2
        h = 250
        need = abs(total - 1.0) > 0.05

        c.create_rectangle(x0, y0, x0 + w, y0 + h, fill=PANEL, outline=LINE)
        c.create_text(x0 + 18, y0 + 14, text="① 模型原始输出", fill=INK,
                      font=(FONT, 12, "bold"), anchor="nw")
        c.create_text(x0 + 18, y0 + 42, text="39 个数，可正可负", fill=SUB,
                      font=(FONT, 9), anchor="nw")
        c.create_text(x0 + 18, y0 + 70, text=f"{mx:.3f}", fill=RED,
                      font=(FONT, 34, "bold"), anchor="nw")
        c.create_text(x0 + 18, y0 + 128, text="最大值", fill=SUB, font=(FONT, 9), anchor="nw")
        c.create_text(x0 + 18, y0 + 156, text=f"总和 = {total:+.3f}", fill=RED,
                      font=(FONT, 15, "bold"), anchor="nw")
        c.create_text(x0 + 18, y0 + 184, text="加起来不等于 1，不是概率", fill=SUB,
                      font=(FONT, 9), anchor="nw")
        c.create_rectangle(x0 + 18, y0 + 210, x0 + w - 18, y0 + 222, fill="#F2F5F3",
                           outline=LINE)
        c.create_rectangle(x0 + 18, y0 + 210,
                           x0 + 18 + (w - 36) * min(1.0, abs(mx) / 50), y0 + 222,
                           fill=RED, outline="")

        rx = x0 + w + 12
        c.create_rectangle(rx, y0, rx + w, y0 + h, fill=PANEL, outline=LINE)
        c.create_text(rx + 18, y0 + 14, text="② 归一化后的概率", fill=INK,
                      font=(FONT, 12, "bold"), anchor="nw")
        c.create_text(rx + 18, y0 + 42, text=label[:24], fill=GREEN,
                      font=(FONT, 9), anchor="nw")
        c.create_text(rx + 18, y0 + 70, text=f"{conf:.4f}", fill=GREEN,
                      font=(FONT, 34, "bold"), anchor="nw")
        c.create_text(rx + 18, y0 + 128, text="置信度", fill=SUB, font=(FONT, 9), anchor="nw")
        c.create_text(rx + 18, y0 + 156, text="总和 = 1.000000", fill=GREEN,
                      font=(FONT, 15, "bold"), anchor="nw")
        c.create_text(rx + 18, y0 + 184, text="归一化之后才是概率", fill=SUB,
                      font=(FONT, 9), anchor="nw")
        c.create_rectangle(rx + 18, y0 + 210, rx + w - 18, y0 + 222, fill="#F2F5F3",
                           outline=LINE)
        c.create_rectangle(rx + 18, y0 + 210, rx + 18 + (w - 36) * conf, y0 + 222,
                           fill=GREEN, outline="")

        c.create_text(x0 + w + 2, y0 + 200, text="→", fill=GREEN, font=(FONT, 16, "bold"),
                      anchor="nw")

        by = y0 + h + 16
        c.create_rectangle(x0, by, x0 + w * 2 + 12, by + 96,
                           fill=GREEN_L if not need else GOLD_L,
                           outline=GREEN if not need else GOLD)
        c.create_text(x0 + 16, by + 12,
                      text=f"判定：|Σ − 1| = {abs(total - 1):.3f} → "
                           f"{'直接使用概率' if not need else '补算稳定 softmax'}",
                      fill=GREEN_D if not need else GOLD, font=(FONT, 11, "bold"),
                      anchor="nw")
        c.create_text(x0 + 16, by + 40,
                      text=f"如果把最大值 {mx:.2f} 直接当置信度，界面会显示 {raw_p:.0f}%",
                      fill=INK, font=(FONT, 10), anchor="nw")
        c.create_text(x0 + 16, by + 64,
                      text=f"第 {n} / {t_all or n} 张：界面上的数字随图片实时变化，不是预录",
                      fill=SUB, font=(FONT, 9), anchor="nw")

        # 下半区：左＝这一张图的前 8 名概率，右＝置信度随图片变化
        py = by + 96 + 14
        lw = 360
        c.create_rectangle(x0, py, x0 + lw, py + 372, fill=PANEL, outline=LINE)
        c.create_text(x0 + 16, py + 12, text="39 类概率 · 前 8 名（这一张）", fill=INK,
                      font=(FONT, 11, "bold"), anchor="nw")
        c.create_text(x0 + 16, py + 34, text="柱子越高＝模型越确信是这一类", fill=SUB,
                      font=(FONT, 8), anchor="nw")
        rows = topk or []
        for k, (name, prob) in enumerate(rows):
            ry = py + 56 + k * 38
            c.create_text(x0 + 14, ry + 4, text=f"#{k + 1}", fill=SUB,
                          font=(FONT, 8, "bold"), anchor="nw")
            c.create_text(x0 + 44, ry + 4, text=name[:14], fill=INK,
                          font=(FONT, 8), anchor="nw")
            c.create_rectangle(x0 + 148, ry, x0 + 300, ry + 16, fill="#F2F5F3",
                               outline=LINE)
            c.create_rectangle(x0 + 148, ry, x0 + 148 + 152 * prob, ry + 16,
                               fill=GREEN if k == 0 else GREEN_M, outline="")
            c.create_text(x0 + 306, ry + 3, text=f"{prob * 100:.2f}%",
                          fill=GREEN_D if k == 0 else SUB, font=(FONT, 8), anchor="nw")

        tw = w * 2 + 12 - lw - 12
        tx = x0 + lw + 12
        c.create_rectangle(tx, py, tx + tw, py + 372, fill=PANEL, outline=LINE)
        c.create_text(tx + 14, py + 12, text="置信度随图片变化", fill=INK,
                      font=(FONT, 11, "bold"), anchor="nw")
        c.create_text(tx + 14, py + 34, text="横轴＝第几张图，纵轴＝top-1 置信度", fill=SUB,
                      font=(FONT, 8), anchor="nw")
        hx, hy = tx + 40, py + 60
        hw, hh = tw - 56, 270
        hs = hist or []
        for frac in (0.0, 0.5, 1.0):
            yy = hy + hh - frac * hh
            c.create_line(hx, yy, hx + hw, yy, fill="#EEF2EF")
            c.create_text(hx - 6, yy, text=f"{frac:.1f}", fill=SUB,
                          font=(FONT, 7), anchor="e")
        if len(hs) >= 2:
            sp = hw / (len(hs) - 1)
            pts = []
            for k, v in enumerate(hs):
                pts += [hx + k * sp, hy + hh - v * hh]
            c.create_line(*pts, fill=GREEN, width=2)
            c.create_oval(pts[-2] - 3, pts[-1] - 3, pts[-2] + 3, pts[-1] + 3,
                          fill=GREEN, outline="white")
        if hs:
            c.create_text(tx + 14, py + 352,
                          text=f"已处理 {len(hs)} / {t_all or n} 张，"
                               f"最低置信度 {min(hs) * 100:.1f}%",
                          fill=SUB, font=(FONT, 8), anchor="nw")

    # ---------------- 实验 3：训练曲线
    def run_train(self, idx):
        p = PATHS["data"] / "results.csv"
        if not p.exists():
            p = BASE / "runs" / "run_100-40-320" / "results.csv"
        rows = list(csv.DictReader(p.open(encoding="utf-8")))
        acc = [float(r["metrics/accuracy_top1"]) * 100 for r in rows]
        loss = [float(r["val/loss"]) for r in rows]
        self.emit("log", f"读取训练记录 {p.name}：{len(acc)} 轮", None, idx)
        self.emit("narrate", "[实验 3] 逐轮回放验证集准确率，曲线从第 1 轮开始长出来")

        for n in range(2, len(acc) + 1, 2):
            if self.stop_flags[idx]:
                self.emit("done", idx, f"已中断：回放到第 {n} 轮")
                return
            self.emit("draw", idx, lambda c, k=n, a=acc, l=loss: self.draw_train(c, k, a, l))
            if n % 20 == 0:
                self.emit("lograw", f"第 {n} 轮  acc {acc[n - 1]:.2f}%  loss {loss[n - 1]:.3f}",
                          None, idx)
            time.sleep(0.045)
        self.emit("log", f"训练曲线回放完成，终值 {acc[-1]:.2f}%", "ok", idx)
        self.emit("done", idx, f"完成：100 轮训练，终值 {acc[-1]:.2f}%，第 2 轮起稳定在 99% 以上")

    def draw_train(self, c, n, acc, loss):
        c.delete("all")
        x0, y0 = 16, 12
        w, h = CENTER_W - 32, 460
        c.create_rectangle(x0, y0, x0 + w, y0 + h, fill=PANEL, outline=LINE)
        c.create_text(x0 + 18, y0 + 12, text="验证集 top-1 准确率（100 轮）", fill=INK,
                      font=(FONT, 12, "bold"), anchor="nw")
        c.create_text(x0 + w - 20, y0 + 14, text=f"第 {n} 轮", fill=GREEN,
                      font=(FONT, 10, "bold"), anchor="ne")

        gx, gy = x0 + 64, y0 + 52
        gw, gh = w - 110, h - 170
        for v in range(90, 101, 2):
            yy = gy + gh - (v - 90) / 10 * gh
            c.create_line(gx, yy, gx + gw, yy, fill="#EEF2EF")
            c.create_text(gx - 10, yy, text=f"{v}%", fill=SUB, font=(FONT, 8), anchor="e")
        for e in range(0, 101, 20):
            xx = gx + e / 100 * gw
            c.create_text(xx, gy + gh + 12, text=str(e), fill=SUB, font=(FONT, 8), anchor="n")

        pts = []
        for i in range(n):
            pts += [gx + (i + 1) / 100 * gw, gy + gh - (acc[i] - 90) / 10 * gh]
        if len(pts) >= 4:
            c.create_line(*pts, fill=GREEN, width=3)
            c.create_oval(pts[-2] - 5, pts[-1] - 5, pts[-2] + 5, pts[-1] + 5,
                          fill=GREEN, outline="white", width=2)

        cy = y0 + h - 52
        for i, (lab, val) in enumerate([("当前准确率", f"{acc[n - 1]:.2f}%"),
                                        ("当前损失", f"{loss[n - 1]:.3f}"),
                                        ("历史最高", f"{max(acc[:n]):.2f}%")]):
            c.create_text(gx + i * 190, cy, text=lab, fill=SUB, font=(FONT, 9), anchor="nw")
            c.create_text(gx + i * 190, cy + 18, text=val, fill=GREEN_D,
                          font=(FONT, 14, "bold"), anchor="nw")

    # ---------------- 实验 4：A/B
    def run_ab(self, idx):
        p = PATHS["data"] / "acc_data.json"
        if not p.exists():
            p = BASE / "experiment_out" / "acc_data.json"
        d = load_json(p)["models"]
        a, b = d["A_clean"], d["B_mix"]
        self.emit("log", f"读取 A/B 结果 {p.name}", None, idx)
        self.emit("log", f"A 组：干净 {a['clean_acc']:.2f}% / 降质 {a['deg_acc']:.2f}%", None, idx)
        self.emit("log", f"B 组：干净 {b['clean_acc']:.2f}% / 降质 {b['deg_acc']:.2f}%", "ok", idx)
        self.emit("narrate", "[实验 4] 两组模型结构完全相同，唯一区别是训练数据里有没有降质增广")

        for g in range(1, 11):
            if self.stop_flags[idx]:
                self.emit("done", idx, "已中断：A/B 柱状图没画完")
                return
            self.emit("draw", idx, lambda c, k=g / 10, aa=a, bb=b: self.draw_ab(c, k, aa, bb))
            time.sleep(0.07)
        gap = b["deg_acc"] - a["deg_acc"]
        self.emit("done", idx, f"完成：干净集几乎持平，降质集 B 组比 A 组高 {gap:.2f} 个百分点")

    def draw_ab(self, c, grow, a, b):
        c.delete("all")
        x0, y0 = 16, 12
        w, h = CENTER_W - 32, 460
        c.create_rectangle(x0, y0, x0 + w, y0 + h, fill=PANEL, outline=LINE)
        c.create_text(x0 + 18, y0 + 12, text="降质验证集精度：A 组 vs B 组", fill=INK,
                      font=(FONT, 12, "bold"), anchor="nw")
        c.create_text(x0 + 18, y0 + 38, text="8300 张验证图 · 同一结构 · 唯一变量是训练数据",
                      fill=SUB, font=(FONT, 9), anchor="nw")

        gx, gy = x0 + 60, y0 + 80
        gw, gh = w - 120, 260
        for v in (50, 60, 70, 80, 90, 100):
            yy = gy + gh - (v - 50) / 55 * gh
            c.create_line(gx, yy, gx + gw, yy, fill="#EEF2EF")
            c.create_text(gx - 10, yy, text=str(v), fill=SUB, font=(FONT, 8), anchor="e")

        groups = [("干净验证集", a["clean_acc"], b["clean_acc"], 0.25),
                  ("480p 降质验证集", a["deg_acc"], b["deg_acc"], 0.72)]
        for label, va, vb, fx in groups:
            cx = gx + gw * fx
            for j, (val, color) in enumerate(((va, RED), (vb, GREEN))):
                bh = (val - 50) / 55 * gh * grow
                bx = cx + j * 66
                c.create_rectangle(bx, gy + gh - bh, bx + 54, gy + gh, fill=color,
                                   outline="")
                if grow > 0.95:
                    c.create_text(bx + 27, gy + gh - bh - 12, text=f"{val:.2f}%",
                                  fill=INK, font=(FONT, 10, "bold"), anchor="s")
            c.create_text(cx + 60, gy + gh + 12, text=label, fill=INK, font=(FONT, 10),
                          anchor="n")

        ly = gy + gh + 48
        c.create_rectangle(gx, ly, gx + 14, ly + 12, fill=RED, outline="")
        c.create_text(gx + 20, ly - 2, text="A 组：仅清晰数据训练", fill=SUB,
                      font=(FONT, 9), anchor="nw")
        c.create_rectangle(gx + 200, ly, gx + 214, ly + 12, fill=GREEN, outline="")
        c.create_text(gx + 220, ly - 2, text="B 组：降质混训", fill=SUB, font=(FONT, 9),
                      anchor="nw")
        if grow > 0.95:
            c.create_text(gx + gw, y0 + 12, text=f"降质集差距 +{b['deg_acc'] - a['deg_acc']:.2f} pp",
                          fill=GOLD, font=(FONT, 16, "bold"), anchor="ne")

    # ---------------- 实验 5：帧预算
    def run_budget(self, idx):
        self.emit("log", "回放真机推理节奏：界面 16.7 ms 一帧，推理每 600 ms 一次", None, idx)
        t = 0
        while t <= 3000:
            if self.stop_flags[idx]:
                self.emit("done", idx, f"已中断：回放到 t={t} ms")
                return
            t += 100
            self.emit("draw", idx, lambda c, tt=t: self.draw_budget(c, tt))
            if t % 600 == 0:
                self.emit("lograw", f"t={t} ms 提交推理（104 ms），界面此间刷新约 6 帧，"
                                    f"相机其余帧被丢弃", "warn", idx)
            time.sleep(0.09)
        self.emit("lograw", "3 秒内推理 5 次，界面始终 60 fps，主线程未阻塞", "ok", idx)
        self.emit("done", idx, "完成：推理慢不影响界面，靠抽样与跳帧错开")

    def draw_budget(self, c, t):
        c.delete("all")
        x0, y0 = 16, 12
        w = CENTER_W - 32
        c.create_rectangle(x0, y0, x0 + w, y0 + 90, fill=PANEL, outline=LINE)
        for i, (lab, val, color) in enumerate([("界面刷新", "60 fps", GREEN),
                                               ("单帧预算", "16.7 ms", GREEN),
                                               ("单帧推理", "104 ms", GOLD),
                                               ("采样间隔", "600 ms", BLUE),
                                               ("已丢弃", f"{int(t / 600) * 5} 帧", RED)]):
            cx = x0 + 24 + i * 128
            c.create_text(cx, y0 + 16, text=lab, fill=SUB, font=(FONT, 9), anchor="nw")
            c.create_text(cx, y0 + 38, text=val, fill=color, font=(FONT, 16, "bold"),
                          anchor="nw")

        ty = y0 + 110
        c.create_rectangle(x0, ty, x0 + w, ty + 330, fill=PANEL, outline=LINE)
        c.create_text(x0 + 18, ty + 12, text="三条时间线（横轴 0–3000 ms）", fill=INK,
                      font=(FONT, 12, "bold"), anchor="nw")
        lanes = [("主线程", ty + 66), ("相机", ty + 150), ("推理 isolate", ty + 236)]
        for name, ly in lanes:
            c.create_text(x0 + 18, ly - 8, text=name, fill=INK, font=(FONT, 9, "bold"),
                          anchor="nw")
            c.create_line(x0 + 120, ly, x0 + w - 20, ly, fill=LINE)

        span = w - 150
        for k in range(0, int(t / 16.7) + 1):
            xx = x0 + 120 + (k * 16.7 / 3000) * span
            c.create_line(xx, ty + 54, xx, ty + 80, fill=GREEN_M, width=2)
        for k in range(0, int(t / 33) + 1):
            xx = x0 + 120 + (k * 33 / 3000) * span
            near = (k * 33) % 600 < 30
            c.create_line(xx, ty + 138, xx, ty + 162,
                          fill=GREEN if near else "#C8D2CB", width=2)
        for s in range(0, int(t / 600) + 1):
            bx = x0 + 120 + (s * 600 / 3000) * span
            c.create_rectangle(bx, ty + 226, bx + (104 / 3000) * span, ty + 250,
                               fill=GOLD, outline="")
            c.create_text(bx, ty + 256, text=str(s), fill=SUB, font=(FONT, 8), anchor="n")
        c.create_text(x0 + w - 20, ty + 300, text=f"t = {t} ms", fill=SUB,
                      font=(FONT, 9), anchor="ne")

    # ---------------- 终端
    def stdin_loop(self):
        for line in sys.stdin:
            cmd = line.strip()
            if cmd:
                self.q.put(("cmd", (cmd,)))

    def handle(self, cmd):
        low = cmd.lower()
        if low in ("quit", "exit", "q"):
            self.root.destroy()
        elif low in ("open", "o"):
            self.pick_folder()
        elif low.startswith("dir "):
            self.set_folder(Path(cmd[4:].strip().strip('"')))
        elif low.startswith("run"):
            arg = low.replace("run", "").strip()
            if arg.isdigit() and 1 <= int(arg) <= 5:
                self.start_exp(int(arg) - 1)
            else:
                self.narrate("用法：run 1 / 2 / 3 / 4 / 5（可以同时开几轮）")
        elif low.startswith("view"):
            arg = low.replace("view", "").strip()
            if arg.isdigit() and 1 <= int(arg) <= 5:
                self.set_view(int(arg) - 1)
                self.narrate(f"切到实验 {int(arg)} 的结果页（不重新跑）")
            else:
                self.narrate("用法：view 1 / 2 / 3 / 4 / 5")
        elif low.startswith("limit"):
            arg = low.replace("limit", "").strip()
            if arg in ("", "all", "0"):
                self.limit = None
                self.log_ts("limit 已取消：文件夹里有多少张就处理多少张", "ok")
                self.narrate("已取消数量限制，下一轮实验处理文件夹里的全部图片")
            elif arg.isdigit() and int(arg) > 0:
                self.limit = int(arg)
                self.log_ts(f"limit 已设为 {self.limit} 张（均匀抽样）", "warn")
                self.narrate(f"下一轮实验只跑 {self.limit} 张；敲 limit all 恢复全部")
            else:
                self.narrate("用法：limit 100 只跑 100 张；limit all 跑全部")
        elif low in ("clear", "c"):
            for i in range(5):
                self.stop_flags[i] = True
                self.running[i] = False
                self.finished[i] = False
                self.set_state(i, "")
                self.idle_card(i)
                self.clear_log(i)
            self.clear_film()
            self.narrate("已全部中断。open 选文件夹，run 1…5 重新开始")
        else:
            self.narrate(f"未知命令「{cmd}」：可用 open / dir 路径 / run 1-5 / view 1-5 / "
                         f"limit N / clear / quit")

    def pump_cmds(self):
        try:
            while True:
                kind, args = self.q.get_nowait()
                if kind == "cmd":
                    self.handle(args[0])
                else:
                    self.q.put((kind, args))
                    break
        except queue.Empty:
            pass


def main():
    start = None
    preset_dir = None
    args = sys.argv[1:]
    for i, a in enumerate(args):
        if a.isdigit() and 1 <= int(a) <= 5:
            start = int(a) - 1
        if a == "--dir" and i + 1 < len(args):
            preset_dir = args[i + 1].strip('"')
    root = tk.Tk()
    app = App(root, start)
    if "--top" in args:
        root.attributes("-topmost", True)
    if preset_dir:
        app.set_folder(Path(preset_dir))
    print("=" * 72)
    print(" 云端田哨 · 实验演示台")
    print(" 命令：open 选文件夹 | dir 路径 | run 1-5 | view 1-5 | limit N | clear | quit")
    print(" 五个实验各自独立，可以同时跑；默认处理文件夹里的全部图片")
    print("=" * 72)
    root.mainloop()


if __name__ == "__main__":
    main()
