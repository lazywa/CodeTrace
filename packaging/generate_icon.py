#!/usr/bin/env python3
"""用标准库生成一个最小的 32x32 ICO 图标（不依赖 Pillow）。

生成的图标是一个蓝色底、白色「C」形的简洁标记，供 PyInstaller 打包使用。
输出：packaging/codetrace.ico
"""

from __future__ import annotations

import struct
from pathlib import Path

SIZE = 32
OUTPUT = Path(__file__).resolve().parent / "codetrace.ico"

BLUE = (0xEB, 0x63, 0x25, 0xFF)  # BGRA: #2563eb
WHITE = (0xFF, 0xFF, 0xFF, 0xFF)  # BGRA


def pixel(x: int, y: int) -> tuple[int, int, int, int]:
    """画一个右侧开口的白色圆环，形似字母 C。"""
    dx, dy = x - SIZE // 2, y - SIZE // 2
    dist2 = dx * dx + dy * dy
    if 7 * 7 <= dist2 <= 11 * 11:
        if dx > 0 and abs(dy) < 5:  # 右侧开口
            return BLUE
        return WHITE
    return BLUE


def build_image() -> bytes:
    # DIB（BMP）像素自下而上存储。
    rows = []
    for y in reversed(range(SIZE)):
        row = bytearray()
        for x in range(SIZE):
            row.extend(pixel(x, y))
        rows.append(bytes(row))
    xor_mask = b"".join(rows)

    # 1-bit AND 掩码，每行按 4 字节对齐；全 0 表示全部不透明。
    and_mask = b"\x00" * ((SIZE + 31) // 32 * 4) * SIZE

    header = struct.pack(
        "<IiiHHIIiiII",
        40,          # biSize
        SIZE,        # biWidth
        SIZE * 2,    # biHeight = XOR + AND
        1,           # biPlanes
        32,          # biBitCount
        0,           # biCompression = BI_RGB
        len(xor_mask) + len(and_mask),
        0, 0,        # 分辨率
        0, 0,        # 调色板颜色数
    )
    return header + xor_mask + and_mask


def main() -> None:
    image = build_image()
    # ICONDIR + ICONDIRENTRY
    directory = struct.pack("<HHH", 0, 1, 1)
    entry = struct.pack(
        "<BBBBHHII",
        SIZE if SIZE < 256 else 0,
        SIZE if SIZE < 256 else 0,
        0,  # 颜色数
        0,  # 保留
        1,  # planes
        32,  # bit count
        len(image),
        6 + 16,  # 图像数据偏移
    )
    OUTPUT.write_bytes(directory + entry + image)
    print(f"已生成 {OUTPUT}（{len(directory + entry + image)} 字节）")


if __name__ == "__main__":
    main()
