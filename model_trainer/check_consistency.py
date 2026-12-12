# -*- coding: utf-8 -*-
"""模型转换一致性校验（PyTorch / ONNX / TFLite）

在三条链路上喂**完全相同的输入张量**，比较 top-1 类别是否一致，
用于回答"转换到底有没有付出精度代价"。

预处理刻意与 App 端保持一致（见 lib/services/model_inference_service.dart）：
整帧直接缩放 → RGB → /255 → 不裁剪、不做 letterbox。

用法：
    python check_consistency.py
    python check_consistency.py --weights "runs/xxx/weights/best.pt" --n 5
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
from pathlib import Path

import cv2
import numpy as np

IMGSZ = 320
VAL_DIR = Path(r"D:\datasets\plantvillage_224\val")
OUT_DIR = Path(r"runs\convert_exp")


def to_probs(x: np.ndarray) -> np.ndarray:
    """与 App 端 _postProcess 同规则：已归一化就直接用，否则补 softmax。

    ultralytics 分类头自带 softmax，实测三条链路输出和都为 1.0，
    所以这里主要走"直接使用"分支，避免二次 softmax 把置信度压成 1/39 量级。
    """
    x = x.astype(np.float32).ravel()
    if x.sum() > 0 and abs(x.sum() - 1.0) <= 0.05:
        return x
    e = np.exp(x - x.max())
    return e / e.sum()


def load_labels(path: Path) -> list[str]:
    return [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]


def pick_images(n: int) -> list[Path]:
    """按类别目录名排序后均匀取 n 个类，每类取第一张，保证每次结果可复现。"""
    classes = sorted([d for d in VAL_DIR.iterdir() if d.is_dir()])
    idx = np.linspace(0, len(classes) - 1, n).round().astype(int)
    imgs = []
    for i in sorted(set(idx)):
        files = sorted(classes[i].glob("*.*"))
        if files:
            imgs.append(files[0])
    return imgs


def preprocess(path: Path) -> np.ndarray:
    """BGR → RGB，直接缩放到 IMGSZ，/255。与 App 的 toRgbResized 同构。"""
    bgr = cv2.imread(str(path))
    if bgr is None:
        raise RuntimeError(f"读不到图片: {path}")
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    rgb = cv2.resize(rgb, (IMGSZ, IMGSZ), interpolation=cv2.INTER_NEAREST)
    return rgb.astype(np.float32) / 255.0


class TorchRuntime:
    name = "PyTorch"

    def __init__(self, weights: Path):
        from ultralytics import YOLO
        import torch

        self.torch = torch
        self.model = YOLO(str(weights)).model.eval()
        self.weights = weights

    def infer(self, chw: np.ndarray) -> np.ndarray:
        t = self.torch.from_numpy(chw[None]).float()
        with self.torch.no_grad():
            out = self.model(t)
        if isinstance(out, (tuple, list)):
            out = out[0]
        return out.numpy().ravel()


class OnnxRuntime:
    name = "ONNX"

    def __init__(self, onnx_path: Path):
        import onnxruntime as ort

        self.sess = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
        self.input_name = self.sess.get_inputs()[0].name

    def infer(self, chw: np.ndarray) -> np.ndarray:
        return self.sess.run(None, {self.input_name: chw[None].astype(np.float32)})[0].ravel()


class TfliteRuntime:
    def __init__(self, tflite_path: Path, tag: str):
        from ai_edge_litert.interpreter import Interpreter

        self.name = f"TFLite-{tag}"
        self.path = tflite_path
        # 必须用 model_content 传字节：LiteRT 的 C++ 文件接口打不开含中文的绝对路径
        # （本项目位于「护花使者APP」目录下，直接传绝对路径会报 Could not open）
        self.it = Interpreter(model_content=tflite_path.read_bytes(), num_threads=4)
        self.it.allocate_tensors()
        self.ind = self.it.get_input_details()[0]
        self.outd = self.it.get_output_details()[0]

    def infer(self, hwc: np.ndarray) -> np.ndarray:
        x = hwc[None].astype(self.ind["dtype"])
        self.it.set_tensor(self.ind["index"], x)
        self.it.invoke()
        return self.it.get_tensor(self.outd["index"]).astype(np.float32).ravel()


def timed(fn, arg, rounds: int = 20) -> tuple[np.ndarray, float]:
    out = fn(arg)
    ts = []
    for _ in range(rounds):
        t0 = time.perf_counter()
        fn(arg)
        ts.append((time.perf_counter() - t0) * 1000)
    return out, statistics.median(ts)


def run_check(weights, onnx, tflite, tflite16, n: int = 5,
              on_log=None, on_row=None, on_ready=None) -> dict:
    """执行一致性校验，供命令行与 GUI 共用。

    on_log(msg)                  过程日志
    on_ready(names, fp16_error)  三条链路加载完成，返回实际可用运行时名
    on_row(row)                  每算完一张图回调一行结果
    返回写入 JSON 的那份报告字典。
    """
    log = on_log or (lambda _m: None)
    labels = load_labels(Path(tflite).with_name("best_float32_labels.txt"))
    images = pick_images(n)

    runtimes: list = [TorchRuntime(Path(weights)), OnnxRuntime(Path(onnx))]
    try:
        runtimes.append(TfliteRuntime(Path(tflite), "fp32"))
    except Exception as e:  # noqa: BLE001
        log(f"[跳过] TFLite-fp32 无法加载: {e}")

    fp16_note = ""
    try:
        runtimes.append(TfliteRuntime(Path(tflite16), "fp16"))
    except Exception as e:  # noqa: BLE001
        fp16_note = str(e).splitlines()[0][:160]
        log(f"[兼容性] TFLite-fp16 在本机 CPU 上无法加载: {fp16_note}")

    if on_ready:
        on_ready([r.name for r in runtimes], fp16_note)

    rows = []
    agree_all = 0
    for i, img in enumerate(images, 1):
        hwc = preprocess(img)
        chw = hwc.transpose(2, 0, 1)
        truth = img.parent.name
        preds, probs, times, vecs = {}, {}, {}, {}
        for r in runtimes:
            arg = chw if r.name in ("PyTorch", "ONNX") else hwc
            try:
                raw, ms = timed(r.infer, arg)
                p = to_probs(raw)
                preds[r.name] = labels[int(p.argmax())]
                probs[r.name] = float(p.max())
                times[r.name] = round(ms, 1)
                vecs[r.name] = p
            except Exception as e:  # noqa: BLE001
                preds[r.name] = f"ERROR:{str(e)[:20]}"
                probs[r.name] = 0.0
                times[r.name] = -1

        ok = len(set(preds.values())) == 1
        agree_all += 1 if ok else 0
        # 与源模型（PyTorch）的整条概率向量最大偏差——转换保真度的硬指标
        delta = 0.0
        if "PyTorch" in vecs:
            for name, v in vecs.items():
                if name != "PyTorch":
                    delta = max(delta, float(np.abs(v - vecs["PyTorch"]).max()))
        row = {
            "index": i,
            "file": str(img),
            "truth": truth,
            "predictions": preds,
            "confidence": {k: round(v, 6) for k, v in probs.items()},
            "max_prob_delta_vs_pytorch": delta,
            "latency_ms_pc": times,
            "all_agree": ok,
        }
        rows.append(row)
        log(f"第 {i} 张 {truth} → " + " / ".join(preds.values()) + f"  偏差 {delta:.2e}")
        if on_row:
            on_row(row)

    report = {
        "input_size": IMGSZ,
        "preprocess": "整帧最近邻缩放到 320x320, RGB, /255（与 App 端一致）",
        "samples": len(images),
        "agree": agree_all,
        "runtimes": [r.name for r in runtimes],
        "fp16_load_error": fp16_note,
        "sizes_mb": {
            Path(p).name: round(Path(p).stat().st_size / 1024 / 1024, 2)
            for p in (tflite, tflite16)
            if Path(p).exists()
        },
        "rows": rows,
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "consistency_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return report


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--weights", default=r"runs\run_100-40-320\weights\best.pt")
    ap.add_argument("--onnx", default=r"runs\run_100-40-320\weights\best.onnx")
    ap.add_argument("--tflite", default=r"runs\run_100-40-320\weights\tflite\best_float32.tflite")
    ap.add_argument("--tflite16", default=r"runs\run_100-40-320\weights\tflite\best_float16.tflite")
    ap.add_argument("--n", type=int, default=5)
    args = ap.parse_args()

    print("\n" + "=" * 96)
    print(f"转换一致性校验  |  输入 {IMGSZ}x{IMGSZ}  |  样本 {args.n} 张")
    print("=" * 96)

    report = run_check(
        args.weights, args.onnx, args.tflite, args.tflite16, args.n,
        on_log=print,
    )

    names = report["runtimes"]
    print("-" * 96)
    print(f"{'#':<3}{'真实类别':<44}" + "".join(f"{n:<16}" for n in names) + f"{'最大偏差':>10}")
    for row in report["rows"]:
        cells = "".join(f"{row['predictions'][n][:14]:<16}" for n in names)
        mark = "" if row["all_agree"] else "  不一致"
        print(f"{row['index']:<3}{row['truth'][:42]:<44}{cells}"
              f"{row['max_prob_delta_vs_pytorch']:>10.2e}{mark}")

    total = report["samples"]
    agree = report["agree"]
    print("-" * 96)
    print(f"结论: {agree}/{total} 一致（{'全链路一致' if agree == total else '存在不一致'}）")
    for fn, mb in report["sizes_mb"].items():
        print(f"体积 {fn}: {mb} MB")
    print(f"\n报告已写入: {OUT_DIR / 'consistency_report.json'}")


if __name__ == "__main__":
    main()
