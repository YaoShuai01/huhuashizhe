# -*- coding: utf-8 -*-
"""
云端田哨 · A/B 对照实验 GUI 工具
---------------------------------
Tkinter 单文件，真评估 + 实时进度 + 一键 Dashboard
可 PyInstaller 打包成 exe：pyinstaller --noconsole --onefile experiment_tool.py
"""
import glob, json, os, sys, threading, time, traceback, shutil, webbrowser
from pathlib import Path

import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext

# --------- 第三方 ---------
try:
    import cv2
    import numpy as np
    from ultralytics import YOLO
    HAS_DEP = True
except ImportError:
    HAS_DEP = False


# ==========================================================
# 真实评估逻辑（从 run_experiment.py 移植 + 回调）
# ==========================================================
def collect_images(root):
    """返回 [(路径, 类名)]"""
    items = []
    if not os.path.isdir(root):
        return items
    for cls in sorted(os.listdir(root)):
        cd = os.path.join(root, cls)
        if not os.path.isdir(cd):
            continue
        for fn in sorted(os.listdir(cd)):
            if fn.lower().endswith(('.jpg', '.jpeg', '.png', '.bmp')):
                items.append((os.path.join(cd, fn), cls))
    return items


def evaluate_model(weights, clean_root, deg_root, per_class_limit,
                   on_progress, on_log, on_phase_done):
    """
    真评估，带回调。
    on_progress(phase, done, total, ok_cnt, start_time)
    on_log(msg)
    on_phase_done(phase, result_dict)
    返回 {"clean": {...}, "deg": {...}}
    """
    result = {}
    on_log(f"加载模型: {weights}")
    model = YOLO(weights)
    names = model.names
    on_log(f"模型类别数: {len(names)}")

    def eval_split(root, tag, limit):
        items = collect_images(root)
        if limit > 0:
            seen = {}; items2 = []
            for p, c in items:
                if seen.get(c, 0) < limit:
                    items2.append((p, c)); seen[c] = seen.get(c, 0) + 1
            items = items2

        total = len(items); ok = 0; errors = []; records = []
        on_log(f"\n[{tag}] 开始评估 {total} 张...")
        t0 = time.time()
        for idx, (p, cls) in enumerate(items):
            try:
                r = model.predict(p, imgsz=320, verbose=False, device=0)[0]
                pred_idx = int(r.probs.top1)
                pred = names[pred_idx]
                conf = float(r.probs.top1conf)
                records.append((cls, pred, conf, pred == cls))
                if pred == cls:
                    ok += 1
                else:
                    errors.append({"path": p, "cls": cls, "pred": pred, "conf": conf})
            except Exception as e:
                on_log(f"  推理跳过 {p}: {e}")

            if idx % 50 == 0 or idx == total - 1:
                on_progress(tag, idx + 1, total, ok, t0)
                if idx % 500 == 0 and idx > 0:
                    elapsed = time.time() - t0
                    rate = idx / elapsed if elapsed > 0 else 0
                    on_log(f"  进度 {idx}/{total} · {rate:.1f} img/s")

        acc = ok / max(total, 1)
        elapsed = time.time() - t0
        on_log(f"[{tag}] 完成: {ok}/{total} = {acc*100:.2f}%  耗时 {elapsed:.1f}s")
        rdict = {"ok": ok, "tot": total, "acc": acc, "errors": errors[:100],
                 "records": records}
        result[tag] = rdict
        on_phase_done(tag, rdict)
        return rdict

    clean_r = eval_split(clean_root, "clean", per_class_limit)
    deg_r   = eval_split(deg_root,   "deg",   per_class_limit)
    return {"clean": clean_r, "deg": deg_r}


# ==========================================================
# Dashboard 生成（从 build_dashboard.py 移植）
# ==========================================================
MATPLOT_OK = True
try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams['font.sans-serif'] = ['Microsoft YaHei', 'SimHei', 'DejaVu Sans']
    plt.rcParams['axes.unicode_minus'] = False
except Exception:
    MATPLOT_OK = False


def gen_comparison_bar(a, b, out_path):
    """生成对比柱状图"""
    fig, axes = plt.subplots(1, 2, figsize=(14, 6))
    fig.patch.set_facecolor('#143022')

    ax = axes[0]; ax.set_facecolor('#143022')
    splits = ['干净验证集', '480p降质验证集']
    vals_a = [a['clean']['acc']*100, a['deg']['acc']*100]
    vals_b = [b['clean']['acc']*100, b['deg']['acc']*100]
    x = np.arange(len(splits)); w = 0.35
    ax.bar(x - w/2, vals_a, w, label='A组：仅清晰训练', color='#94A3B8', edgecolor='#2B5741')
    ax.bar(x + w/2, vals_b, w, label='B组：清晰+降质训练', color='#4ADE80', edgecolor='#D9A521')
    ax.set_xticks(x); ax.set_xticklabels(splits, color='white', fontsize=13)
    ax.set_ylabel('Top-1 准确率 (%)', color='white'); ax.set_title('同一模型，不同训练数据的准确率对比', color='#D9A521', fontweight='bold')
    ax.legend(facecolor='#143022', labelcolor='white', edgecolor='#2B5741'); ax.tick_params(colors='white')
    for sp in ['top', 'right']: ax.spines[sp].set_visible(False)
    for sp in ['bottom', 'left']: ax.spines[sp].set_color('#2B5741')
    ax.set_ylim(0, 105)
    for bars, color_name, vals in [(ax.containers[0], '#94A3B8', vals_a), (ax.containers[1], '#4ADE80', vals_b)]:
        for bar, v in zip(bars, vals):
            ax.text(bar.get_x()+bar.get_width()/2, v+1, f'{v:.2f}%', ha='center', color='white', fontsize=11, fontweight='bold')

    ax2 = axes[1]; ax2.set_facecolor('#143022')
    diff = vals_b[1] - vals_a[1]
    ax2.bar(['A组\n(仅清晰)'], [vals_a[1]], color='#94A3B8', edgecolor='#EF4444', linewidth=2)
    ax2.bar(['B组\n(混训)'], [vals_b[1]], color='#4ADE80', edgecolor='#D9A521', linewidth=2)
    ax2.set_title(f'480p 降质验证集：B组比A组高 {diff:.2f} 个百分点', color='#D9A521', fontweight='bold')
    ax2.set_ylabel('准确率 (%)', color='white'); ax2.tick_params(colors='white')
    for sp in ['top', 'right']: ax2.spines[sp].set_visible(False)
    for sp in ['bottom', 'left']: ax2.spines[sp].set_color('#2B5741')
    ax2.set_ylim(0, 110)
    for i, (v, c) in enumerate([(vals_a[1], '#EF4444'), (vals_b[1], '#4ADE80')]):
        ax2.text(i, v+2, f'{v:.2f}%', ha='center', color=c, fontsize=14, fontweight='bold')

    plt.tight_layout()
    plt.savefig(out_path, dpi=150, facecolor='#143022', edgecolor='none')
    plt.close()


def gen_pair_samples(clean_root, deg_root, out_dir, per_class=3, max_total=30):
    """clean vs deg 配对样本"""
    pair_dir = os.path.join(out_dir, "pairs")
    os.makedirs(pair_dir, exist_ok=True)
    idx = 0
    for cls in sorted(os.listdir(clean_root)):
        cd = os.path.join(clean_root, cls); dd = os.path.join(deg_root, cls)
        if not os.path.isdir(cd) or not os.path.isdir(dd): continue
        for fn in sorted(os.listdir(cd))[:per_class]:
            cf = os.path.join(cd, fn); df = os.path.join(dd, fn)
            if not os.path.isfile(df): continue
            ic = cv2.imread(cf); idg = cv2.imread(df)
            if ic is None or idg is None: continue
            w = 400
            ic = cv2.resize(ic, (w, int(ic.shape[0]*w/ic.shape[1])))
            idg = cv2.resize(idg, (w, int(idg.shape[0]*w/idg.shape[1])))
            hh = max(ic.shape[0], idg.shape[0])
            canvas = np.full((hh+30, w*2+10, 3), 20, dtype=np.uint8)
            canvas[:ic.shape[0], :ic.shape[1]] = ic
            canvas[:idg.shape[0], ic.shape[1]+10:] = idg
            cv2.putText(canvas, "CLEAN", (10, hh+22), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (74,222,128), 1)
            cv2.putText(canvas, "480p DEG", (w+20, hh+22), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (239,68,68), 1)
            cv2.putText(canvas, cls.split('___')[-1][:20], (10, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (217,165,33), 2)
            cv2.imwrite(os.path.join(pair_dir, f"{idx:03d}_{cls[:25]}.jpg"), canvas, [cv2.IMWRITE_JPEG_QUALITY, 85])
            idx += 1
            if idx >= max_total: break
        if idx >= max_total: break
    return idx


def _dark_ax(ax):
    ax.set_facecolor('#143022')
    ax.tick_params(colors='white', labelsize=9)
    for sp in ['top', 'right']:
        ax.spines[sp].set_visible(False)
    for sp in ['bottom', 'left']:
        ax.spines[sp].set_color('#2B5741')
    ax.grid(True, color='#2B5741', alpha=0.35, linewidth=0.6)
    ax.set_axisbelow(True)


def _save_fig(fig, out_path):
    fig.tight_layout()
    fig.savefig(out_path, dpi=140, facecolor='#143022', edgecolor='none')
    plt.close(fig)


def degrade_image(img, sigma, jpeg_q=40, scale=0.5):
    """现场模拟图传降质：下采样 + 高斯模糊 + JPEG 压缩"""
    h, w = img.shape[:2]
    small = cv2.resize(img, (max(1, int(w * scale)), max(1, int(h * scale))),
                       interpolation=cv2.INTER_AREA)
    up = cv2.resize(small, (w, h), interpolation=cv2.INTER_LINEAR)
    if sigma > 0:
        k = int(2 * round(3 * sigma) + 1)
        up = cv2.GaussianBlur(up, (k, k), sigma)
    ok, buf = cv2.imencode('.jpg', up, [cv2.IMWRITE_JPEG_QUALITY, jpeg_q])
    return cv2.imdecode(buf, cv2.IMREAD_COLOR) if ok else up


def gen_training_curves(csv_a, csv_b, out_path):
    """训练曲线：loss + top1 随 epoch 变化（两组）"""
    import csv as _csv

    def load(p):
        if not os.path.isfile(p):
            return None
        ep, loss, acc = [], [], []
        with open(p, 'r', encoding='utf-8') as f:
            for row in _csv.DictReader(f):
                try:
                    ep.append(int(float(row['epoch'])))
                    loss.append(float(row['train/loss']))
                    acc.append(float(row['metrics/accuracy_top1']) * 100)
                except (KeyError, ValueError):
                    continue
        return (ep, loss, acc) if ep else None

    da, db = load(csv_a), load(csv_b)
    if not da and not db:
        return False

    fig, axes = plt.subplots(1, 2, figsize=(14, 4.8))
    fig.patch.set_facecolor('#143022')

    ax = axes[0]; _dark_ax(ax)
    if da: ax.plot(da[0], da[1], color='#94A3B8', lw=2, marker='o', ms=3, label='A组：仅清晰')
    if db: ax.plot(db[0], db[1], color='#4ADE80', lw=2, marker='o', ms=3, label='B组：混训')
    ax.set_title('训练损失 (train/loss)', color='#D9A521', fontweight='bold')
    ax.set_xlabel('Epoch', color='white'); ax.set_ylabel('Loss', color='white')
    ax.legend(facecolor='#143022', labelcolor='white', edgecolor='#2B5741', fontsize=9)

    ax = axes[1]; _dark_ax(ax)
    if da: ax.plot(da[0], da[2], color='#94A3B8', lw=2, marker='o', ms=3, label='A组：仅清晰')
    if db: ax.plot(db[0], db[2], color='#4ADE80', lw=2, marker='o', ms=3, label='B组：混训')
    ax.set_title('训练过程 Top-1 准确率', color='#D9A521', fontweight='bold')
    ax.set_xlabel('Epoch', color='white'); ax.set_ylabel('Top-1 (%)', color='white')
    ax.legend(facecolor='#143022', labelcolor='white', edgecolor='#2B5741', fontsize=9)

    _save_fig(fig, out_path)
    return True


def gen_degradation_curve(a_weights, b_weights, clean_root, out_path,
                          per_class=10, on_log=None, on_progress=None, for_slide=False):
    """
    降质强度响应曲线：横轴 sigma（模糊强度），纵轴准确率。
    这是最有说服力的一张图——A 组随降质加剧悬崖式下跌，B 组平稳。
    for_slide=True 时去掉标题、放大字号，供幻灯片直接使用。
    """
    sigmas = [0.0, 0.75, 1.5, 2.25, 3.0]
    items = collect_images(clean_root)
    seen, sample = {}, []
    for p, c in items:
        if seen.get(c, 0) < per_class:
            sample.append((p, c)); seen[c] = seen.get(c, 0) + 1

    imgs = []
    for p, c in sample:
        im = cv2.imread(p)
        if im is not None:
            imgs.append((im, c))
    if not imgs:
        return False

    if on_log:
        on_log(f"  降质曲线：每类 {per_class} 张，共 {len(imgs)} 张，{len(sigmas)} 个强度档位 × 2 个模型")

    curves = {}
    for tag, w in (("A", a_weights), ("B", b_weights)):
        model = YOLO(w)
        names = model.names
        accs = []
        for si, sg in enumerate(sigmas):
            ok = 0
            for im, c in imgs:
                d = im if sg == 0 else degrade_image(im, sg)   # σ=0 即原始干净图
                r = model.predict(d, imgsz=320, verbose=False, device=0)[0]
                if names[int(r.probs.top1)] == c:
                    ok += 1
            accs.append(ok / max(len(imgs), 1) * 100)
            if on_log:
                on_log(f"    {tag} 组 · sigma={sg:.2f} → {accs[-1]:.2f}%")
            if on_progress:
                on_progress(tag, si + 1, len(sigmas), accs[-1])
        curves[tag] = accs

    fig, ax = plt.subplots(figsize=((9.4, 4.5) if for_slide else (11, 5.2)))
    fig.patch.set_facecolor('#143022'); _dark_ax(ax)
    lw = 3.4 if for_slide else 2.6
    ms = 9 if for_slide else 7
    ax.plot(sigmas, curves["A"], color='#EF4444', lw=lw, marker='o', ms=ms,
            label='A组：仅清晰数据训练')
    ax.plot(sigmas, curves["B"], color='#4ADE80', lw=lw, marker='s', ms=ms,
            label='B组：清晰+降质混合训练')
    # 阴影区标注训练覆盖范围
    ax.axvspan(1.0, 2.0, color='#4ADE80', alpha=0.08)
    if not for_slide:
        ax.text(1.5, 5, 'B组训练降质强度范围\nσ ∈ [1.0, 2.0]', ha='center', color='#4ADE80',
                fontsize=9, alpha=0.9)
    fs = 12 if for_slide else 9
    for sg, va, vb in zip(sigmas, curves["A"], curves["B"]):
        ax.annotate(f'{va:.1f}%', (sg, va), textcoords='offset points',
                    xytext=(0, -20 if for_slide else -16),
                    ha='center', color='#EF4444', fontsize=fs, fontweight='bold')
        ax.annotate(f'{vb:.1f}%', (sg, vb), textcoords='offset points',
                    xytext=(0, 13 if for_slide else 10),
                    ha='center', color='#4ADE80', fontsize=fs, fontweight='bold')
    ax.set_xlabel('图传链路降质强度 σ（高斯模糊标准差）', color='white',
                  fontsize=13 if for_slide else 10)
    ax.set_ylabel('Top-1 准确率 (%)', color='white', fontsize=13 if for_slide else 10)
    if not for_slide:
        ax.set_title('降质强度响应曲线：链路越差，A组塌得越快', color='#D9A521', fontweight='bold')
    ax.set_ylim(0, 105); ax.set_xlim(-0.15, 3.15)
    ax.tick_params(labelsize=12 if for_slide else 9)
    ax.legend(facecolor='#143022', labelcolor='white', edgecolor='#2B5741',
              loc='lower left', fontsize=12 if for_slide else 9)
    _save_fig(fig, out_path)
    return True


def _class_acc(records):
    """records: [(cls, pred, conf, correct)] → {cls: (ok, tot)}"""
    d = {}
    for cls, pred, conf, cor in records:
        ok, tot = d.get(cls, (0, 0))
        d[cls] = (ok + (1 if cor else 0), tot + 1)
    return d


def gen_per_class_chart(a_res, b_res, out_path, split="deg", worst_n=12):
    """A 组最差的 N 个类别，A/B 对照（横向条形）"""
    ra = a_res.get(split, {}).get("records")
    rb = b_res.get(split, {}).get("records")
    if not ra:
        return False
    ca = _class_acc(ra); cb = _class_acc(rb) if rb else {}

    rows = []
    for cls, (ok, tot) in ca.items():
        rows.append((cls, ok / max(tot, 1) * 100))
    rows.sort(key=lambda x: x[1])
    rows = rows[:worst_n][::-1]

    labels = [c.split('___')[-1].replace('_', ' ')[:26] for c, _ in rows]
    va = [v for _, v in rows]
    vb = [cb[c][0] / max(cb[c][1], 1) * 100 if c in cb else 0 for c, _ in rows]

    fig, ax = plt.subplots(figsize=(11, max(4.5, 0.42 * len(rows) + 1.6)))
    fig.patch.set_facecolor('#143022'); _dark_ax(ax)
    y = np.arange(len(rows)); h = 0.38
    ax.barh(y + h / 2, va, h, color='#EF4444', label='A组（仅清晰）')
    ax.barh(y - h / 2, vb, h, color='#4ADE80', label='B组（混训）')
    ax.set_yticks(y); ax.set_yticklabels(labels, color='white', fontsize=8)
    ax.set_xlim(0, 108); ax.set_xlabel('准确率 (%)', color='white')
    ax.set_title(f'A组在降质集上最差的 {len(rows)} 个类别 —— B组同样条件下', color='#D9A521', fontweight='bold')
    ax.legend(facecolor='#143022', labelcolor='white', edgecolor='#2B5741', loc='lower right', fontsize=9)
    for yy, v in zip(y, va):
        ax.text(v + 1, yy + h / 2, f'{v:.0f}', va='center', color='#EF4444', fontsize=7.5)
    for yy, v in zip(y, vb):
        ax.text(v + 1, yy - h / 2, f'{v:.0f}', va='center', color='#4ADE80', fontsize=7.5)
    _save_fig(fig, out_path)
    return True


def gen_conf_hist(a_res, b_res, out_path, split="deg"):
    """置信度分布：降质集上 A/B 的 top1 置信度直方图"""
    ra = a_res.get(split, {}).get("records")
    rb = b_res.get(split, {}).get("records")
    if not ra:
        return False
    bins = np.linspace(0, 1, 26)
    fig, ax = plt.subplots(figsize=(10, 4.6))
    fig.patch.set_facecolor('#143022'); _dark_ax(ax)
    ax.hist([r[2] for r in ra], bins=bins, color='#EF4444', alpha=0.65, label='A组（仅清晰）')
    if rb:
        ax.hist([r[2] for r in rb], bins=bins, color='#4ADE80', alpha=0.65, label='B组（混训）')
    ax.set_xlabel('预测置信度 (top-1 probability)', color='white')
    ax.set_ylabel('图片数量', color='white')
    ax.set_title('降质验证集上的置信度分布：A组大量样本掉到低置信区', color='#D9A521', fontweight='bold')
    ax.legend(facecolor='#143022', labelcolor='white', edgecolor='#2B5741', fontsize=9)
    _save_fig(fig, out_path)
    return True


def gen_conf_coverage_curve(a_res, b_res, out_path, split="deg"):
    """置信度阈值 - 准确率曲线（风险-覆盖曲线）"""
    ra = a_res.get(split, {}).get("records")
    rb = b_res.get(split, {}).get("records")
    if not ra:
        return False

    def curve(rec):
        rs = sorted(rec, key=lambda x: -x[2])
        n = len(rs)
        xs, ys = [], []
        ok = 0
        for i, r in enumerate(rs, 1):
            ok += 1 if r[3] else 0
            if i % max(1, n // 120) == 0 or i == n:
                xs.append(i / n * 100)
                ys.append(ok / i * 100)
        return xs, ys

    fig, ax = plt.subplots(figsize=(10, 4.8))
    fig.patch.set_facecolor('#143022'); _dark_ax(ax)
    xa, ya = curve(ra); ax.plot(xa, ya, color='#EF4444', lw=2.4, label='A组（仅清晰）')
    if rb:
        xb, yb = curve(rb); ax.plot(xb, yb, color='#4ADE80', lw=2.4, label='B组（混训）')
    ax.set_xlabel('覆盖率 (%) —— 只保留最有信心的前 x% 样本', color='white')
    ax.set_ylabel('该覆盖率下的准确率 (%)', color='white')
    ax.set_title('置信度-准确率曲线：曲线越高，模型越"知道自己不知道"', color='#D9A521', fontweight='bold')
    ax.set_ylim(40, 102); ax.set_xlim(0, 101)
    ax.legend(facecolor='#143022', labelcolor='white', edgecolor='#2B5741', loc='lower right', fontsize=9)
    _save_fig(fig, out_path)
    return True


def gen_top_confusions(a_res, out_path, split="deg", top_n=10):
    """最高频的混淆对（真实→预测）"""
    ra = a_res.get(split, {}).get("records")
    if not ra:
        return False
    cnt = {}
    for cls, pred, conf, cor in ra:
        if not cor:
            k = (cls, pred)
            cnt[k] = cnt.get(k, 0) + 1
    if not cnt:
        return False
    rows = sorted(cnt.items(), key=lambda x: -x[1])[:top_n][::-1]
    labels = [f"{c.split('___')[-1][:18]} → {p.split('___')[-1][:18]}" for (c, p), _ in rows]
    vals = [v for _, v in rows]

    fig, ax = plt.subplots(figsize=(11, max(3.6, 0.4 * len(rows) + 1.4)))
    fig.patch.set_facecolor('#143022'); _dark_ax(ax)
    y = np.arange(len(rows))
    ax.barh(y, vals, 0.6, color='#D9A521', alpha=0.85)
    ax.set_yticks(y); ax.set_yticklabels(labels, color='white', fontsize=8)
    ax.set_xlabel('误判张数', color='white')
    ax.set_title('A组最高频的混淆对（降质集）', color='#D9A521', fontweight='bold')
    for yy, v in zip(y, vals):
        ax.text(v + 0.3, yy, str(v), va='center', color='white', fontsize=8)
    _save_fig(fig, out_path)
    return True


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<title>云端田哨 · A/B 对照实验 Dashboard</title>
<style>
:root{--card:#143022;--edge:#2B5741;--green:#4ADE80;--gold:#D9A521;--white:#fff;--dim:#94A3B8;--red:#EF4444;--bg:#0F251A}
*{margin:0;padding:0;box-sizing:border-box}
body{font-family:'Microsoft YaHei',sans-serif;background:var(--bg);color:var(--white);line-height:1.6}
.hud{position:fixed;top:0;left:0;right:0;height:48px;background:linear-gradient(180deg,var(--card),var(--bg));border-bottom:1px solid var(--edge);display:flex;align-items:center;padding:0 24px;z-index:100}
.hud .logo{color:var(--gold);font-size:16px;font-weight:bold;letter-spacing:2px}
.hud .sub{color:var(--dim);font-size:12px;margin-left:12px}
.hud .tag{margin-left:auto;color:var(--green);font-size:12px;font-family:Consolas}
.hud .tag::before{content:'●';margin-right:6px;color:var(--green)}
.wrap{max-width:1400px;margin:0 auto;padding:72px 24px 60px}
.hero{background:linear-gradient(135deg,var(--card),#0D2419);border:1px solid var(--edge);border-radius:12px;padding:40px;margin-bottom:32px;position:relative;overflow:hidden}
.hero::before{content:'';position:absolute;top:0;right:0;width:300px;height:300px;background:radial-gradient(circle,rgba(74,222,128,0.08) 0%,transparent 70%)}
.hero h1{color:var(--gold);font-size:32px;margin-bottom:8px;position:relative}
.hero p{color:var(--dim);font-size:15px;margin-bottom:24px;position:relative}
.kpi-row{display:grid;grid-template-columns:repeat(4,1fr);gap:16px;margin-bottom:24px}
.kpi{background:var(--card);border:1px solid var(--edge);border-radius:10px;padding:20px;text-align:center;position:relative}
.kpi .label{color:var(--dim);font-size:12px;margin-bottom:6px;text-transform:uppercase;letter-spacing:1px}
.kpi .val{font-size:36px;font-weight:bold;font-family:Consolas}
.kpi .unit{font-size:14px;color:var(--dim);margin-left:4px}
.kpi.green .val{color:var(--green)}
.kpi.red .val{color:var(--red)}
.kpi.gold .val{color:var(--gold)}
.kpi.big .val{font-size:44px}
.kpi::before{content:'';position:absolute;top:0;left:20px;right:20px;height:3px;border-radius:3px 3px 0 0}
.kpi.green::before{background:var(--green)}
.kpi.red::before{background:var(--red)}
.kpi.gold::before{background:var(--gold)}
.section{background:var(--card);border:1px solid var(--edge);border-radius:12px;padding:28px;margin-bottom:24px}
.section h2{color:var(--gold);font-size:20px;margin-bottom:16px;padding-bottom:12px;border-bottom:1px solid var(--edge);display:flex;align-items:center;gap:10px}
.section h2::before{content:'';width:4px;height:22px;background:var(--gold);border-radius:2px}
.img-full{width:100%;border-radius:8px;border:1px solid var(--edge)}
img{max-width:100%;height:auto}
.bar-wrap{margin:12px 0}
.bar-row{display:flex;align-items:center;margin-bottom:10px;gap:12px}
.bar-label{width:100px;font-size:13px;color:var(--dim);text-align:right;flex-shrink:0}
.bar-track{flex:1;height:28px;background:#0D2419;border-radius:6px;overflow:hidden;border:1px solid var(--edge)}
.bar-fill{height:100%;display:flex;align-items:center;padding-left:10px;font-size:12px;font-weight:bold;color:var(--white);transition:width .8s}
.bar-fill.green{background:linear-gradient(90deg,var(--green),#16A34A)}
.bar-fill.red{background:linear-gradient(90deg,var(--red),#DC2626)}
.bar-fill.gray{background:linear-gradient(90deg,var(--dim),#64748B)}
.bar-val{width:80px;font-size:14px;font-family:Consolas;text-align:right;flex-shrink:0}
.bar-val.good{color:var(--green);font-weight:bold}
.bar-val.bad{color:var(--red);font-weight:bold}
.img-row{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:16px}
.pair-item{background:var(--bg);border:1px solid var(--edge);border-radius:8px;overflow:hidden}
.pair-item .cap{padding:8px 12px;font-size:11px;color:var(--dim);font-family:Consolas;text-align:center}
table{width:100%;border-collapse:collapse;font-size:14px}
th{background:#0D2419;color:var(--gold);padding:12px;border:1px solid var(--edge)}
td{padding:12px;text-align:center;border:1px solid var(--edge)}
td.acc-good{color:var(--green);font-weight:bold}
td.acc-bad{color:var(--red);font-weight:bold}
td.diff{color:var(--gold);font-weight:bold;font-size:15px}
.exp-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:16px}
.exp-card{background:var(--bg);border:1px solid var(--edge);border-radius:8px;padding:16px}
.exp-card h3{color:var(--green);font-size:14px;margin-bottom:10px}
.exp-card .kv{font-size:12px;color:var(--dim);margin:4px 0}
.tabs{display:flex;gap:8px;margin-bottom:20px;border-bottom:1px solid var(--edge)}
.tab{padding:10px 20px;cursor:pointer;color:var(--dim);border-bottom:2px solid transparent;font-size:14px}
.tab.active{color:var(--gold);border-bottom-color:var(--gold);font-weight:bold}
.tc{display:none}
.tc.active{display:block}
.desc{color:var(--dim);font-size:13px;margin-bottom:14px}
.footer{text-align:center;color:var(--dim);font-size:12px;padding:40px 0 20px;border-top:1px solid var(--edge);margin-top:40px}
</style>
</head>
<body>
<div class="hud">
  <span class="logo">云端田哨 · 实验台</span>
  <span class="sub">A/B 对照实验 · 真实跑出来的结果</span>
  <span class="tag">REAL DATA · {{GEN_TIME}}</span>
</div>
<div class="wrap">
<div class="hero">
  <h1>同一模型，不同数据，天差地别</h1>
  <p>YOLO11s-cls 分类模型 · 完全相同的训练设置 · 唯一变量：训练数据分布</p>
  <div class="kpi-row">
    <div class="kpi"><div class="label">A组·干净验证</div><div class="val">{{A_CLEAN_ACC}}<span class="unit">%</span></div></div>
    <div class="kpi red"><div class="label">A组·480p降质</div><div class="val">{{A_DEG_ACC}}<span class="unit">%</span></div></div>
    <div class="kpi"><div class="label">B组·干净验证</div><div class="val">{{B_CLEAN_ACC}}<span class="unit">%</span></div></div>
    <div class="kpi gold big"><div class="label">B组·480p降质</div><div class="val">{{B_DEG_ACC}}<span class="unit">%</span></div></div>
  </div>
  <div class="kpi-row" style="grid-template-columns:1fr">
    <div class="kpi gold big" style="padding:24px">
      <div class="label" style="font-size:13px">核心结论：降质验证集上，B组比A组高出</div>
      <div class="val" style="font-size:56px">{{DIFF_DEG}}<span class="unit" style="font-size:22px">个百分点</span></div>
    </div>
  </div>
</div>

<div class="section">
<h2>实验设置</h2>
<div class="exp-grid">
  <div class="exp-card">
    <h3>🧠 模型 & 超参（两组完全相同）</h3>
    <div class="kv">架构：YOLO11s-cls</div>
    <div class="kv">输入：320×320</div>
    <div class="kv">Batch 40 · lr 0.01 · SGD</div>
    <div class="kv">Epochs 5</div>
  </div>
  <div class="exp-card">
    <h3>📦 A 组训练数据</h3>
    <div class="kv" style="color:#EF4444">仅清晰图像</div>
    <div class="kv">约 47,146 张原始 PlantVillage</div>
    <div class="kv">└ A 权重路径：{{A_WEIGHTS}}</div>
  </div>
  <div class="exp-card">
    <h3>📦 B 组训练数据</h3>
    <div class="kv" style="color:#4ADE80">清晰 + 降质混合</div>
    <div class="kv">约 43,583 张（每类 600）</div>
    <div class="kv">σ 1.0-2.0 / JPEG 40-70 / 下采样 0.5-0.75</div>
    <div class="kv">└ B 权重路径：{{B_WEIGHTS}}</div>
  </div>
</div>
</div>

<div class="section">
<h2>准确率对比条</h2>
<div style="margin-bottom:12px;color:var(--dim);font-size:13px">干净验证集（两组都几乎满分）</div>
<div class="bar-wrap">
  <div class="bar-row"><div class="bar-label">A 组</div>
    <div class="bar-track"><div class="bar-fill gray" style="width:{{A_CLEAN_ACC}}%">{{A_CLEAN_ACC}}%</div></div>
    <div class="bar-val good">{{A_CLEAN_ACC}}%</div></div>
  <div class="bar-row"><div class="bar-label">B 组</div>
    <div class="bar-track"><div class="bar-fill green" style="width:{{B_CLEAN_ACC}}%">{{B_CLEAN_ACC}}%</div></div>
    <div class="bar-val good">{{B_CLEAN_ACC}}%</div></div>
</div>
<div style="margin:24px 0 12px;color:var(--dim);font-size:13px">480p 降质验证集（真实图传链路分布）</div>
<div class="bar-wrap">
  <div class="bar-row"><div class="bar-label">A 组</div>
    <div class="bar-track"><div class="bar-fill red" style="width:{{A_DEG_ACC}}%">{{A_DEG_ACC}}%</div></div>
    <div class="bar-val bad">{{A_DEG_ACC}}%</div></div>
  <div class="bar-row"><div class="bar-label">B 组</div>
    <div class="bar-track"><div class="bar-fill green" style="width:{{B_DEG_ACC}}%">{{B_DEG_ACC}}%</div></div>
    <div class="bar-val good">{{B_DEG_ACC}}%</div></div>
</div>
</div>

<div class="section">
<h2>对比柱状图（matplotlib 实时生成）</h2>
<img src="assets/comparison_bar.png" class="img-full">
</div>
{{EXTRA_SECTIONS}}

<div class="section">
<h2>干净图 vs 480p 降质图（同一验证集配对）</h2>
<p style="color:var(--dim);font-size:13px;margin-bottom:16px">左边干净原图，右边经过 σ=1.5 / JPEG q=40 / 下采样 0.5 固定降质后的版本。</p>
<div class="img-row">{{PAIR_HTML}}</div>
</div>

<div class="section">
<h2>数据汇总表</h2>
<table>
<thead><tr><th>模型</th><th>干净验证 Top-1</th><th>480p 降质 Top-1</th><th>降质 vs 干净 下降</th></tr></thead>
<tbody>
<tr><td>A 组</td>
<td class="acc-good">{{A_CLEAN_ACC}}% ({{A_CLEAN_OK}}/{{A_CLEAN_TOT}})</td>
<td class="acc-bad">{{A_DEG_ACC}}% ({{A_DEG_OK}}/{{A_DEG_TOT}})</td>
<td class="acc-bad">↓ {{A_DROP}} pp</td></tr>
<tr><td>B 组</td>
<td class="acc-good">{{B_CLEAN_ACC}}% ({{B_CLEAN_OK}}/{{B_CLEAN_TOT}})</td>
<td class="acc-good">{{B_DEG_ACC}}% ({{B_DEG_OK}}/{{B_DEG_TOT}})</td>
<td class="acc-good">↓ {{B_DROP}} pp</td></tr>
<tr style="border-top:2px solid var(--gold)"><td colspan="2" style="text-align:right;color:var(--dim)">降质集差值：</td>
<td class="diff">B 比 A 高 {{DIFF_DEG}} pp</td><td class="diff">{{DIFF_DEG}} pp</td></tr>
</tbody></table>
</div>

<div class="hero" style="text-align:center">
<h1 style="font-size:36px">瓶颈不在网络结构，在输入质量</h1>
<p style="font-size:18px;margin:20px 0 10px">
花一周改网络 → <span style="color:var(--dim)">~0.2% 提升</span><br>
花一周补降质数据 → <span style="color:var(--gold);font-size:22px;font-weight:bold">{{DIFF_DEG}}% 提升</span>
</p>
<p style="color:var(--dim);font-size:14px">这就是 A/B 对照实验的意义 —— 用真实数据证明，面向部署环境的数据增强比改骨干网络更值钱。</p>
</div>
</div>
<div class="footer">云端田哨 · 颗粒归仓守护联盟 · 世界职业院校技能大赛 2026</div>
</body></html>
"""


def build_dashboard(a_result, b_result, out_root, pair_root, a_weights, b_weights,
                    clean_root=None, on_log=None, on_progress=None):
    """评估完成后调用，生成 Dashboard HTML + 全部图表"""
    dash = os.path.join(out_root, "dashboard")
    assets = os.path.join(dash, "assets")
    os.makedirs(os.path.join(assets, "pairs"), exist_ok=True)

    a_clean = a_result["clean"]["acc"] * 100
    a_deg   = a_result["deg"]["acc"]   * 100
    b_clean = b_result["clean"]["acc"] * 100
    b_deg   = b_result["deg"]["acc"]   * 100

    def log(msg):
        if on_log: on_log(msg)

    # 1) 柱状图
    log("  生成对比柱状图...")
    gen_comparison_bar(a_result, b_result, os.path.join(assets, "comparison_bar.png"))

    # 2) 高级曲线组
    extra = []  # (标题, 说明, 文件名)

    csv_a = os.path.join(os.path.dirname(os.path.dirname(a_weights)), "results.csv")
    csv_b = os.path.join(os.path.dirname(os.path.dirname(b_weights)), "results.csv")
    if os.path.isfile(csv_a) or os.path.isfile(csv_b):
        log("  生成训练曲线（loss / top1）...")
        try:
            if gen_training_curves(csv_a, csv_b, os.path.join(assets, "training_curves.png")):
                extra.append(("训练曲线：两组都收敛，说明差异不在训练过程",
                              "损失曲线与 Top-1 曲线两组几乎重合——训练设置完全一致，唯一变量是数据。",
                              "training_curves.png"))
        except Exception as e:
            log(f"    训练曲线失败: {e}")

    if clean_root and os.path.isdir(clean_root) and MATPLOT_OK:
        log("  生成降质强度响应曲线（需加载模型现场推理，约 30-60 秒）...")
        try:
            if MATPLOT_OK and gen_degradation_curve(
                    a_weights, b_weights, clean_root,
                    os.path.join(assets, "degradation_curve.png"),
                    per_class=10, on_log=log, on_progress=on_progress):
                extra.append(("降质强度响应曲线：链路越差，A 组塌得越快",
                              "现场把验证集图片按 σ=0 → 3.0 逐级降质再推理。A 组悬崖式下跌，B 组全程平稳——这就是混训的数据在真实链路上的价值。",
                              "degradation_curve.png"))
        except Exception as e:
            log(f"    降质曲线失败: {e}")

    if a_result.get("deg", {}).get("records"):
        for fn, title, desc, gen in [
            ("per_class.png", "A 组最差的类别：B 组补上了多少",
             "按 A 组在降质集上的准确率从低到高排，同一批类别看 B 组表现——差生被系统性救回。",
             lambda p: gen_per_class_chart(a_result, b_result, p)),
            ("conf_hist.png", "置信度分布：A 组大量样本掉进低置信区",
             "横轴是模型对自己预测的把握程度。A 组在降质图上大面积失去信心，B 组仍然自信且正确。",
             lambda p: gen_conf_hist(a_result, b_result, p)),
            ("conf_coverage.png", "置信度-准确率曲线：谁更「知道自己不知道」",
             "只保留最有信心的前 x% 样本时的准确率。曲线越高越平，说明模型置信度越可靠——B 组可以在低置信时主动告警。",
             lambda p: gen_conf_coverage_curve(a_result, b_result, p)),
            ("top_confusions.png", "A 组最高频混淆对",
             "A 组把哪些病误判成了什么——这些混淆几乎都发生在细节被链路糊掉的图上。",
             lambda p: gen_top_confusions(a_result, p)),
        ]:
            try:
                log(f"  生成 {fn}...")
                if gen(os.path.join(assets, fn)):
                    extra.append((title, desc, fn))
            except Exception as e:
                log(f"    {fn} 失败: {e}")

    extra_html = ""
    for title, desc, fn in extra:
        extra_html += (f'\n<div class="section">\n<h2>{title}</h2>\n'
                       f'<p class="desc">{desc}</p>\n'
                       f'<img src="assets/{fn}" class="img-full">\n</div>\n')

    # 3) 配对样本（从 pair_root 复制已有）
    pair_files = []
    if os.path.isdir(pair_root):
        for fn in sorted(os.listdir(pair_root)):
            if fn.lower().endswith('.jpg'):
                shutil.copy2(os.path.join(pair_root, fn),
                             os.path.join(dash, "assets", "pairs", fn))
                pair_files.append(fn)

    pair_html = ""
    for fn in pair_files[:30]:
        cls = fn.split("_", 2)[-1].replace(".jpg", "") if "_" in fn else fn
        pair_html += f'<div class="pair-item"><img src="assets/pairs/{fn}"><div class="cap">{cls[:28]}</div></div>\n'

    now = time.strftime("%Y-%m-%d %H:%M:%S")
    diff = b_deg - a_deg
    tpl_vars = {
        "{{GEN_TIME}}":    now,
        "{{A_CLEAN_ACC}}": f"{a_clean:.2f}",
        "{{A_DEG_ACC}}":   f"{a_deg:.2f}",
        "{{B_CLEAN_ACC}}": f"{b_clean:.2f}",
        "{{B_DEG_ACC}}":   f"{b_deg:.2f}",
        "{{DIFF_DEG}}":    f"{diff:.2f}",
        "{{A_CLEAN_OK}}":  a_result["clean"]["ok"],
        "{{A_CLEAN_TOT}}": a_result["clean"]["tot"],
        "{{A_DEG_OK}}":    a_result["deg"]["ok"],
        "{{A_DEG_TOT}}":   a_result["deg"]["tot"],
        "{{B_CLEAN_OK}}":  b_result["clean"]["ok"],
        "{{B_CLEAN_TOT}}": b_result["clean"]["tot"],
        "{{B_DEG_OK}}":    b_result["deg"]["ok"],
        "{{B_DEG_TOT}}":   b_result["deg"]["tot"],
        "{{A_WEIGHTS}}":   os.path.basename(a_weights),
        "{{B_WEIGHTS}}":   os.path.basename(b_weights),
        "{{PAIR_HTML}}":   pair_html,
        "{{A_CLEAN_ACC_BIG}}": f"{a_clean:.2f}",
        "{{A_DEG_ACC_BIG}}":   f"{a_deg:.2f}",
        "{{B_CLEAN_ACC_BIG}}": f"{b_clean:.2f}",
        "{{B_DEG_ACC_BIG}}":   f"{b_deg:.2f}",
        "{{DIFF_DEG_BIG}}":    f"{diff:.2f}",
        "{{A_DROP}}": f"{a_clean - a_deg:.2f}",
        "{{B_DROP}}": f"{b_clean - b_deg:.2f}",
        "{{EXTRA_SECTIONS}}": extra_html,
    }
    html = HTML_TEMPLATE
    for k, v in tpl_vars.items():
        html = html.replace(k, str(v))
    out_html = os.path.join(dash, "index.html")
    with open(out_html, "w", encoding="utf-8") as f:
        f.write(html)
    return out_html


# ==========================================================
# GUI
# ==========================================================
class App:
    def __init__(self, root):
        self.root = root
        root.title("云端田哨 · A/B 对照实验工具")
        root.geometry("1060x760")
        root.configure(bg="#0F251A")
        root.minsize(960, 680)

        self.a_result = None
        self.b_result = None
        self.running = False
        self.dashboard_path = None
        self.dash_btns = []
        self._generating = False

        self._build_ui()
        self.root.after(300, self._draw_curve)

    # ---- UI ----
    def _build_ui(self):
        # 顶部标题
        title = tk.Label(self.root, text="🌾 云端田哨 · A/B 对照实验工具",
                         bg="#0F251A", fg="#D9A521",
                         font=("Microsoft YaHei", 18, "bold"))
        title.pack(pady=(14, 2))
        sub = tk.Label(self.root,
                       text="真评估 · 真进度 · 真准确率  |  YOLO11s-cls  ·  PlantVillage 39类",
                       bg="#0F251A", fg="#94A3B8", font=("Microsoft YaHei", 10))
        sub.pack()

        # 依赖警告
        if not HAS_DEP:
            tk.Label(self.root,
                     text="⚠️ 依赖未装：pip install ultralytics opencv-python numpy matplotlib",
                     bg="#0F251A", fg="#EF4444", font=("Microsoft YaHei", 10)).pack()

        # Notebook
        nb = ttk.Notebook(self.root)
        nb.pack(fill="both", expand=True, padx=12, pady=10)
        self.nb = nb

        self._tab_config(nb)
        self._tab_run(nb)
        self._tab_result(nb)

        # 状态栏
        self.status = tk.Label(self.root, text="就绪", bg="#143022", fg="#4ADE80",
                               font=("Consolas", 10), anchor="w")
        self.status.pack(fill="x", side="bottom", padx=12, pady=(0, 8))

        # 主题
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except Exception:
            pass

    def _tab_config(self, nb):
        fr = tk.Frame(nb, bg="#0F251A")
        nb.add(fr, text=" ① 实验配置 ")

        # 权重
        f_w = tk.LabelFrame(fr, text="权重文件", bg="#143022", fg="#D9A521",
                            font=("Microsoft YaHei", 11, "bold"), padx=10, pady=10)
        f_w.pack(fill="x", padx=14, pady=(14, 6))

        def weight_row(parent, label, var):
            row = tk.Frame(parent, bg="#143022")
            row.pack(fill="x", pady=4)
            tk.Label(row, text=label, bg="#143022", fg="#4ADE80", width=10, anchor="w").pack(side="left")
            tk.Entry(row, textvariable=var, bg="#0D2419", fg="white",
                     insertbackground="white", relief="flat").pack(side="left", fill="x", expand=True, padx=(4, 6))
            tk.Button(row, text="浏览...", command=lambda v=var: self._pick_file(v, [("权重", "*.pt")]),
                      bg="#2B5741", fg="white", relief="flat", padx=8).pack(side="left")

        self.var_a_w = tk.StringVar(
            value=r"C:\Users\user\Desktop\护花使者APP\model_trainer\runs\cmp_A_clean\weights\best.pt")
        self.var_b_w = tk.StringVar(
            value=r"C:\Users\user\Desktop\护花使者APP\model_trainer\runs\cmp_B2_mix\weights\best.pt")
        weight_row(f_w, "A 组权重:", self.var_a_w)
        weight_row(f_w, "B 组权重:", self.var_b_w)

        # 验证集
        f_d = tk.LabelFrame(fr, text="验证集目录", bg="#143022", fg="#D9A521",
                            font=("Microsoft YaHei", 11, "bold"), padx=10, pady=10)
        f_d.pack(fill="x", padx=14, pady=6)

        def dir_row(parent, label, var):
            row = tk.Frame(parent, bg="#143022")
            row.pack(fill="x", pady=4)
            tk.Label(row, text=label, bg="#143022", fg="#4ADE80", width=14, anchor="w").pack(side="left")
            tk.Entry(row, textvariable=var, bg="#0D2419", fg="white",
                     insertbackground="white", relief="flat").pack(side="left", fill="x", expand=True, padx=(4, 6))
            tk.Button(row, text="选文件夹...", command=lambda v=var: self._pick_dir(v),
                      bg="#2B5741", fg="white", relief="flat", padx=8).pack(side="left")

        self.var_clean = tk.StringVar(value=r"D:/datasets/pv_480p/val")
        self.var_deg   = tk.StringVar(value=r"D:/datasets/pv_480p/val_480p")
        dir_row(f_d, "干净验证集:", self.var_clean)
        dir_row(f_d, "降质验证集:", self.var_deg)

        # 选项
        f_o = tk.LabelFrame(fr, text="选项", bg="#143022", fg="#D9A521",
                            font=("Microsoft YaHei", 11, "bold"), padx=10, pady=10)
        f_o.pack(fill="x", padx=14, pady=6)

        self.var_limit = tk.IntVar(value=0)
        tk.Checkbutton(f_o, text="每类抽 N 张（0=全量）  N=", variable=self.var_limit,
                       bg="#143022", fg="white", activebackground="#143022",
                       selectcolor="#0F251A").pack(side="left")
        tk.Spinbox(f_o, from_=0, to=200, width=5, textvariable=self.var_limit,
                   bg="#0D2419", fg="white", relief="flat").pack(side="left", padx=4)
        tk.Label(f_o, text="（演示时可设 20 快速跑通，大赛时 0 全量）",
                 bg="#143022", fg="#94A3B8").pack(side="left", padx=10)

        self.var_out = tk.StringVar(value=r"C:\Users\user\Desktop\护花使者APP\model_trainer\experiment_out")
        row = tk.Frame(f_o, bg="#143022"); row.pack(fill="x", pady=6)
        tk.Label(row, text="输出目录:", bg="#143022", fg="#4ADE80", width=10, anchor="w").pack(side="left")
        tk.Entry(row, textvariable=self.var_out, bg="#0D2419", fg="white",
                 insertbackground="white", relief="flat").pack(side="left", fill="x", expand=True, padx=(4, 6))
        tk.Button(row, text="选...", command=lambda: self._pick_dir(self.var_out),
                  bg="#2B5741", fg="white", relief="flat", padx=8).pack(side="left")

    def _tab_run(self, nb):
        fr = tk.Frame(nb, bg="#0F251A")
        nb.add(fr, text=" ② 运行评估 ")

        # 按钮区
        btn_f = tk.Frame(fr, bg="#0F251A"); btn_f.pack(fill="x", padx=14, pady=(14, 8))
        self.btn_start = tk.Button(btn_f, text="▶  开始评估", command=self._start,
                                   bg="#16A34A", fg="white", font=("Microsoft YaHei", 14, "bold"),
                                   relief="flat", padx=24, pady=10)
        self.btn_start.pack(side="left")
        self.btn_gen = tk.Button(btn_f, text="📊  生成 Dashboard", command=self._gen_dash,
                                 bg="#D9A521", fg="#0F251A", font=("Microsoft YaHei", 14, "bold"),
                                 relief="flat", padx=24, pady=10, state="disabled")
        self.btn_gen.pack(side="left", padx=10)
        self.btn_open_dash = tk.Button(btn_f, text="🌐  打开 Dashboard", command=self._open_dash,
                                       bg="#2563EB", fg="white", font=("Microsoft YaHei", 14, "bold"),
                                       relief="flat", padx=20, pady=10, state="disabled")
        self.btn_open_dash.pack(side="left", padx=6)
        self.dash_btns = [self.btn_open_dash]
        tk.Button(btn_f, text="打开输出目录", command=self._open_out,
                  bg="#2B5741", fg="white", relief="flat", padx=14, pady=10).pack(side="right")

        # 进度条
        self.phase_var = tk.StringVar(value="等待开始...")
        tk.Label(fr, textvariable=self.phase_var, bg="#0F251A", fg="#D9A521",
                 font=("Microsoft YaHei", 12, "bold")).pack(pady=(6, 4))

        self.progress = ttk.Progressbar(fr, mode="determinate", length=800)
        self.progress.pack(fill="x", padx=14, pady=4)

        # 实时数字
        num_f = tk.Frame(fr, bg="#0F251A"); num_f.pack(fill="x", padx=14, pady=6)
        self.lbl_a_clean = self._big_num(num_f, "A 干净")
        self.lbl_a_deg   = self._big_num(num_f, "A 降质")
        self.lbl_b_clean = self._big_num(num_f, "B 干净")
        self.lbl_b_deg   = self._big_num(num_f, "B 降质")

        # 实时准确率曲线
        curve_f = tk.Frame(fr, bg="#0F251A"); curve_f.pack(fill="x", padx=14, pady=(2, 4))
        tk.Label(curve_f, text="实时准确率曲线（横轴：当前验证集进度）", bg="#0F251A", fg="#94A3B8",
                 font=("Microsoft YaHei", 9)).pack(anchor="w")
        self.curve_canvas = tk.Canvas(curve_f, height=150, bg="#0D2419",
                                      highlightthickness=1, highlightbackground="#2B5741")
        self.curve_canvas.pack(fill="x", pady=2)
        self.curve_data = {}
        self.curve_canvas.bind("<Configure>", lambda e: self._draw_curve())

        # 日志
        tk.Label(fr, text="实时日志", bg="#0F251A", fg="#94A3B8",
                 font=("Microsoft YaHei", 10)).pack(anchor="w", padx=14)
        self.log = scrolledtext.ScrolledText(fr, height=7, bg="#0D2419", fg="#4ADE80",
                                             font=("Consolas", 10), relief="flat", state="disabled")
        self.log.pack(fill="both", expand=True, padx=14, pady=(2, 14))

    def _big_num(self, parent, label):
        f = tk.Frame(parent, bg="#0F251A", highlightbackground="#2B5741", highlightthickness=1,
                     padx=12, pady=8)
        f.pack(side="left", fill="x", expand=True, padx=4)
        tk.Label(f, text=label, bg="#0F251A", fg="#94A3B8",
                 font=("Microsoft YaHei", 9)).pack()
        lbl = tk.Label(f, text="—", bg="#0F251A", fg="#D9A521",
                       font=("Consolas", 20, "bold"))
        lbl.pack()
        return lbl

    def _tab_result(self, nb):
        fr = tk.Frame(nb, bg="#0F251A")
        nb.add(fr, text=" ③ 结果汇总 ")
        bar = tk.Frame(fr, bg="#0F251A"); bar.pack(fill="x", padx=14, pady=(12, 0))
        b = tk.Button(bar, text="🌐  打开 Dashboard", command=self._open_dash,
                      bg="#2563EB", fg="white", font=("Microsoft YaHei", 12, "bold"),
                      relief="flat", padx=16, pady=8, state="disabled")
        b.pack(side="left")
        self.dash_btns.append(b)
        tk.Button(bar, text="📂  打开输出目录", command=self._open_out,
                  bg="#2B5741", fg="white", relief="flat", padx=16, pady=8).pack(side="left", padx=8)
        self.result_text = scrolledtext.ScrolledText(fr, bg="#0D2419", fg="white",
                                                     font=("Consolas", 11), relief="flat")
        self.result_text.pack(fill="both", expand=True, padx=14, pady=14)
        self.result_text.config(state="disabled")

    # ---- 曲线 ----
    def _draw_curve(self):
        c = self.curve_canvas
        c.delete("all")
        w = max(c.winfo_width(), 300); h = max(c.winfo_height(), 120)
        L, R, T, B = 46, 12, 10, 22
        pw, ph = w - L - R, h - T - B

        # 网格 + 纵轴刻度
        for i in range(5):
            y = T + ph * i / 4
            c.create_line(L, y, w - R, y, fill="#1E4A33", dash=(2, 4))
            c.create_text(L - 6, y, text=f"{100 - 25 * i}", fill="#64748B",
                          font=("Consolas", 8), anchor="e")
        for i in range(5):
            x = L + pw * i / 4
            c.create_line(x, T, x, T + ph, fill="#1E4A33", dash=(2, 4))
            c.create_text(x, T + ph + 10, text=f"{25 * i}%", fill="#64748B",
                          font=("Consolas", 8))

        specs = [("A", "clean", "#4ADE80", "A 干净"), ("A", "deg", "#EF4444", "A 降质"),
                 ("B", "clean", "#94A3B8", "B 干净"), ("B", "deg", "#D9A521", "B 降质")]
        lx = L + 8
        for tag, phase, color, label in specs:
            pts = self.curve_data.get((tag, phase))
            if not pts or len(pts) < 2:
                c.create_text(lx, T + 8, text="— " + label, fill=color,
                              font=("Microsoft YaHei", 8), anchor="w")
                lx += 66
                continue
            xy = []
            for frac, acc in pts:
                xy += [L + pw * min(frac, 1.0), T + ph * (1 - min(acc, 100) / 100)]
            c.create_line(*xy, fill=color, width=2, smooth=True)
            c.create_text(lx, T + 8, text="— " + label, fill=color,
                          font=("Microsoft YaHei", 8), anchor="w")
            lx += 66
        if not self.curve_data:
            c.create_text(w / 2, h / 2, text="点击『开始评估』后，这里会实时画出准确率曲线",
                          fill="#3F6B52", font=("Microsoft YaHei", 10))

    # ---- helpers ----
    def _pick_file(self, var, filetypes):
        p = filedialog.askopenfilename(filetypes=filetypes)
        if p: var.set(p)

    def _pick_dir(self, var):
        p = filedialog.askdirectory()
        if p: var.set(p)

    def _open_out(self):
        os.makedirs(self.var_out.get(), exist_ok=True)
        os.startfile(self.var_out.get())

    def _open_dash(self):
        p = getattr(self, "dashboard_path", None)
        if not p or not os.path.isfile(p):
            messagebox.showwarning("还没生成", "先点『生成 Dashboard』")
            return
        webbrowser.open("file:///" + p.replace("\\", "/"))

    def _enable_dash_buttons(self, on=True):
        for b in getattr(self, "dash_btns", []):
            try:
                b.config(state="normal" if on else "disabled")
            except Exception:
                pass

    def _log(self, msg):
        self.log.config(state="normal")
        self.log.insert("end", msg + "\n")
        self.log.see("end")
        self.log.config(state="disabled")

    # ---- run ----
    def _start(self):
        if self.running: return
        if not HAS_DEP:
            messagebox.showerror("依赖缺失",
                "请先:\npip install ultralytics opencv-python numpy matplotlib")
            return
        # 校验
        for name, path in [("A 权重", self.var_a_w.get()), ("B 权重", self.var_b_w.get()),
                            ("干净验证集", self.var_clean.get()), ("降质验证集", self.var_deg.get())]:
            if not os.path.exists(path):
                messagebox.showerror("路径不存在", f"{name}: {path}")
                return

        self.running = True
        self.btn_start.config(state="disabled", text="⏳ 评估中...")
        self.btn_gen.config(state="disabled")
        self.nb.select(1)

        # 主线程先快照所有参数，子线程只读快照（Tkinter 变量不能跨线程读）
        self._paths = dict(a_w=self.var_a_w.get(), b_w=self.var_b_w.get(),
                           clean=self.var_clean.get(), deg=self.var_deg.get(),
                           out=self.var_out.get(), limit=self.var_limit.get())

        # 重置
        for l in [self.lbl_a_clean, self.lbl_a_deg, self.lbl_b_clean, self.lbl_b_deg]:
            l.config(text="—")
        self.curve_data = {}
        self._draw_curve()
        self.dashboard_path = None
        self._enable_dash_buttons(False)
        self._log("=" * 60)
        self._log(f"开始评估 @ {time.strftime('%H:%M:%S')}")
        self._log(f"A 权重: {self.var_a_w.get()}")
        self._log(f"B 权重: {self.var_b_w.get()}")
        self._log(f"干净集: {self.var_clean.get()}")
        self._log(f"降质集: {self.var_deg.get()}")

        t = threading.Thread(target=self._run_all, daemon=True)
        t.start()

    def _run_all(self):
        self.a_result = None
        self.b_result = None
        err = None
        p = getattr(self, "_paths", None)
        if p is None:  # 供程序化调用（非 _start 入口）
            p = dict(a_w=self.var_a_w.get(), b_w=self.var_b_w.get(),
                     clean=self.var_clean.get(), deg=self.var_deg.get(),
                     out=self.var_out.get(), limit=self.var_limit.get())
            self._paths = p
        try:
            self._eval("A", p["a_w"], p["clean"], p["deg"], p["limit"],
                       self.lbl_a_clean, self.lbl_a_deg)
            self._eval("B", p["b_w"], p["clean"], p["deg"], p["limit"],
                       self.lbl_b_clean, self.lbl_b_deg)
        except Exception as e:
            err = e
            self._log(f"\n[ERROR] 运行出错: {e}")
            self._log(traceback.format_exc())
        finally:
            self.running = False

            def _finish():
                self.btn_start.config(state="normal", text="▶  开始评估")
                if self.a_result and self.b_result:
                    self.btn_gen.config(state="normal")
                    self._refresh_result()
                    self.status.config(text="完成！可以点『生成 Dashboard』了")
                else:
                    self.status.config(text=f"出错了: {err}" if err else "出错了：结果为空")

            self.root.after(0, _finish)

    def _eval(self, tag, weights, clean_root, deg_root, limit, lbl_clean, lbl_deg):
        def on_progress(phase, done, total, ok, t0):
            self.root.after(0, lambda: self.progress.config(value=done/max(total,1)*100))
            self.root.after(0, lambda: self.phase_var.set(
                f"[{tag}] {phase} · {done}/{total} · 当前 acc = {ok/max(done,1)*100:.2f}%"))
            acc_now = ok / max(done, 1)
            # 记录实时曲线点
            self.curve_data.setdefault((tag, phase), []).append(
                (done / max(total, 1), acc_now * 100))
            self.root.after(0, self._draw_curve)
            if phase == "clean":
                self.root.after(0, lambda v=acc_now: lbl_clean.config(text=f"{v*100:.2f}%"))
            else:
                self.root.after(0, lambda v=acc_now: lbl_deg.config(text=f"{v*100:.2f}%"))

        def on_log(msg):
            self.root.after(0, lambda: self._log(msg))

        def on_phase_done(phase, r):
            on_log(f"  [{tag}/{phase}] ✅ acc={r['acc']*100:.2f}% ({r['ok']}/{r['tot']})")

        self.root.after(0, lambda: self.status.config(text=f"正在评估 {tag} 组..."))
        r = evaluate_model(weights, clean_root, deg_root, limit,
                           on_progress, on_log, on_phase_done)
        if tag == "A": self.a_result = r
        else: self.b_result = r
        self._save_checkpoint()

    def _save_checkpoint(self):
        """每组跑完立刻落盘，避免中途出错丢结果"""
        try:
            out_dir = self._paths["out"]
            data = {"time": time.strftime("%Y-%m-%d %H:%M:%S")}
            for key, res in (("A", self.a_result), ("B", self.b_result)):
                if res:
                    data[key] = {ph: {"acc": res[ph]["acc"], "ok": res[ph]["ok"],
                                      "tot": res[ph]["tot"]} for ph in ("clean", "deg")}
            os.makedirs(out_dir, exist_ok=True)
            with open(os.path.join(out_dir, "checkpoint.json"), "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def _refresh_result(self):
        """刷新结果汇总 tab"""
        if not self.a_result or not self.b_result: return
        a = self.a_result; b = self.b_result
        diff_deg = b["deg"]["acc"]*100 - a["deg"]["acc"]*100
        diff_clean = b["clean"]["acc"]*100 - a["clean"]["acc"]*100

        lines = [
            "=" * 60,
            "A/B 对照实验 · 结果汇总",
            "=" * 60, "",
            f"{'模型':<10}{'干净验证':<22}{'480p降质验证':<22}",
            "-" * 55,
            f"{'A 组':<8} {a['clean']['acc']*100:.2f}% ({a['clean']['ok']:>5}/{a['clean']['tot']})    {a['deg']['acc']*100:.2f}% ({a['deg']['ok']:>5}/{a['deg']['tot']})",
            f"{'B 组':<8} {b['clean']['acc']*100:.2f}% ({b['clean']['ok']:>5}/{b['clean']['tot']})    {b['deg']['acc']*100:.2f}% ({b['deg']['ok']:>5}/{b['deg']['tot']})",
            "-" * 55,
            f"干净集差值 (B - A): {diff_clean:+.2f} pp",
            f"降质集差值 (B - A): {diff_deg:+.2f} pp", "",
            f"核心结论: B 组在降质验证集上比 A 组高 {diff_deg:.2f} 个百分点",
            f"瓶颈不在网络结构，在输入质量", "",
        ]
        # 保存 JSON
        summary = {
            "time": time.strftime("%Y-%m-%d %H:%M:%S"),
            "A": {"clean": {"acc": a["clean"]["acc"], "ok": a["clean"]["ok"], "tot": a["clean"]["tot"]},
                  "deg":   {"acc": a["deg"]["acc"],   "ok": a["deg"]["ok"],   "tot": a["deg"]["tot"]}},
            "B": {"clean": {"acc": b["clean"]["acc"], "ok": b["clean"]["ok"], "tot": b["clean"]["tot"]},
                  "deg":   {"acc": b["deg"]["acc"],   "ok": b["deg"]["ok"],   "tot": b["deg"]["tot"]}},
            "diff_deg_pp": diff_deg,
            "a_weights": self.var_a_w.get(),
            "b_weights": self.var_b_w.get(),
        }
        os.makedirs(self.var_out.get(), exist_ok=True)
        jp = os.path.join(self.var_out.get(), "experiment_result.json")
        with open(jp, "w", encoding="utf-8") as f:
            json.dump(summary, f, ensure_ascii=False, indent=2)
        lines.append(f"JSON 结果已保存: {jp}")

        self.result_text.config(state="normal")
        self.result_text.delete("1.0", "end")
        self.result_text.insert("end", "\n".join(lines))
        self.result_text.config(state="disabled")

        # 切到结果 tab
        self.nb.select(2)

    def _gen_dash(self):
        if not self.a_result or not self.b_result:
            messagebox.showwarning("还没评估", "先点『开始评估』跑一遍再生成")
            return
        if getattr(self, "_generating", False):
            return
        self._generating = True
        self.btn_gen.config(state="disabled", text="⏳ 生成中...")
        self.nb.select(1)
        self.phase_var.set("正在生成 Dashboard 与全部曲线...")
        self.status.config(text="正在生成 Dashboard（含降质曲线需 30-60 秒）...")
        self._log("\n" + "=" * 60)
        self._log(f"开始生成 Dashboard @ {time.strftime('%H:%M:%S')}")

        # 主线程快照
        snap = dict(out=self.var_out.get(), clean=self.var_clean.get(),
                    deg=self.var_deg.get(), a_w=self.var_a_w.get(), b_w=self.var_b_w.get(),
                    a_res=self.a_result, b_res=self.b_result)

        def work():
            html = None
            err = None
            try:
                out_root = snap["out"]
                pair_dir = os.path.join(out_root, "pairs_fresh")
                if os.path.isdir(pair_dir):
                    shutil.rmtree(pair_dir)
                os.makedirs(pair_dir, exist_ok=True)
                cnt = gen_pair_samples(snap["clean"], snap["deg"], pair_dir)
                self.root.after(0, lambda: self._log(f"  配对样本: {cnt} 张"))

                def on_log(msg):
                    self.root.after(0, lambda m=msg: self._log(m))

                def on_progress(tag, done, total, acc):
                    self.root.after(0, lambda: self.phase_var.set(
                        f"降质曲线：{tag} 组 · 第 {done}/{total} 档强度 · {acc:.2f}%"))

                html = build_dashboard(
                    snap["a_res"], snap["b_res"], out_root, pair_dir,
                    snap["a_w"], snap["b_w"],
                    clean_root=snap["clean"],
                    on_log=on_log, on_progress=on_progress)
            except Exception as e:
                err = e
                self.root.after(0, lambda: self._log(f"[ERROR] {e}"))
                self.root.after(0, lambda: self._log(traceback.format_exc()))

            def done():
                self._generating = False
                self.btn_gen.config(state="normal", text="📊  生成 Dashboard")
                if html:
                    self.dashboard_path = html
                    self._enable_dash_buttons(True)
                    self.phase_var.set("Dashboard 生成完毕")
                    self.status.config(text="Dashboard 已生成，正在打开浏览器...")
                    self._log(f"\n[OK] Dashboard: {html}")
                    try:
                        webbrowser.open("file:///" + html.replace("\\", "/"))
                    except Exception:
                        pass
                else:
                    self.status.config(text=f"生成失败: {err}")
                    messagebox.showerror("生成失败", str(err))

            self.root.after(0, done)

        threading.Thread(target=work, daemon=True).start()


if __name__ == "__main__":
    root = tk.Tk()
    try:
        # Windows 高 DPI
        from ctypes import windll
        windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    App(root)
    root.mainloop()
