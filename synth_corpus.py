"""确定性的合成语料：不依赖任何外部视频，任何人可复现。

生成 383 帧 16x12 灰度图（移动的条纹与方块）与对应的 16kHz 单声道音频块，
走同一条判定管线，输出 results_synthetic.json。

用法：
    python3 synth_corpus.py --out results_synthetic.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import time

from Body.v3b import Ard, Judgment


def make_frame(i: int, w: int = 16, h: int = 12, seed: int = 20261130) -> bytes:
    """第 i 帧：一个向右移动的方块 + 缓慢漂移的条纹背景。"""
    rng = random.Random(seed + i // 97)          # 每 97 帧变一次纹理
    phase = (i * 3) % w
    block_y = 3 + (i // 7) % 6
    px = bytearray(w * h)
    for y in range(h):
        base = 60 + (y * 4)
        for x in range(w):
            v = base + ((x + phase) % 6) * 10
            if block_y <= y < block_y + 3 and phase <= x < phase + 4:
                v = 220
            px[y * w + x] = max(0, min(255, v + rng.randint(-6, 6)))
    return bytes(px)


def make_audio(i: int, n: int = 3200, seed: int = 20261130) -> bytes:
    """第 i 段音频：低频正弦 + 与帧同步的脉冲。"""
    rng = random.Random(seed * 7 + i)
    out = bytearray()
    burst = i % 8 == 0
    for k in range(n):
        v = ((k // 8) % 40 - 20) * 30
        if burst:
            v += 800 if (k % 160) < 20 else 0
        v += rng.randint(-20, 20)
        v = max(-32768, min(32767, v))
        out += int(v).to_bytes(2, "little", signed=True)
    return bytes(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="results_synthetic.json")
    ap.add_argument("--frames", type=int, default=383)
    ap.add_argument("--cells", type=int, default=16)
    args = ap.parse_args()

    ard = Ard()
    judge = Judgment(ard)
    matched = gaps = 0
    t0 = time.perf_counter()
    for i in range(args.frames):
        res = judge.judge_frame("F", i, make_frame(i), 16, 12,
                                cells=args.cells, bins=4)
        matched += sum(1 for r in res if r[0] == "A")
        gaps += sum(1 for r in res if r[0] == "gap")
        ard.add("S", i, make_audio(i), name=f"S_{i}")
        judge.link_cross(i)
    total = time.perf_counter() - t0

    rows = sorted(((r.zone, r.t, r.payload, r.name or "")
                   for r in ard.data.values()),
                  key=lambda x: (x[0], x[1], x[2], x[3]))
    h = hashlib.sha256()
    for zone, t, payload, name in rows:
        h.update(zone.encode()); h.update(str(t).encode())
        h.update(payload); h.update(name.encode())

    out = {
        "corpus": "synthetic, deterministic (synth_corpus.py)",
        "seed": 20261130,
        "frames": args.frames,
        "cells": args.cells,
        "units": matched + gaps,
        "matched": matched,
        "gaps": gaps,
        "match_rate": round(matched / (matched + gaps), 4),
        "seconds": round(total, 2),
        "ard_items": len(ard.data),
        "indexes": len(ard.indexes),
        "ard_digest": h.hexdigest(),
    }
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=2)
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
