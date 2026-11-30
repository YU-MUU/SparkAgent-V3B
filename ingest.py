"""把真实视频喂给 V3B：解码 → 向量场单元 → Ard 内字节比对 → 判定。

单段：
    python3 ingest.py video.mp4 --out ard_out

多段（拼成一条连续时间线）：
    python3 ingest.py a.mp4 b.mp4 c.mp4 --out ard_out

参数：
    --fps     抽帧率（默认 5）
    --size    送入感知层的分辨率（默认 16x12）
    --cells   向量场平分成多少单元，必须是平方数（默认 16）
    --bins    方向量化档数（默认 4）
    --fail    one = 每次失败记一条 N；each = 每次比对都记（会爆炸）
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys

from Body.v3b import Ard, Judgment, Record


def decode_frames(path: str, fps: float, w: int, h: int) -> bytes:
    cmd = ["ffmpeg", "-v", "error", "-i", path,
           "-vf", f"fps={fps},scale={w}:{h}",
           "-f", "rawvideo", "-pix_fmt", "gray", "-"]
    return subprocess.run(cmd, check=True, capture_output=True).stdout


def decode_audio(path: str, rate: int) -> bytes:
    cmd = ["ffmpeg", "-v", "error", "-i", path, "-vn",
           "-ac", "1", "-ar", str(rate), "-f", "s16le", "-"]
    return subprocess.run(cmd, check=True, capture_output=True).stdout


def ingest_many(paths, fps: float = 5.0, w: int = 16, h: int = 12,
                cells: int = 16, bins: int = 4, rate: int = 16000,
                failure_mode: str = "one", out: str | None = None) -> dict:
    fsize = w * h
    record = Record()
    ard = Ard()
    judge = Judgment(ard, record, failure_mode=failure_mode)

    t = 0
    per_video = []
    total_A = total_gap = 0

    for path in paths:
        frames = decode_frames(path, fps, w, h)
        audio = decode_audio(path, rate)
        n = len(frames) // fsize
        per_frame_audio = len(audio) // max(n, 1)
        a0, g0, t0 = total_A, total_gap, t

        for i in range(n):
            frame = frames[i * fsize:(i + 1) * fsize]
            # 先放音频：同一时刻的 S 数据要在画面判定前就位
            chunk = audio[i * per_frame_audio:(i + 1) * per_frame_audio]
            if chunk:
                ard.add("S", t, chunk, owner="A:audio", name=f"S_{t}")
            res = judge.judge_frame("F", t, frame, w, h, cells, bins)
            judge.link_cross(t)
            total_A += sum(1 for r in res if r[0] == "A")
            total_gap += sum(1 for r in res if r[0] == "gap")
            t += 1

        per_video.append({
            "video": os.path.basename(path)[:24],
            "seconds": round(n / fps, 2),
            "frames": n,
            "units": n * cells,
            "matched": total_A - a0,
            "gaps": total_gap - g0,
            "t0": t0, "t1": t - 1,
        })

    result = {
        "videos": len(paths),
        "frames": t,
        "units": t * cells,
        "matched": total_A,
        "gaps": total_gap,
        "open_gaps": len(judge.open_gaps()),
        "ard_items": len(ard.data),
        "ard_bytes": sum(len(r.payload) for r in ard.data.values()),
        "indexes": len(ard.indexes),
        "cross": len(ard.of_kind("X")),
        "per_zone": {z: len(ids) for z, ids in ard.by_zone.items()},
        "record": len(record.events),
        "per_video": per_video,
    }
    if out:
        result["manifest"] = ard.dump(out)
        result["out"] = out
    return result


def ingest(path: str, **kw) -> dict:
    return ingest_many([path], **kw)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("videos", nargs="+")
    ap.add_argument("--fps", type=float, default=5.0)
    ap.add_argument("--size", default="16x12")
    ap.add_argument("--cells", type=int, default=16)
    ap.add_argument("--bins", type=int, default=4)
    ap.add_argument("--rate", type=int, default=16000)
    ap.add_argument("--fail", default="one", choices=("one", "each"))
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    w, h = (int(v) for v in a.size.lower().split("x"))
    r = ingest_many(a.videos, a.fps, w, h, a.cells, a.bins, a.rate,
                    a.fail, a.out)

    for v in r["per_video"]:
        print(f"  {v['video']:26s} {v['seconds']:5.1f}s frames={v['frames']:4d} "
              f"units={v['units']:5d} matched={v['matched']:5d} gaps={v['gaps']:5d}")
    print(f"{'total':28s} {r['frames'] / a.fps:5.1f}s frames={r['frames']:4d} "
          f"units={r['units']:5d} matched={r['matched']:5d} gaps={r['gaps']:5d}")
    rate = r["matched"] / max(r["units"], 1) * 100
    print(f"match     {rate:.1f}%")
    print(f"ard       items={r['ard_items']} indexes={r['indexes']} "
          f"cross={r['cross']} {r['ard_bytes'] / 1024:.0f} KB")
    print("per_zone  " + " ".join(f"{z}={c}" for z, c in r["per_zone"].items()))
    if a.out:
        print("out       " + a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
