"""V3B 语料实验：全部可复现。

用法：
    python3 bench_corpus.py --videos a.mp4 b.mp4 c.mp4 d.mp4 --out results.json

产出：
    results.json   所有测量数字
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import subprocess
import time

from Body.field import encode_frame
from Body.v3b import Ard, Judgment, Record, MethodBook, reward


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _video_meta(path: str) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "stream=codec_name,width,height,r_frame_rate,duration",
         "-of", "json", path],
        capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def _ard_digest(ard: Ard) -> str:
    rows = []
    for rid, raw in ard.data.items():
        rows.append((raw.zone, raw.t, raw.payload, raw.name or ""))
    rows.sort(key=lambda r: (r[0], r[1], r[2], r[3]))
    h = hashlib.sha256()
    for zone, t, payload, name in rows:
        h.update(zone.encode())
        h.update(str(t).encode())
        h.update(payload)
        h.update(name.encode())
    return h.hexdigest()


def run_videos(paths, cells, fps=5.0, w=16, h=12, failure_mode="one"):
    from ingest import decode_frames, decode_audio

    ard = Ard()
    judge = Judgment(ard, failure_mode=failure_mode)
    fsize = w * h
    frames = matched = gaps = 0
    t_decode = t_judge = 0.0
    for path in paths:
        t0 = time.perf_counter()
        raw = decode_frames(path, fps, w, h)
        audio = decode_audio(path, 16000)
        t1 = time.perf_counter()
        t_decode += t1 - t0
        n = len(raw) // fsize
        per = len(audio) // max(n, 1)
        for i in range(n):
            res = judge.judge_frame("F", frames + i,
                                    raw[i * fsize:(i + 1) * fsize],
                                    w, h, cells=cells, bins=4)
            matched += sum(1 for r in res if r[0] == "A")
            gaps += sum(1 for r in res if r[0] == "gap")
            chunk = audio[i * per:(i + 1) * per]
            if chunk:
                ard.add("S", frames + i, chunk, name=f"S_{frames + i}")
            judge.link_cross(frames + i)
        frames += n
        t2 = time.perf_counter()
        t_judge += t2 - t1
    total = t_decode + t_judge
    return {
        "cells": cells,
        "frames": frames,
        "units": matched + gaps,
        "matched": matched,
        "gaps": gaps,
        "match_rate": round(matched / (matched + gaps), 4) if matched + gaps else 0.0,
        "decode_s": round(t_decode, 2),
        "judge_s": round(t_judge, 2),
        "total_s": round(total, 2),
        "fps": round(frames / total, 1) if total else 0.0,
        "ms_per_frame": round(total / frames * 1000, 1) if frames else 0.0,
        "ard_items": len(ard.data),
        "indexes": len(ard.indexes),
        "ard_digest": _ard_digest(ard),
    }


def reward_ablation():
    """把奖励函数置零/取反，看选出来的方法是否改变。"""
    def trial(scale):
        j = Judgment(Ard())
        _, gap = j.judge_part("F", 0, "F_0_cell0", b"zzzz")
        methods = j.propose(gap, ["wait", "look"],
                            lambda a, g: a == "look")
        book = MethodBook(j.record)
        book.adopt(methods)
        if scale == 0:
            scored = [(m.action, 0.0) for m in methods]
        else:
            scored = [(m.action, reward(m.predicted, m.source) * scale)
                      for m in methods]
        ranked = sorted(scored, key=lambda x: -x[1])
        return {"scores": scored, "chosen": ranked[0][0]}

    return {"normal": trial(1), "reversed": trial(-1), "zeroed": trial(0)}


def encoder_crosscheck():
    """同一帧，Python 编码器的 192 字节 FNV。"""
    frame = bytes((x * 13 + y * 29 + 7) & 0xFF for y in range(12) for x in range(16))
    units = encode_frame(frame, 16, 12, cells=16, bins=4)
    blob = b"".join(units)
    h = 2166136261
    for b in blob:
        h ^= b
        h = (h * 16777619) & 0xFFFFFFFF
    return {
        "frame_len": len(frame),
        "unit_bytes": len(blob),
        "fnv1a": h,
        "unit0": list(units[0]),
        "sha256": hashlib.sha256(blob).hexdigest(),
    }


def _video_entries(paths, redact: bool) -> list:
    out = []
    for i, p in enumerate(paths, 1):
        entry = {"name": f"clip-{i}.mp4" if redact else os.path.basename(p),
                 "meta": _video_meta(p)}
        if not redact:
            entry["sha256"] = _sha256(p)
        out.append(entry)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--videos", nargs="+", required=True)
    ap.add_argument("--out", default="results.json")
    ap.add_argument("--fps", type=float, default=5.0)
    ap.add_argument("--redact", action="store_true",
                    help="replace clip names with clip-N and drop hashes")
    args = ap.parse_args()

    results = {
        "env": {
            "python": platform.python_version(),
            "ffmpeg": subprocess.run(["ffmpeg", "-version"], capture_output=True,
                                     text=True).stdout.splitlines()[0],
            "platform": platform.platform(),
        },
        "videos": _video_entries(args.videos, args.redact),
        "runs": {},
        "reward_ablation": reward_ablation(),
        "encoder": encoder_crosscheck(),
    }

    for cells in (4, 16, 64):
        key = f"cells={cells}"
        results["runs"][key] = run_videos(args.videos, cells, fps=args.fps)
        print(key, results["runs"][key])

    a = run_videos(args.videos, 16, fps=args.fps)
    b = run_videos(args.videos, 16, fps=args.fps)
    results["determinism"] = {
        "digest_a": a["ard_digest"],
        "digest_b": b["ard_digest"],
        "identical": a["ard_digest"] == b["ard_digest"],
    }

    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(results, fh, ensure_ascii=False, indent=2)
    print("written", args.out)


if __name__ == "__main__":
    main()
