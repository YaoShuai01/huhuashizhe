# -*- coding: utf-8 -*-
"""端侧输出归一化实验：概率输出 vs 原始分数输出

把 ONNX 图里 Softmax 之前的张量额外接出来，拿到同一张图的
「原始分数（logits）」与「概率（probs）」两份输出，然后按 App 的
_postProcess 逻辑分别处理，验证：

  1. 本模型输出总和≈1，走"直接使用"分支；
  2. 换成原始分数（总和不接近 1）时，补算稳定 softmax 后 top-1 不变；
  3. 若把原始分数直接当概率用，置信度会变成几十，界面阈值判定失效。

结果写入 runs/convert_exp/normalize_report.json，供报告图读取。
"""

import json
from pathlib import Path

import cv2
import numpy as np
import onnx
import onnxruntime as ort

BASE = Path(__file__).resolve().parent
RUN = BASE / "runs" / "run_100-40-320" / "weights"
ONNX = RUN / "best.onnx"
OUT = BASE / "runs" / "convert_exp"
VAL = Path(r"D:\datasets\plantvillage_224\val")
IMGSZ = 320


def app_postprocess(raw: np.ndarray) -> tuple[int, float, float, str]:
    """App 端 _postProcess 的等价实现。

    返回 (top1, 置信度, 输出总和, 走的分支)
    """
    x = np.asarray(raw, dtype=np.float64).ravel()
    s = float(x.sum())
    if s > 0 and abs(s - 1.0) <= 0.05:
        probs, branch = x, "直接使用"
    else:
        m = float(x.max())
        e = np.exp(x - m)          # 减最大值：稳定 softmax
        probs, branch = e / e.sum(), "补算 softmax"
    idx = int(probs.argmax())
    return idx, float(probs[idx]), s, branch


def naive_softmax(raw: np.ndarray) -> np.ndarray:
    """不做减最大值的朴素 softmax，用于对比数值稳定性"""
    e = np.exp(np.asarray(raw, dtype=np.float32))
    return e / e.sum()


def pick_images(n: int) -> list[Path]:
    classes = sorted([d for d in VAL.iterdir() if d.is_dir()])
    idx = np.linspace(0, len(classes) - 1, n).round().astype(int)
    out = []
    for i in sorted(set(idx)):
        files = sorted(classes[i].glob("*.*"))
        if files:
            out.append(files[0])
    return out


def main() -> None:
    labels = [ln.strip() for ln in
              (RUN / "tflite" / "best_float32_labels.txt").read_text(encoding="utf-8").splitlines()
              if ln.strip()]

    # 把 Softmax 的输入张量接成额外输出，得到原始分数
    model = onnx.load(str(ONNX))
    softmax_nodes = [n for n in model.graph.node if n.op_type == "Softmax"]
    logit_name = softmax_nodes[-1].input[0]
    if logit_name not in [o.name for o in model.graph.output]:
        model.graph.output.append(onnx.ValueInfoProto(name=logit_name))
    tmp = OUT / "_with_logits.onnx"
    OUT.mkdir(parents=True, exist_ok=True)
    onnx.save(model, str(tmp))

    sess = ort.InferenceSession(str(tmp), providers=["CPUExecutionProvider"])
    in_name = sess.get_inputs()[0].name
    out_names = [o.name for o in sess.get_outputs()]
    print(f"输出张量: {out_names}")

    rows = []
    for img in pick_images(5):
        bgr = cv2.imread(str(img))
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        rgb = cv2.resize(rgb, (IMGSZ, IMGSZ), interpolation=cv2.INTER_NEAREST)
        x = (rgb.astype(np.float32) / 255.0).transpose(2, 0, 1)[None]

        outs = dict(zip(out_names, sess.run(None, {in_name: x})))
        probs = outs[out_names[0]].ravel()
        logits = outs[out_names[-1]].ravel()

        i_p, c_p, s_p, br_p = app_postprocess(probs)
        i_l, c_l, s_l, br_l = app_postprocess(logits)
        naive = naive_softmax(logits)

        rows.append({
            "file": img.name,
            "truth": img.parent.name,
            "probs_sum": round(s_p, 6),
            "probs_top1": labels[i_p],
            "probs_conf": round(c_p, 6),
            "probs_branch": br_p,
            "logits_sum": round(s_l, 3),
            "logits_max": round(float(np.max(np.abs(logits))), 3),
            "logits_top1": labels[i_l],
            "logits_conf": round(c_l, 6),
            "logits_branch": br_l,
            "raw_as_prob_conf": round(float(np.max(logits)), 3),
            "naive_finite": bool(np.all(np.isfinite(naive))),
            "same_top1": labels[i_p] == labels[i_l],
        })
        print(f"{img.name[:26]:<28} Σprobs={s_p:.6f}  Σlogits={s_l:8.2f}  "
              f"top1一致={labels[i_p] == labels[i_l]}  置信度={c_l:.4f}")

    agree = sum(r["same_top1"] for r in rows)
    report = {
        "samples": len(rows),
        "same_top1": agree,
        "rows": rows,
        "note": "原始分数取自 ONNX 图中 Softmax 节点的输入张量",
    }
    (OUT / "normalize_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.unlink(missing_ok=True)
    print(f"\n归一化后 top-1 一致: {agree}/{len(rows)}")
    print(f"写入: {OUT / 'normalize_report.json'}")


if __name__ == "__main__":
    main()
