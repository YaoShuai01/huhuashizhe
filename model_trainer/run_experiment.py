# -*- coding: utf-8 -*-
"""
A/B 对照实验 · 评估 + 可视化素材生成
产出：acc_data.json + 混淆矩阵 + 对比图 + 错误样本 + 界面数据
"""
import glob, json, os, sys, shutil
from collections import Counter

import cv2
import numpy as np
from ultralytics import YOLO

ROOT = r"c:\Users\user\Desktop\护花使者APP\model_trainer"
OUT  = r"c:\Users\user\Desktop\护花使者APP\model_trainer\experiment_out"
os.makedirs(OUT, exist_ok=True)

# 路径配置
WEIGHTS = {
    "A_clean": r"c:\Users\user\Desktop\护花使者APP\model_trainer\runs\cmp_A_clean\weights\best.pt",
    "B_mix":   r"c:\Users\user\Desktop\护花使者APP\model_trainer\runs\cmp_B2_mix\weights\best.pt",
}

VAL_CLEAN = r"D:/datasets/pv_480p/val"     # 干净验证集
VAL_DEG   = r"D:/datasets/pv_480p/val_480p"  # 固定降质验证集


def list_images(root):
    """返回 [(路径, 类名)]，每个类的所有图"""
    out = []
    if not os.path.isdir(root):
        return out
    for cls in sorted(os.listdir(root)):
        cd = os.path.join(root, cls)
        if not os.path.isdir(cd):
            continue
        for fn in sorted(os.listdir(cd)):
            if fn.lower().endswith(('.jpg', '.jpeg', '.png', '.bmp')):
                out.append((os.path.join(cd, fn), cls))
    return out


def evaluate(weights_path, clean_root, deg_root, limit_per_class=0):
    """
    逐张推理，返回：
    {
      'clean': {'ok': N, 'tot': N, 'acc': float, 'errors': [(pred, cls, path), ...]},
      'deg':   {...同上...},
      'confusion': {cls: {pred: count, ...}, ...},  # 39x39
      'samples': [{
          'path_clean': str, 'path_deg': str,
          'cls': str, 'pred_A_clean': str, 'pred_A_deg': str,
          'pred_B_clean': str, 'pred_B_deg': str,
      }, ...]
    }
    """
    print(f"\n{'='*60}")
    print(f"加载模型: {weights_path}")
    m = YOLO(weights_path)
    names = m.names
    print(f"类别数: {len(names)}")
    print(f"{'='*60}")

    def eval_split(root, tag, per_class_limit=0):
        items = list_images(root)
        if per_class_limit > 0:
            seen = {}
            items2 = []
            for p, c in items:
                if seen.get(c, 0) < per_class_limit:
                    items2.append((p, c))
                    seen[c] = seen.get(c, 0) + 1
            items = items2

        print(f"\n评估 [{tag}]: {len(items)} 张")
        ok = 0; tot = 0
        errors = []
        # 混淆矩阵：cls -> pred -> count
        confusion = {}
        for p, c in items:
            confusion.setdefault(c, {})
            r = m.predict(p, imgsz=320, verbose=False, device=0)[0]
            pred_idx = int(r.probs.top1)
            pred = names[pred_idx]
            top1 = float(r.probs.top1conf)
            tot += 1
            if pred == c:
                ok += 1
            else:
                errors.append({"path": p, "cls": c, "pred": pred, "conf": top1})
            confusion[c][pred] = confusion[c].get(pred, 0) + 1
            if tot % 200 == 0:
                print(f"  进度 {tot}: acc={ok/tot*100:.2f}%")
        print(f"  => {ok}/{tot} = {ok/tot*100:.2f}%")
        return {"ok": ok, "tot": tot, "acc": ok/tot, "errors": errors, "confusion": confusion}

    clean_r = eval_split(clean_root, "CLEAN", limit_per_class)
    deg_r   = eval_split(deg_root,   "DEG",   limit_per_class)
    return {"clean": clean_r, "deg": deg_r}


def gen_bar_chart(data_a, data_b, out_path):
    """生成对比柱状图（matplotlib）"""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams['font.sans-serif'] = ['Microsoft YaHei', 'SimHei', 'DejaVu Sans']
    plt.rcParams['axes.unicode_minus'] = False

    fig, axes = plt.subplots(1, 2, figsize=(14, 6))
    fig.patch.set_facecolor('#143022')

    # 左：分组柱状图
    ax = axes[0]
    ax.set_facecolor('#143022')
    splits = ['干净验证集', '480p降质验证集']
    vals_a = [data_a['clean']['acc']*100, data_a['deg']['acc']*100]
    vals_b = [data_b['clean']['acc']*100, data_b['deg']['acc']*100]
    x = np.arange(len(splits))
    w = 0.35
    bars_a = ax.bar(x - w/2, vals_a, w, label='A组：仅清晰训练', color='#94A3B8', edgecolor='#2B5741')
    bars_b = ax.bar(x + w/2, vals_b, w, label='B组：清晰+降质训练', color='#4ADE80', edgecolor='#D9A521')
    ax.set_xticks(x); ax.set_xticklabels(splits, color='white', fontsize=13)
    ax.set_ylabel('Top-1 准确率 (%)', color='white', fontsize=12)
    ax.set_title('同一模型，不同训练数据的准确率对比', color='#D9A521', fontsize=14, fontweight='bold')
    ax.legend(loc='upper right', facecolor='#143022', labelcolor='white', edgecolor='#2B5741')
    ax.tick_params(colors='white')
    ax.spines['bottom'].set_color('#2B5741')
    ax.spines['top'].set_visible(False)
    ax.spines['left'].set_color('#2B5741')
    ax.spines['right'].set_visible(False)
    ax.set_ylim(0, 105)
    for bar in bars_a:
        h = bar.get_height()
        ax.text(bar.get_x()+bar.get_width()/2, h+1, f'{h:.2f}%', ha='center', color='white', fontsize=11, fontweight='bold')
    for bar in bars_b:
        h = bar.get_height()
        color = '#D9A521' if h < 75 else '#4ADE80'
        ax.text(bar.get_x()+bar.get_width()/2, h+1, f'{h:.2f}%', ha='center', color=color, fontsize=11, fontweight='bold')

    # 右：降质集上的差值强调
    ax2 = axes[1]
    ax2.set_facecolor('#143022')
    diff = vals_b[1] - vals_a[1]
    ax2.bar(['A组\n(仅清晰)'], [vals_a[1]], color='#94A3B8', edgecolor='#EF4444', linewidth=2)
    ax2.bar(['B组\n(混训)'], [vals_b[1]], color='#4ADE80', edgecolor='#D9A521', linewidth=2)
    ax2.set_title(f'480p 降质验证集：B组比A组高 {diff:.2f} 个百分点', color='#D9A521', fontsize=13, fontweight='bold')
    ax2.set_ylabel('准确率 (%)', color='white', fontsize=12)
    ax2.tick_params(colors='white')
    for spine in ['top','right']:
        ax2.spines[spine].set_visible(False)
    for spine in ['bottom','left']:
        ax2.spines[spine].set_color('#2B5741')
    ax2.set_ylim(0, 110)
    for i, (v, c) in enumerate([(vals_a[1], '#EF4444'), (vals_b[1], '#4ADE80')]):
        ax2.text(i, v+2, f'{v:.2f}%', ha='center', color=c, fontsize=14, fontweight='bold')

    plt.tight_layout()
    plt.savefig(out_path, dpi=150, facecolor='#143022', edgecolor='none')
    plt.close()
    print(f"  柱状图 -> {out_path}")


def gen_confusion_matrix(conf_dict, class_names, out_path, title="混淆矩阵 (归一化)"):
    """生成混淆矩阵热力图"""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams['font.sans-serif'] = ['Microsoft YaHei', 'SimHei', 'DejaVu Sans']
    plt.rcParams['axes.unicode_minus'] = False

    # 构建矩阵
    n = len(class_names)
    cm = np.zeros((n, n))
    name_to_idx = {n: i for i, n in enumerate(class_names)}
    for cls, row in conf_dict.items():
        ci = name_to_idx.get(cls)
        if ci is None: continue
        for pred, cnt in row.items():
            pi = name_to_idx.get(pred)
            if pi is None: continue
            cm[ci][pi] = cnt

    # 归一化（每行 = 该类被分出去的分布）
    row_sums = cm.sum(axis=1, keepdims=True)
    cm_norm = np.where(row_sums > 0, cm / np.maximum(row_sums, 1), 0)

    fig_w = max(10, n * 0.45)
    fig, ax = plt.subplots(figsize=(fig_w, fig_w*0.85))
    fig.patch.set_facecolor('#143022')
    ax.set_facecolor('#143022')

    # 只显示 top 对角线上的格子 + 最大 off-diagonal
    im = ax.imshow(cm_norm, cmap='RdYlGn', aspect='auto', vmin=0, vmax=1)

    # 只标 top 类名（太长就隔几个显示）
    step = max(1, n // 20)
    tick_pos = list(range(0, n, step))
    ax.set_xticks(tick_pos); ax.set_yticks(tick_pos)
    ax.set_xticklabels([class_names[i].split('___')[-1] if '___' in class_names[i] else class_names[i] for i in tick_pos], 
                       color='white', fontsize=7, rotation=45, ha='right')
    ax.set_yticklabels([class_names[i].split('___')[-1] if '___' in class_names[i] else class_names[i] for i in tick_pos], 
                       color='white', fontsize=7)
    
    ax.set_title(title, color='#D9A521', fontsize=14, fontweight='bold')
    ax.set_xlabel('预测类别', color='white')
    ax.set_ylabel('真实类别', color='white')
    
    cbar = plt.colorbar(im, ax=ax, shrink=0.8)
    cbar.ax.yaxis.set_tick_params(color='white')
    plt.setp(cbar.ax.get_yticklabels(), color='white')
    cbar.set_label('归一化比例', color='white')

    plt.tight_layout()
    plt.savefig(out_path, dpi=150, facecolor='#143022', edgecolor='none')
    plt.close()
    print(f"  混淆矩阵 -> {out_path}")


def save_sample_pairs(clean_root, deg_root, out_dir, per_class=3):
    """保存 clean vs deg 的配对图片（同一张原图的干净版 vs 降质版）"""
    pair_dir = os.path.join(out_dir, "sample_pairs")
    os.makedirs(pair_dir, exist_ok=True)
    
    sample_idx = 0
    for cls in sorted(os.listdir(clean_root)):
        cd = os.path.join(clean_root, cls)
        dd = os.path.join(deg_root, cls)
        if not os.path.isdir(cd) or not os.path.isdir(dd): continue
        
        files = sorted(os.listdir(cd))[:per_class]
        for fn in files:
            cf = os.path.join(cd, fn)
            df = os.path.join(dd, fn)
            if not os.path.isfile(df): continue
            # 拼图：左 clean | 右 deg
            img_c = cv2.imread(cf)
            img_d = cv2.imread(df)
            if img_c is None or img_d is None: continue
            h = max(img_c.shape[0], img_d.shape[0])
            w = 400
            img_c = cv2.resize(img_c, (w, int(img_c.shape[0]*w/img_c.shape[1])))
            img_d = cv2.resize(img_d, (w, int(img_d.shape[0]*w/img_d.shape[1])))
            hh = max(img_c.shape[0], img_d.shape[0])
            canvas = np.full((hh+30, w*2+10, 3), 20, dtype=np.uint8)
            canvas[:img_c.shape[0], :img_c.shape[1]] = img_c
            canvas[:img_d.shape[0], img_c.shape[1]+10:] = img_d
            # 标签
            cv2.putText(canvas, "CLEAN", (10, hh+22), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (74,222,128), 1)
            cv2.putText(canvas, "480p DEG", (w+20, hh+22), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (239,68,68), 1)
            cv2.putText(canvas, cls.split('___')[-1][:15], (10, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (217,165,33), 2)
            out_name = f"{sample_idx:03d}_{cls[:20]}.jpg"
            cv2.imwrite(os.path.join(pair_dir, out_name), canvas, [cv2.IMWRITE_JPEG_QUALITY, 85])
            sample_idx += 1
            if sample_idx >= 30: break
        if sample_idx >= 30: break
    
    print(f"  配对样本 -> {pair_dir} ({sample_idx} 张)")


def main():
    class_names = sorted([d for d in os.listdir(VAL_CLEAN) 
                          if os.path.isdir(os.path.join(VAL_CLEAN, d))])
    print(f"数据集: {len(class_names)} 类")
    
    # 1) 评估两个模型
    results = {}
    for tag, wp in WEIGHTS.items():
        if not os.path.isfile(wp):
            print(f"[SKIP] {tag}: {wp} 不存在")
            continue
        results[tag] = evaluate(wp, VAL_CLEAN, VAL_DEG, limit_per_class=0)
    
    # 2) 输出 JSON 汇总
    summary = {"models": {}}
    for tag, r in results.items():
        summary["models"][tag] = {
            "clean_acc": round(r["clean"]["acc"]*100, 2),
            "clean_ok": r["clean"]["ok"],
            "clean_tot": r["clean"]["tot"],
            "deg_acc":   round(r["deg"]["acc"]*100, 2),
            "deg_ok":   r["deg"]["ok"],
            "deg_tot":   r["deg"]["tot"],
            "clean_errors": r["clean"]["errors"][:50],  # 存路径
            "deg_errors":   r["deg"]["errors"][:50],
        }
    
    with open(os.path.join(OUT, "acc_data.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2, default=str)
    print(f"\n汇总 JSON -> {os.path.join(OUT, 'acc_data.json')}")
    
    # 3) 生成柱状图
    bar_path = os.path.join(OUT, "comparison_bar.png")
    if "A_clean" in results and "B_mix" in results:
        gen_bar_chart(results["A_clean"], results["B_mix"], bar_path)
    
    # 4) 混淆矩阵（B 模型在降质集上）
    for tag in ["A_clean", "B_mix"]:
        if tag not in results: continue
        for split, label in [("clean", "干净验证"), ("deg", "480p降质验证")]:
            conf = results[tag][split]["confusion"]
            cm_path = os.path.join(OUT, f"cm_{tag}_{split}.png")
            gen_confusion_matrix(conf, class_names, cm_path, title=f"{tag} · {label} 混淆矩阵")
    
    # 5) 样本配对
    save_sample_pairs(VAL_CLEAN, VAL_DEG, OUT)
    
    # 6) 控制台汇总
    print(f"\n{'='*60}")
    print("实验结果汇总")
    print(f"{'='*60}")
    for tag, m in summary["models"].items():
        print(f"\n  {tag}:")
        print(f"    干净验证: {m['clean_acc']}% ({m['clean_ok']}/{m['clean_tot']})")
        print(f"    降质验证: {m['deg_acc']}% ({m['deg_ok']}/{m['deg_tot']})")
    if "A_clean" in summary["models"] and "B_mix" in summary["models"]:
        a = summary["models"]["A_clean"]
        b = summary["models"]["B_mix"]
        print(f"\n  差值（降质集）: {b['deg_acc']}% - {a['deg_acc']}% = {b['deg_acc']-a['deg_acc']:.2f}pp")
    print(f"\n全部输出 -> {OUT}")


if __name__ == "__main__":
    main()
