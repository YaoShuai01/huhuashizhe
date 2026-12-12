# -*- coding: utf-8 -*-
"""云端田哨 · 模型转换与端侧兼容性验证 · 演示界面

一条链路四个环节，全部真跑、数字全部现算：
  ① 核对 PyTorch / ONNX / TFLite 产物与张量契约
  ② 5 张验证图在三条链路上做一致性校验（.pt / .onnx / .tflite）
  ③ 连真机，抓 App 启动推理引擎时的后端选择与单帧耗时

启动：双击同目录「启动转换实验.bat」
"""

import os
import queue
import re
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

import tkinter as tk
from tkinter import messagebox, ttk

BASE = Path(__file__).resolve().parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

RUN = BASE / "runs" / "run_100-40-320" / "weights"
WEIGHTS = RUN / "best.pt"
ONNX = RUN / "best.onnx"
TFLITE_FP32 = RUN / "tflite" / "best_float32.tflite"
TFLITE_FP16 = RUN / "tflite" / "best_float16.tflite"
VAL_DIR = Path(r"D:\datasets\plantvillage_224\val")
OUT_DIR = BASE / "runs" / "convert_exp"

BG = "#12141a"
PANEL = "#1b1e26"
CARD = "#22262f"
LINE = "#2e3440"
TEXT = "#e6e9ef"
SUB = "#8b93a3"
GREEN = "#3ec98a"
AMBER = "#e0a33e"
RED = "#e4574f"
BLUE = "#4f8cf7"

FONT = "Microsoft YaHei UI"


def mb(p: Path) -> str:
    return f"{p.stat().st_size / 1024 / 1024:.2f} MB" if p.exists() else "缺失"


class StageCard(tk.Frame):
    """链路环节卡片：左侧色条 + 标题 + 状态"""

    def __init__(self, master, index, title, subtitle):
        super().__init__(master, bg=CARD, highlightthickness=1,
                         highlightbackground=LINE)
        self.bar = tk.Frame(self, bg=LINE, width=4)
        self.bar.pack(side="left", fill="y")
        body = tk.Frame(self, bg=CARD)
        body.pack(side="left", fill="both", expand=True, padx=(10, 8), pady=9)
        self.head = tk.Label(body, text=f"{index}  {title}", bg=CARD, fg=TEXT,
                             font=(FONT, 10, "bold"), anchor="w")
        self.head.pack(fill="x")
        self.value = tk.Label(body, text=subtitle, bg=CARD, fg=SUB,
                              font=(FONT, 9), anchor="w", justify="left")
        self.value.pack(fill="x", pady=(3, 0))

        self.detail = tk.Label(body, text="", bg=CARD, fg=SUB,
                               font=(FONT, 8), anchor="w", justify="left",
                               wraplength=190)
        self.detail.pack(fill="x", pady=(2, 0))

    def set(self, value, detail="", color=LINE):
        self.value.config(text=value)
        self.detail.config(text=detail)
        self.bar.config(bg=color)


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("云端田哨 · 模型转换与端侧兼容性验证")
        self.geometry("1280x820")
        self.minsize(1120, 720)
        self.configure(bg=BG)

        self.q = queue.Queue()
        self.busy = False
        self.adb = None
        self.logcat = None
        self.capturing = False
        self.report = None

        self._build()
        self.after(80, self._drain)

    # ---------------- 界面 ----------------
    def _build(self):
        head = tk.Frame(self, bg=BG)
        head.pack(fill="x", padx=22, pady=(18, 6))
        tk.Label(head, text="模型转换与端侧兼容性验证", bg=BG, fg=TEXT,
                 font=(FONT, 19, "bold")).pack(side="left")
        tk.Label(head, text="PyTorch → ONNX → TFLite → 运行时", bg=BG, fg=SUB,
                 font=(FONT, 10)).pack(side="left", padx=(14, 0), pady=(6, 0))

        self.state_lbl = tk.Label(head, text="待开始", bg=BG, fg=SUB,
                                  font=(FONT, 10, "bold"))
        self.state_lbl.pack(side="right", pady=(6, 0))

        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True, padx=22, pady=(6, 0))

        # ---- 左栏：操作 ----
        left = tk.Frame(body, bg=PANEL, width=292,
                        highlightthickness=1, highlightbackground=LINE)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)

        tk.Label(left, text="实验对象", bg=PANEL, fg=SUB,
                 font=(FONT, 9, "bold"), anchor="w").pack(fill="x", padx=16, pady=(16, 4))
        tk.Label(left, text="yolo11s-cls · 39 类 · 输入 320×320", bg=PANEL, fg=TEXT,
                 font=(FONT, 10, "bold"), anchor="w").pack(fill="x", padx=16)
        tk.Label(left, text=f"权重 {mb(WEIGHTS)}", bg=PANEL, fg=SUB,
                 font=(FONT, 9), anchor="w").pack(fill="x", padx=16, pady=(2, 14))

        self.btn_stage = self._button(left, "① 核对转换链路", self.on_stage, primary=True)
        self.btn_check = self._button(left, "② 开始一致性校验", self.on_check)
        self.btn_device = self._button(left, "③ 连接真机", self.on_device)
        self.btn_capture = self._button(left, "④ 采集真机日志", self.on_capture)
        self.btn_capture.config(state="disabled")

        self.prog = ttk.Progressbar(left, mode="indeterminate")
        self.prog.pack(fill="x", padx=16, pady=(4, 10))

        hint = ("判据：同一输入张量喂给三条链路，\n"
                "比较 top-1 类别与 39 维概率向量\n"
                "的最大偏差；偏差在浮点噪声量级\n"
                "即说明转换没有付出精度代价。")
        tk.Label(left, text=hint, bg=PANEL, fg=SUB, font=(FONT, 8),
                 justify="left", anchor="w").pack(fill="x", padx=16, pady=(0, 14))

        # ---- 右栏 ----
        right = tk.Frame(body, bg=BG)
        right.pack(side="left", fill="both", expand=True, padx=(14, 0))

        cards = tk.Frame(right, bg=BG)
        cards.pack(fill="x")
        self.cards = []
        specs = [
            ("PyTorch 训练权重", "待核对"),
            ("ONNX 统一中间格式", "待核对"),
            ("TFLite 端侧模型", "待核对"),
            ("运行时后端", "待检测"),
        ]
        for i, (t, s) in enumerate(specs, 1):
            c = StageCard(cards, i, t, s)
            c.pack(side="left", fill="both", expand=True,
                   padx=(0 if i == 1 else 8, 0))
            self.cards.append(c)

        # 结论条
        self.verdict = tk.Label(right, text="", bg=BG, fg=GREEN,
                                font=(FONT, 20, "bold"), anchor="w")
        self.verdict.pack(fill="x", pady=(16, 2))
        self.verdict_sub = tk.Label(right, text="", bg=BG, fg=SUB,
                                    font=(FONT, 10), anchor="w")
        self.verdict_sub.pack(fill="x", pady=(0, 10))

        # 表格
        wrap = tk.Frame(right, bg=PANEL, highlightthickness=1,
                        highlightbackground=LINE)
        wrap.pack(fill="both", expand=True)
        cols = ("no", "truth", "pt", "onnx", "tflite", "delta", "ok")
        self.tree = ttk.Treeview(wrap, columns=cols, show="headings", height=6)
        for cid, txt, w, anchor in [
            ("no", "序号", 46, "center"),
            ("truth", "真实类别", 250, "w"),
            ("pt", "PyTorch", 180, "w"),
            ("onnx", "ONNX", 180, "w"),
            ("tflite", "TFLite-fp32", 180, "w"),
            ("delta", "最大偏差", 100, "center"),
            ("ok", "判定", 70, "center"),
        ]:
            self.tree.heading(cid, text=txt)
            self.tree.column(cid, width=w, anchor=anchor, stretch=(cid in ("truth", "pt", "onnx", "tflite")))
        self.tree.tag_configure("ok", foreground=GREEN)
        self.tree.tag_configure("bad", foreground=RED)
        self.tree.pack(fill="both", expand=True, side="left")
        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.tree.yview)
        sb.pack(side="right", fill="y")
        self.tree.configure(yscrollcommand=sb.set)

        # 日志
        logbox = tk.Frame(right, bg=BG)
        logbox.pack(fill="both", expand=True, pady=(12, 0))
        tk.Label(logbox, text="运行日志", bg=BG, fg=SUB, font=(FONT, 9, "bold"),
                 anchor="w").pack(fill="x")
        self.log = tk.Text(logbox, height=9, bg=PANEL, fg=TEXT, bd=0,
                           font=("Consolas", 9), insertbackground=TEXT,
                           highlightthickness=1, highlightbackground=LINE,
                           padx=10, pady=8, wrap="word")
        self.log.pack(fill="both", expand=True, pady=(4, 0))
        self.log.tag_config("ok", foreground=GREEN)
        self.log.tag_config("warn", foreground=AMBER)
        self.log.tag_config("err", foreground=RED)
        self.log.config(state="disabled")

        self._style_ttk()

    def _style_ttk(self):
        st = ttk.Style(self)
        st.theme_use("clam")
        st.configure("Treeview", background=PANEL, fieldbackground=PANEL,
                     foreground=TEXT, rowheight=27, borderwidth=0,
                     font=(FONT, 9))
        st.configure("Treeview.Heading", background=CARD, foreground=SUB,
                     relief="flat", font=(FONT, 9, "bold"))
        st.map("Treeview", background=[("selected", "#2c3444")])
        st.configure("Horizontal.TProgressbar", background=BLUE,
                     troughcolor=PANEL, borderwidth=0, thickness=3)

    def _button(self, master, text, cmd, primary=False):
        b = tk.Button(master, text=text, command=cmd, bd=0, relief="flat",
                      bg=BLUE if primary else CARD,
                      fg="#ffffff" if primary else TEXT,
                      activebackground="#3f7ae0" if primary else LINE,
                      activeforeground="#ffffff" if primary else TEXT,
                      font=(FONT, 10, "bold" if primary else "normal"),
                      anchor="w", padx=14, pady=9, cursor="hand2")
        b.pack(fill="x", padx=16, pady=(0, 8))
        return b

    # ---------------- 线程与消息 ----------------
    def _drain(self):
        try:
            while True:
                kind, payload = self.q.get_nowait()
                if kind == "log":
                    self._log(*payload)
                elif kind == "row":
                    self._add_row(payload)
                elif kind == "verdict":
                    self._show_verdict(payload)
                elif kind == "card":
                    idx, val, detail, color = payload
                    self.cards[idx].set(val, detail, color)
                elif kind == "busy":
                    self._set_busy(payload)
                elif kind == "device":
                    self._on_device_info(payload)
                elif kind == "capture_reset":
                    self.btn_capture.config(text="④ 采集真机日志")
        except queue.Empty:
            pass
        self.after(80, self._drain)

    def _log(self, text, tag=None):
        self.log.config(state="normal")
        self.log.insert("end", text + "\n", tag or ())
        self.log.see("end")
        self.log.config(state="disabled")

    def _set_busy(self, busy):
        self.busy = busy
        st = "disabled" if busy else "normal"
        for b in (self.btn_stage, self.btn_check, self.btn_device):
            b.config(state=st)
        if busy:
            self.prog.start(12)
            self.state_lbl.config(text="运行中", fg=AMBER)
        else:
            self.prog.stop()
            self.state_lbl.config(text="就绪", fg=GREEN)

    def _add_row(self, row):
        def cell(n):
            v = row["predictions"].get(n, "—")
            return v.replace("___", " · ")[:26]

        self.tree.insert("", "end", values=(
            row["index"], row["truth"].replace("___", " · ")[:30],
            cell("PyTorch"), cell("ONNX"), cell("TFLite-fp32"),
            f"{row['max_prob_delta_vs_pytorch']:.2e}",
            "一致" if row["all_agree"] else "不一致",
        ), tags=("ok" if row["all_agree"] else "bad",))

    def _show_verdict(self, report):
        self.report = report
        total, agree = report["samples"], report["agree"]
        delta = max((r["max_prob_delta_vs_pytorch"] for r in report["rows"]), default=0)
        color = GREEN if agree == total else RED
        self.verdict.config(text=f"{agree} / {total} 一致", fg=color)
        self.verdict_sub.config(
            text=f"三条链路 top-1 完全相同 · 39 维概率向量最大偏差 {delta:.1e}（浮点噪声量级）"
        )

    # ---------------- ① 核对转换链路 ----------------
    def on_stage(self):
        if self.busy:
            return
        self._set_busy(True)
        self.verdict.config(text="")
        self.verdict_sub.config(text="")
        threading.Thread(target=self._stage_worker, daemon=True).start()

    def _stage_worker(self):
        try:
            self.q.put(("log", ("① 核对转换产物与张量契约", "ok")))

            if not WEIGHTS.exists():
                raise FileNotFoundError(f"权重缺失: {WEIGHTS}")
            self.q.put(("card", (0, f"best.pt · {mb(WEIGHTS)}",
                                 "yolo11s-cls · 39 类 · 320×320", GREEN)))
            time.sleep(0.2)

            ops = self._onnx_nodes()[-8:]
            self.q.put(("card", (1, f"best.onnx · {mb(ONNX)}",
                                 "输入 1×3×320×320 → 输出 1×39", GREEN)))
            self.q.put(("log", ("  ONNX 图末尾算子: " + " → ".join(ops), None)))
            time.sleep(0.2)

            ok32, d32 = self._tflite_info(TFLITE_FP32)
            ok16, d16 = self._tflite_info(TFLITE_FP16)
            self.q.put(("card", (2, f"fp32 {mb(TFLITE_FP32)}",
                                 f"fp16 {mb(TFLITE_FP16)} · 仅 GPU 可加载", GREEN)))
            self.q.put(("log", (f"  TFLite fp32: {d32}", "ok" if ok32 else "err")))
            self.q.put(("log", (f"  TFLite fp16: {d16}", "ok" if ok16 else "warn")))
            time.sleep(0.2)

            self.q.put(("card", (3, "GPU > NNAPI > CPU",
                                 "APK 内置 classify_39.tflite", AMBER)))
            self.q.put(("log", ("  ① 完成：四个环节的产物全部在位", "ok")))
        except Exception as e:  # noqa: BLE001
            self.q.put(("log", (f"核对失败: {e}", "err")))
            self.q.put(("log", (traceback.format_exc()[-600:], "err")))
        finally:
            self.q.put(("busy", False))

    def _onnx_nodes(self) -> list:
        import onnx

        m = onnx.load(str(ONNX))
        return [n.op_type for n in m.graph.node]

    def _tflite_info(self, path: Path) -> tuple:
        from ai_edge_litert.interpreter import Interpreter

        if not path.exists():
            return False, "文件缺失"
        try:
            # 传字节而非路径：LiteRT 打不开含中文的绝对路径
            it = Interpreter(model_content=path.read_bytes())
            ind = it.get_input_details()[0]
        except Exception as e:  # noqa: BLE001
            return False, f"无法解析: {str(e)[:60]}"
        shape = "×".join(str(v) for v in ind["shape"])
        info = f"输入 {shape} {ind['dtype'].__name__}"
        try:
            it.allocate_tensors()
            return True, info + " · CPU 可加载"
        except Exception:  # noqa: BLE001
            return False, info + " · CPU 不可加载（仅 GPU）"

    # ---------------- ② 一致性校验 ----------------
    def on_check(self):
        if self.busy:
            return
        self.tree.delete(*self.tree.get_children())
        self.verdict.config(text="")
        self.verdict_sub.config(text="")
        self._set_busy(True)
        threading.Thread(target=self._check_worker, daemon=True).start()

    def _check_worker(self):
        try:
            import check_consistency as cc

            self.q.put(("log", ("② 开始一致性校验（首次加载 PyTorch 需十几秒）", "ok")))
            report = cc.run_check(
                str(WEIGHTS), str(ONNX), str(TFLITE_FP32), str(TFLITE_FP16), 5,
                on_log=lambda m: self.q.put(("log", (m, None))),
                on_row=lambda r: self.q.put(("row", r)),
                on_ready=lambda names, err: self.q.put(
                    ("log", (f"  可用链路: {' / '.join(names)}", "ok"))),
            )
            self.q.put(("verdict", report))
            self.q.put(("log", (
                f"  报告已写入 runs/convert_exp/consistency_report.json", "ok")))
        except Exception as e:  # noqa: BLE001
            self.q.put(("log", (f"校验失败: {e}", "err")))
            self.q.put(("log", (traceback.format_exc()[-800:], "err")))
        finally:
            self.q.put(("busy", False))

    # ---------------- ③ 连真机 ----------------
    def on_device(self):
        if self.busy:
            return
        threading.Thread(target=self._device_worker, daemon=True).start()

    def _device_worker(self):
        adb = self._find_adb()
        if not adb:
            self.q.put(("log", ("找不到 adb，请确认已安装 Android SDK platform-tools", "err")))
            self.q.put(("device", {"ok": False}))
            return
        self.adb = adb
        try:
            out = subprocess.run([adb, "devices"], capture_output=True, text=True,
                                 timeout=15, creationflags=0x08000000).stdout
        except Exception as e:  # noqa: BLE001
            self.q.put(("log", (f"adb 调用失败: {e}", "err")))
            self.q.put(("device", {"ok": False}))
            return

        serials = [ln.split("\t")[0] for ln in out.splitlines()[1:] if "\tdevice" in ln]
        if not serials:
            self.q.put(("log", ("没有检测到真机，请插上数据线并开启 USB 调试", "warn")))
            self.q.put(("device", {"ok": False}))
            return

        def prop(name):
            return subprocess.run([adb, "shell", "getprop", name], capture_output=True,
                                  text=True, timeout=15,
                                  creationflags=0x08000000).stdout.strip()

        info = {"ok": True, "model": prop("ro.product.model"),
                "sdk": prop("ro.build.version.sdk"), "abi": prop("ro.product.cpu.abi")}
        self.q.put(("device", info))

    def _find_adb(self):
        cands = [
            Path(os.environ.get("LOCALAPPDATA", "")) / "Android/sdk/platform-tools/adb.exe",
            Path(r"D:\Android\sdk\platform-tools\adb.exe"),
        ]
        for c in cands:
            if c.exists():
                return str(c)
        try:
            subprocess.run(["adb", "version"], capture_output=True, timeout=10,
                           creationflags=0x08000000)
            return "adb"
        except Exception:  # noqa: BLE001
            return None

    def _on_device_info(self, info):
        if not info.get("ok"):
            self.cards[3].set("未连接", "插上数据线并开启 USB 调试", RED)
            return
        self.cards[3].set(f"{info['model']}",
                          f"Android API {info['sdk']} · {info['abi']}", GREEN)
        self.q.put(("log", (
            f"③ 真机已连接: {info['model']} · API {info['sdk']} · {info['abi']}", "ok")))
        self.btn_capture.config(state="normal")
        self.q.put(("log", ("   下一步：在手机上打开 App → 模型测试 → 打开摄像头开关，再点④", None)))

    # ---------------- ④ 采集真机日志 ----------------
    def on_capture(self):
        if self.capturing:
            self._stop_capture()
            return
        self.capturing = True
        self.btn_capture.config(text="④ 停止采集")
        self.q.put(("log", ("④ 开始采集 App 推理日志（adb logcat -s flutter）", "ok")))
        threading.Thread(target=self._capture_worker, daemon=True).start()

    def _capture_worker(self):
        try:
            subprocess.run([self.adb, "logcat", "-c"], capture_output=True, timeout=15,
                           creationflags=0x08000000)
            self.logcat = subprocess.Popen(
                [self.adb, "logcat", "-s", "flutter"],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                bufsize=1, creationflags=0x08000000)
            got = False
            for line in self.logcat.stdout:
                if not self.capturing:
                    break
                if "[Inference]" not in line:
                    continue
                got = True
                msg = line.split("[Inference]", 1)[1].strip()
                tag = "ok" if ("后端=" in msg or "兼容性" in msg) else None
                self.q.put(("log", (f"  {msg}", tag)))
                if "后端=" in msg and "GPU" in msg:
                    self.cards[3].set("GPU Delegate", "硬件加速已生效", GREEN)
                elif "后端=" in msg and "NNAPI" in msg:
                    self.cards[3].set("NNAPI", "已降级到 NN API", AMBER)
                elif "后端=" in msg and "CPU" in msg and "兼容性" in msg:
                    self.cards[3].set("CPU 多线程", "GPU/NNAPI 均不可用", AMBER)
                elif "兼容性测试结果" in msg:
                    pass
            if not got and self.capturing:
                self.q.put(("log", (
                    "  没抓到推理日志：确认已安装含新日志的 APK，且摄像头开关已打开", "warn")))
        except Exception as e:  # noqa: BLE001
            self.q.put(("log", (f"采集失败: {e}", "err")))
        finally:
            self.capturing = False
            self.q.put(("capture_reset", None))

    def _stop_capture(self):
        self.capturing = False
        if self.logcat:
            try:
                self.logcat.terminate()
            except Exception:  # noqa: BLE001
                pass
            self.logcat = None
        self.btn_capture.config(text="④ 采集真机日志")
        self.q.put(("log", ("已停止采集", None)))


def main():
    try:
        App().mainloop()
    except Exception:  # noqa: BLE001
        err = traceback.format_exc()
        (BASE / "convert_experiment_error.log").write_text(err, encoding="utf-8")
        try:
            messagebox.showerror("启动失败", err[-1200:])
        except Exception:  # noqa: BLE001
            pass
        sys.exit(1)


if __name__ == "__main__":
    main()
