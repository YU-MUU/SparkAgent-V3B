"""感知层：把一帧像素变成向量场单元。

    一帧 → 逐像素梯度（向量场）→ 平分成 N 个单元 → 每单元重采样成定长编码

平分的意义：
    单元位置 = i / N，相对位置与输入分辨率无关
    单元编码 = 4×3 个小格，每格 1 字节方向码 → 12 字节
    所以 160×120 和 1280×720 的同一个单元，字节长度一样，才可比

方向码：0 = 无梯度，1..bins = 方向档
"""

from __future__ import annotations

import math

SUB_W, SUB_H = 4, 3          # 每个单元重采样成 4×3 个小格
UNIT_BYTES = SUB_W * SUB_H   # 12 字节


def _gradients(pixels: bytes, w: int, h: int, stride: int = 1):
    """返回采样点的 (x, y, gx, gy)，用中心差分。"""
    out = []
    for y in range(1, h - 1, stride):
        row = y * w
        for x in range(1, w - 1, stride):
            i = row + x
            gx = pixels[i + 1] - pixels[i - 1]
            gy = pixels[i + w] - pixels[i - w]
            out.append((x, y, gx, gy))
    return out


def _code(gx: int, gy: int, bins: int = 4) -> int:
    """方向码：0=无梯度，1..4=方向档。

    用"主轴 + 符号"判方向，不用 atan2——汇编侧用同一套，两边结果必须一致。
        1  x 负    2  y 正    3  x 正    4  y 负
    """
    if abs(gx) + abs(gy) <= 4:              # 平坦处：无梯度
        return 0
    if abs(gy) > abs(gx):
        return 2 if gy > 0 else 4
    return 3 if gx > 0 else 1


def encode_frame(pixels: bytes, w: int, h: int, cells: int = 16,
                 bins: int = 4) -> list[bytes]:
    """把一帧编码成 cells 个定长单元。单元数必须是平方数。"""
    side = int(round(math.sqrt(cells)))
    if side * side != cells:
        raise ValueError("cells 必须是平方数")
    stride = max(1, min(w, h) // 48)        # 控制计算量，不改变输出长度
    pts = [(x, y, _code(gx, gy, bins))
           for x, y, gx, gy in _gradients(pixels, w, h, stride)]

    units = []
    for cy in range(side):
        for cx in range(side):
            x0, x1 = cx * w // side, (cx + 1) * w // side
            y0, y1 = cy * h // side, (cy + 1) * h // side
            sub = [[[] for _ in range(SUB_W)] for _ in range(SUB_H)]
            for x, y, c in pts:
                if x0 <= x < x1 and y0 <= y < y1:
                    sx = min(SUB_W - 1, (x - x0) * SUB_W // max(x1 - x0, 1))
                    sy = min(SUB_H - 1, (y - y0) * SUB_H // max(y1 - y0, 1))
                    sub[sy][sx].append(c)
            code = bytearray(UNIT_BYTES)
            for sy in range(SUB_H):
                for sx in range(SUB_W):
                    vals = sub[sy][sx]
                    if vals:
                        # 众数：该小格里最主要的方向
                        code[sy * SUB_W + sx] = max(set(vals), key=vals.count)
            units.append(bytes(code))
    return units


def cell_name(zone: str, t: int, k: int) -> str:
    return f"{zone}_{t}_cell{k}"


def pixel_name(zone: str, t: int) -> str:
    return f"{zone}_{t}_px"


def whole_name(zone: str, t: int) -> str:
    return f"{zone}_{t}"
