"""홈 화면 아이콘(「한 걸음」)을 만든다. 표준 라이브러리만 쓴다 (11/8).

노란 바탕에 검은 계단 세 칸. 화면과 같은 노랑(--pick)과 검정(--ink)을 쓴다.
안드로이드가 아이콘을 동그랗게 잘라도 계단이 남도록 가운데 60% 안에만 그린다.

사용법:
    python prototype/make_icons.py      → prototype/icons/ 에 png 3개와 ico 1개
"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

OUT = Path(__file__).resolve().parent / "icons"
YELLOW = (0xFF, 0xD8, 0x4D)
INK = (0x11, 0x11, 0x11)
# 계단: (왼쪽, 오른쪽, 윗면) — 아랫면은 모두 BOTTOM. 0~1 비율
STEPS = ((0.24, 0.42, 0.60), (0.42, 0.60, 0.45), (0.60, 0.78, 0.30))
BOTTOM = 0.74


def draw(size: int) -> bytes:
    rows = []
    for y in range(size):
        v = (y + 0.5) / size
        row = bytearray()
        for x in range(size):
            u = (x + 0.5) / size
            inside = any(l <= u < r and top <= v < BOTTOM for l, r, top in STEPS)
            row += bytes(INK if inside else YELLOW)
        rows.append(b"\x00" + bytes(row))
    return b"".join(rows)


def png(size: int) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)   # 8비트 RGB
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(draw(size), 9)) + chunk(b"IEND", b""))


def ico(png_bytes: bytes) -> bytes:
    """png 한 장을 담은 ico (윈도우 바탕화면 바로가기용, 256px)."""
    header = struct.pack("<HHH", 0, 1, 1)
    entry = struct.pack("<BBBBHHII", 0, 0, 0, 0, 1, 32, len(png_bytes), 6 + 16)
    return header + entry + png_bytes


def main() -> None:
    OUT.mkdir(exist_ok=True)
    for name, size in (("icon-192.png", 192), ("icon-512.png", 512), ("apple-touch-icon.png", 180)):
        (OUT / name).write_bytes(png(size))
    (OUT / "hangeoreum.ico").write_bytes(ico(png(256)))
    print(f"만듦: {', '.join(p.name for p in sorted(OUT.iterdir()))}")


if __name__ == "__main__":
    main()
