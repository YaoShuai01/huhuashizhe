# -*- coding: utf-8 -*-
"""生成「频域分析」报告图（16:9 · 200 DPI）—— 实测版

不再用 σ=1.5 的高斯模型推算，全部来自真实图片的二维频谱：
  同一片苹果黑腐病叶子（image (124).jpg）：清晰原图 vs 480p 图传图
  左：两张频谱图（对数幅度，同一色标）——高频区一亮一暗
  中：实测的径向频谱保留比例（0.30 处只剩 28%）
  下：同一模型在这两种输入上的准确率（99.15% → 70.43%）

用法：python make_freq_figure.py
"""

from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.image as mpimg
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, FancyArrowPatch, FancyBboxPatch, Rectangle

BASE = Path(__file__).resolve().parent
OUT = BASE / "runs" / "convert_exp"

CLEAR = Path(r"D:/datasets/plantvillage_224/val/Apple___Black_rot/image (124).jpg")
DEG = Path(r"D:/datasets/pv_480p/val_480p/Apple___Black_rot/image (124).jpg")

BG = "#FFFFFF"
INK = "#1F2A24"
SUB = "#5D6B62"
GREEN = "#2E9E5B"
GREEN_L = "#EAF6EF"
GREEN_D = "#1F7A45"
RED = "#D64545"
BLUE = "#3D7BD6"
GOLD = "#B8860B"
EDGE = "#DCE6DF"

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "SimSun"]
plt.rcParams["axes.unicode_minus"] = False

ACC_CLEAR = 99.15
ACC_DEG = 70.43
F_CUT = 0.15
F_SPOT = 0.30


def card(fig, x, y, w, h, edge=EDGE, face=BG, r=0.014, lw=1.2, z=1):
    fig.patches.append(FancyBboxPatch(
        (x, y), w, h, boxstyle=f"round,pad=0,rounding_size={r}",
        linewidth=lw, edgecolor=edge, facecolor=face,
        transform=fig.transFigure, zorder=z))


def gray(path):
    im = mpimg.imread(str(path))
    if im.ndim == 3:
        im = im[..., :3].mean(axis=2)
    im = np.asarray(im, dtype=np.float64)
    return im - im.mean()


def spectrum(path):
    f = np.abs(np.fft.fftshift(np.fft.fft2(gray(path))))
    return np.log1p(f)


def radial(path):
    im = gray(path)
    f = np.abs(np.fft.fftshift(np.fft.fft2(im)))
    h, w = f.shape
    y, x = np.indices(f.shape)
    r = np.hypot(y - h // 2, x - w // 2).astype(int)
    tot = np.bincount(r.ravel(), f.ravel())
    cnt = np.bincount(r.ravel())
    return (tot / np.maximum(cnt, 1))[: min(h, w) // 2]


def main():
    sc, sd = spectrum(CLEAR), spectrum(DEG)
    rc, rd = radial(CLEAR), radial(DEG)
    n = min(len(rc), len(rd))
    rc, rd = rc[:n], rd[:n]
    freqs = np.arange(n) / n

    def ratio_at(f):
        i = min(n - 1, int(round(f * n)))
        return rd[i] / rc[i]

    r15, r20, r30 = ratio_at(F_CUT), ratio_at(0.20), ratio_at(F_SPOT)

    fig = plt.figure(figsize=(12.8, 7.2), dpi=200, facecolor=BG)

    # ---------------- 页眉 ----------------
    fig.patches.append(Rectangle((0, 0.890), 1, 0.110, transform=fig.transFigure,
                                 facecolor=GREEN, edgecolor="none", zorder=2))
    fig.text(0.030, 0.958, "图传之后，细纹只剩三成", color="white",
             fontsize=26, fontweight="bold", va="center")
    fig.text(0.970, 0.950, "同一张黑腐病叶片的实测频谱", color="#DFF3E6",
             fontsize=12, ha="right", va="center")

    # ---------------- 两张频谱 ----------------
    vmax = np.percentile(sc, 99.0)
    for i, (spec, title, tint, note) in enumerate((
            (sc, "清晰原图", GREEN_D, "四周亮 = 细节都在"),
            (sd, "480p 图传画面", RED, "四周变暗 = 细节被削"))):
        cx = 0.032 + i * 0.262
        card(fig, cx, 0.400, 0.250, 0.460, edge=EDGE)
        fig.text(cx + 0.125, 0.828, title, color=tint, fontsize=13.5,
                 fontweight="bold", ha="center", va="center")
        ax = fig.add_axes([cx + 0.020, 0.448, 0.210, 0.373])
        ax.set_zorder(5)
        ax.imshow(spec, cmap="magma", vmin=0, vmax=vmax)
        ax.set_xticks([])
        ax.set_yticks([])
        for s in ax.spines.values():
            s.set_color(EDGE)
        h, w = spec.shape
        ax.add_patch(Circle((w / 2, h / 2), F_SPOT * w / 2, fill=False,
                            edgecolor="white", lw=1.6, ls="--", alpha=0.95))
        ax.add_patch(Circle((w / 2, h / 2), F_CUT * w / 2, fill=False,
                            edgecolor="#7FE0A5", lw=1.3, ls=":", alpha=0.95))
        fig.text(cx + 0.125, 0.420, note, color=tint, fontsize=11,
                 ha="center", va="center")

    # ---------------- 实测保留比例 ----------------
    card(fig, 0.556, 0.415, 0.412, 0.445)
    fig.text(0.578, 0.828, "实测：图传后还剩多少高频", color=INK, fontsize=13.5,
             fontweight="bold", va="center")

    ax2 = fig.add_axes([0.604, 0.470, 0.336, 0.310])
    ax2.set_zorder(5)
    ax2.patch.set_facecolor(BG)
    ratio = rd / np.maximum(rc, 1e-9)
    ax2.plot(freqs, ratio, color=BLUE, linewidth=3.0, zorder=4)
    ax2.axvline(F_CUT, color=GREEN, ls=":", lw=1.6, zorder=2)
    ax2.axvline(F_SPOT, color=RED, ls="--", lw=1.6, zorder=2)
    for f, v, col in ((F_CUT, r15, GREEN), (0.20, r20, BLUE), (F_SPOT, r30, RED)):
        ax2.plot([f], [v], "o", markersize=7, color=col, zorder=6)
    ax2.set_xlim(0, 0.55)
    ax2.set_ylim(0, 1.05)
    ax2.set_xticks([0, 0.15, 0.30, 0.45])
    ax2.set_yticks([0, 0.5, 1.0])
    ax2.set_yticklabels(["0", "50%", "100%"])
    ax2.tick_params(labelsize=10.5, colors=SUB)
    ax2.grid(axis="y", color="#EEF2EF", lw=1.0)
    for s in ("top", "right"):
        ax2.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax2.spines[s].set_color(EDGE)
    ax2.set_xlabel("归一化频率", fontsize=10.5, color=SUB)
    ax2.annotate(f"0.15 截止\n剩 {r15 * 100:.0f}%", xy=(F_CUT, r15),
                 xytext=(0.185, 0.80), color=GREEN, fontsize=11.5,
                 fontweight="bold",
                 arrowprops=dict(arrowstyle="-", color=GREEN, lw=1.1))
    ax2.annotate(f"病斑 0.30\n剩 {r30 * 100:.0f}%", xy=(F_SPOT, r30),
                 xytext=(0.315, 0.36), color=RED, fontsize=11.5, fontweight="bold",
                 arrowprops=dict(arrowstyle="-", color=RED, lw=1.1))

    # ---------------- 后果 ----------------
    card(fig, 0.032, 0.200, 0.936, 0.195)
    fig.text(0.056, 0.345, "同一个模型，只换输入", color=INK, fontsize=13.5,
             fontweight="bold", va="center")
    fig.text(0.056, 0.268, f"{ACC_CLEAR:.2f}%", color=GREEN, fontsize=30,
             fontweight="bold", va="center")
    fig.text(0.056, 0.222, "清晰验证集", color=SUB, fontsize=11.5, va="center")
    fig.patches.append(FancyArrowPatch(
        (0.208, 0.288), (0.286, 0.288), arrowstyle="-|>", mutation_scale=20,
        linewidth=2.2, color=RED, transform=fig.transFigure, zorder=5))
    fig.text(0.247, 0.318, f"−{ACC_CLEAR - ACC_DEG:.1f}", color=RED, fontsize=13,
             fontweight="bold", ha="center", va="center")
    fig.text(0.300, 0.268, f"{ACC_DEG:.2f}%", color=RED, fontsize=30,
             fontweight="bold", va="center")
    fig.text(0.300, 0.222, "480p 图传验证集", color=SUB, fontsize=11.5, va="center")

    fig.text(0.560, 0.268, f"病斑频率处只剩 {r30 * 100:.0f}% 的细节",
             color=INK, fontsize=15, fontweight="bold", va="center")
    fig.text(0.560, 0.226, "模型再大，也看不到已经被抹掉的东西", color=SUB,
             fontsize=12, va="center")

    # ---------------- 底部结论 ----------------
    fig.patches.append(FancyBboxPatch(
        (0.032, 0.048), 0.936, 0.122,
        boxstyle="round,pad=0,rounding_size=0.012",
        linewidth=0, facecolor=GREEN_D,
        transform=fig.transFigure, zorder=2))
    fig.text(0.058, 0.109, "瓶颈不是模型容量，是输入里能用来识别的高频没了", color="white",
             fontsize=19, fontweight="bold", va="center", zorder=4)

    out = OUT / "频域分析报告图.png"
    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=200, facecolor=BG)
    print(f"已生成: {out}")
    print(f"  实测保留比例：0.15→{r15:.3f}  0.20→{r20:.3f}  0.30→{r30:.3f}")
    print(f"  图像 {CLEAR.name} / {DEG.name}")


if __name__ == "__main__":
    main()
