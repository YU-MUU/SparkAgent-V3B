"""生成 V3B 演示视频：合成数据，不依赖任何外部视频。

输出：
    demo_v3b.mp4   1080x1080，静音，约 10 秒
    demo_v3b.gif   720x720，供不支持视频的平台

用法：
    python3 demo_video.py --frames 300
"""

from __future__ import annotations

import argparse
import os
import random
import shutil
import subprocess
import tempfile

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import ListedColormap

from Body.v3b import Ard, Judgment

W, H = 16, 12
CELLS = 16


def make_frame(i: int, seed: int = 20261130) -> np.ndarray:
    """缩略图：移动的方块 + 漂移条纹 + 噪声。"""
    rng = random.Random(seed + i // 97)
    phase = (i * 3) % W
    block_y = 3 + (i // 7) % 6
    img = np.zeros((H, W), dtype=float)
    for y in range(H):
        for x in range(W):
            v = 60 + y * 4 + ((x + phase) % 6) * 10
            if block_y <= y < block_y + 3 and phase <= x < phase + 4:
                v = 220
            img[y, x] = max(0, min(255, v + rng.randint(-6, 6)))
    return img


def run(frames: int):
    ard = Ard()
    judge = Judgment(ard)
    states = []          # 每帧：16 个单元的结果（0=缺口 1=匹配）
    counts = []          # (matched, gaps, reward, ard_items, indexes)
    pixels = []
    for i in range(frames):
        img = make_frame(i)
        res = judge.judge_frame("F", i, bytes(img.astype(np.uint8).ravel()), W, H)
        st = [0 if r[0] == "gap" else 1 for r in res]
        states.append(st)
        pixels.append(img)
        reward = sum(1 for r in res if r[0] == "gap") * -1
        counts.append((sum(st), len(st) - sum(st), reward,
                       len(ard.data), len(ard.indexes)))
    return pixels, states, counts


def draw(fig, ax, pax, i, total, img, st, cnt, hist):
    ax.clear(); ax.axis("off")
    ax.set_xlim(0, 1); ax.set_ylim(0, 1)

    ax.text(0.03, 0.955, "V3B", fontsize=34, fontweight="bold", color="#0f172a")
    ax.text(0.03, 0.905, "byte-exact recognition  ·  synthetic data",
            fontsize=12, color="#64748b")

    # 左：帧（保持 4:3）
    ax.imshow(img, cmap="gray", extent=(0.03, 0.40, 0.575, 0.851),
              interpolation="nearest", vmin=0, vmax=255, aspect="auto")
    ax.text(0.215, 0.868, f"frame {i+1}/{total}", ha="center",
            fontsize=10, color="#334155")

    # 中：16 个单元的判定结果
    grid = np.array(st).reshape(4, 4)
    ax.imshow(grid, cmap=ListedColormap(["#ef4444", "#22c55e"]),
              extent=(0.50, 0.71, 0.66, 0.86), interpolation="nearest",
              vmin=0, vmax=1, aspect="auto")
    for k in range(1, 4):
        x = 0.50 + k * 0.0525
        ax.plot([x, x], [0.66, 0.86], color="white", lw=1.3)
        y = 0.66 + k * 0.05
        ax.plot([0.50, 0.71], [y, y], color="white", lw=1.3)
    ax.text(0.605, 0.878, "16 units", ha="center", fontsize=10, color="#334155")

    # 右：计数
    matched, gaps, reward, ard_n, idx_n = cnt
    rows = [("matched", f"{matched}", "#16a34a"),
            ("gaps", f"{gaps}", "#dc2626"),
            ("Ard records", f"{ard_n}", "#0f172a"),
            ("indexes", f"{idx_n}", "#0f172a")]
    for k, (label, val, color) in enumerate(rows):
        y = 0.845 - k * 0.075
        ax.text(0.735, y, label, fontsize=11, color="#64748b")
        ax.text(0.99, y, val, fontsize=17, fontweight="bold",
                color=color, ha="right")

    # 左下：累计曲线
    pax.clear()
    pax.set_facecolor("white")
    for sp in pax.spines.values():
        sp.set_color("#e2e8f0")
    pax.tick_params(colors="#94a3b8", labelsize=7.5)
    pax.plot(hist["rate"], color="#16a34a", lw=1.8)
    pax.plot(hist["ard"], color="#94a3b8", lw=1.2, ls="--")
    pax.set_ylim(0, 1.02)
    pax.set_xlim(0, max(1, total))
    pax.set_title("matched ratio (green)  ·  Ard growth (grey)",
                  fontsize=8.5, color="#64748b", loc="left", pad=4)

    # 说明
    ax.text(0.03, 0.500, "no embeddings · no thresholds · no learned parameters",
            fontsize=11, color="#475569")
    ax.text(0.03, 0.455, "each unit is 12 bytes · a judgment is one byte comparison",
            fontsize=11, color="#475569")
    ax.text(0.03, 0.410, "a failed comparison becomes a record, not an error",
            fontsize=11, color="#475569")

    ax.text(0.03, 0.030, "github.com/YU-MUU/SparkAgent-V3B", fontsize=10,
            color="#94a3b8")
    ax.text(0.99, 0.030, "doi:10.5281/zenodo.24703782", fontsize=10,
            color="#94a3b8", ha="right")


def render(pixels, states, counts, fps, out_mp4, out_gif):
    total = len(pixels)
    dpi = 100
    hist = {"rate": [], "ard": []}
    cum_m = cum_u = 0
    for matched, gaps, reward, ard_n, idx_n in counts:
        cum_m += matched
        cum_u += matched + gaps
        hist["rate"].append(cum_m / max(1, cum_u))
        hist["ard"].append(min(1.0, ard_n / max(1, counts[-1][3])))

    fig = plt.figure(figsize=(10.8, 10.8), dpi=dpi)
    ax = fig.add_axes([0, 0, 1, 1])
    pax = fig.add_axes([0.03, 0.105, 0.55, 0.225])
    tmp = tempfile.mkdtemp(prefix="v3b_demo_")
    for i in range(total):
        h = {"rate": hist["rate"][:i+1], "ard": hist["ard"][:i+1]}
        draw(fig, ax, pax, i, total, pixels[i], states[i], counts[i], h)
        fig.savefig(os.path.join(tmp, f"f{i:04d}.png"), dpi=dpi)
    plt.close(fig)
    print("frames rendered:", total)

    subprocess.run(["ffmpeg", "-y", "-loglevel", "error",
                    "-framerate", str(fps),
                    "-i", os.path.join(tmp, "f%04d.png"),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-crf", "20", "-movflags", "+faststart", out_mp4],
                   check=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error",
                    "-framerate", str(fps),
                    "-i", os.path.join(tmp, "f%04d.png"),
                    "-vf", "scale=720:-1:flags=lanczos,split[a][b];"
                           "[a]palettegen=max_colors=128[p];"
                           "[b][p]paletteuse=dither=bayer",
                    out_gif], check=True)
    shutil.rmtree(tmp)
    print("written:", out_mp4, out_gif)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--frames", type=int, default=300)
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--mp4", default="demo_v3b.mp4")
    ap.add_argument("--gif", default="demo_v3b.gif")
    args = ap.parse_args()

    px, st, cnt = run(args.frames)
    print("judged:", args.frames, "final:", cnt[-1])
    render(px, st, cnt, args.fps, args.mp4, args.gif)


if __name__ == "__main__":
    main()
