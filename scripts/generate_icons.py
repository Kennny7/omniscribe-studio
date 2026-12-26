"""Generate crisp multi-resolution OmniScribe Studio PNG & ICO app icons (pure Python stdlib)."""
from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TAURI_ICONS = ROOT / "frontend-angular" / "src-tauri" / "icons"
PUBLIC_DIR = ROOT / "frontend-angular" / "public"
DOCS_ASSETS = ROOT / "docs" / "assets"


def _clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return lo if v < lo else (hi if v > hi else v)


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _mix_rgba(
    base: tuple[float, float, float, float],
    top: tuple[float, float, float, float],
) -> tuple[float, float, float, float]:
    ta = top[3]
    out_a = ta + base[3] * (1.0 - ta)
    if out_a <= 1e-6:
        return (0.0, 0.0, 0.0, 0.0)
    r = (top[0] * ta + base[0] * base[3] * (1.0 - ta)) / out_a
    g = (top[1] * ta + base[1] * base[3] * (1.0 - ta)) / out_a
    b = (top[2] * ta + base[2] * base[3] * (1.0 - ta)) / out_a
    return (r, g, b, out_a)


def _sd_rounded_box(px: float, py: float, cx: float, cy: float, hx: float, hy: float, r: float) -> float:
    dx = abs(px - cx) - (hx - r)
    dy = abs(py - cy) - (hy - r)
    outside = math.hypot(max(dx, 0.0), max(dy, 0.0))
    inside = min(max(dx, dy), 0.0)
    return outside + inside - r


def _point_in_poly(px: float, py: float, poly: list[tuple[float, float]]) -> bool:
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > py) != (y2 > py):
            x_int = (x2 - x1) * (py - y1) / (y2 - y1 + 1e-12) + x1
            if px < x_int:
                inside = not inside
    return inside


def _dist_to_segment(px: float, py: float, x1: float, y1: float, x2: float, y2: float) -> float:
    vx, vy = x2 - x1, y2 - y1
    wx, wy = px - x1, py - y1
    c1 = vx * wx + vy * wy
    if c1 <= 0:
        return math.hypot(px - x1, py - y1)
    c2 = vx * vx + vy * vy
    if c2 <= c1:
        return math.hypot(px - x2, py - y2)
    t = c1 / c2
    return math.hypot(px - (x1 + t * vx), py - (y1 + t * vy))


def _sample(u: float, v: float) -> tuple[float, float, float, float]:
    """Evaluates normalized coordinate (u, v) in [0, 1] x [0, 1]."""
    d_sq = _sd_rounded_box(u, v, 0.5, 0.5, 0.46, 0.46, 0.21)
    if d_sq > 0.0:
        return (0.0, 0.0, 0.0, 0.0)

    # Background obsidian gradient
    t = _clamp(u * 0.65 + v * 0.35)
    bg_r = _lerp(15, 22, t) / 255.0
    bg_g = _lerp(23, 30, t) / 255.0
    bg_b = _lerp(42, 62, t) / 255.0
    # Subtle inner radial glow
    dist_c = math.hypot(u - 0.5, v - 0.46)
    glow = math.exp(-(dist_c * dist_c) / 0.14) * 0.14
    col = (_clamp(bg_r + glow * 0.6), _clamp(bg_g + glow * 0.45), _clamp(bg_b + glow * 0.9), 1.0)

    # Squircle border gradient cyan -> indigo
    if d_sq > -0.022:
        bt = _clamp(u * 0.5 + (1.0 - v) * 0.5)
        br = _lerp(6, 129, bt) / 255.0
        bg = _lerp(182, 140, bt) / 255.0
        bb = _lerp(212, 248, bt) / 255.0
        col = _mix_rgba(col, (br, bg, bb, 0.95))

    # Outer orbital arc ring (cyan/amber subtle)
    r_c = math.hypot(u - 0.5, v - 0.5)
    if abs(r_c - 0.345) < 0.008:
        ang = math.atan2(v - 0.5, u - 0.5)
        if math.sin(ang * 8.0) > -0.15:
            col = _mix_rgba(col, (56 / 255.0, 189 / 255.0, 248 / 255.0, 0.55))

    # Inner gold subtle ring
    if abs(r_c - 0.285) < 0.0045:
        col = _mix_rgba(col, (245 / 255.0, 158 / 255.0, 11 / 255.0, 0.38))

    # Geometric fountain pen nib
    nib_poly = [(0.5, 0.15), (0.68, 0.52), (0.585, 0.77), (0.415, 0.77), (0.32, 0.52)]
    if _point_in_poly(u, v, nib_poly):
        gt = _clamp((v - 0.15) / 0.62 * 0.7 + (u - 0.32) / 0.36 * 0.3)
        gr = _lerp(251, 180, gt) / 255.0
        gg = _lerp(191, 83, gt) / 255.0
        gb = _lerp(36, 9, gt) / 255.0
        # Subtle central highlight facet on left half
        if u < 0.5:
            gr = _clamp(gr + 0.07)
            gg = _clamp(gg + 0.06)
        col = _mix_rgba(col, (gr, gg, gb, 1.0))

    # Nib slit
    if _dist_to_segment(u, v, 0.5, 0.15, 0.5, 0.535) < 0.011:
        col = _mix_rgba(col, (15 / 255.0, 23 / 255.0, 42 / 255.0, 1.0))

    # Nib breather hole with cyan ring
    d_hole = math.hypot(u - 0.5, v - 0.535)
    if d_hole < 0.044:
        col = _mix_rgba(col, (56 / 255.0, 189 / 255.0, 248 / 255.0, 1.0))
    if d_hole < 0.029:
        col = _mix_rgba(col, (15 / 255.0, 23 / 255.0, 42 / 255.0, 1.0))

    # Side neural-circuit strokes & nodes
    if _dist_to_segment(u, v, 0.37, 0.61, 0.27, 0.69) < 0.011:
        col = _mix_rgba(col, (56 / 255.0, 189 / 255.0, 248 / 255.0, 0.92))
    if _dist_to_segment(u, v, 0.63, 0.61, 0.73, 0.69) < 0.011:
        col = _mix_rgba(col, (129 / 255.0, 140 / 255.0, 248 / 255.0, 0.92))
    if math.hypot(u - 0.255, v - 0.705) < 0.024:
        col = _mix_rgba(col, (56 / 255.0, 189 / 255.0, 248 / 255.0, 1.0))
    if math.hypot(u - 0.745, v - 0.705) < 0.024:
        col = _mix_rgba(col, (168 / 255.0, 85 / 255.0, 247 / 255.0, 1.0))

    return col


def render_rgba(size: int, samples: int = 3) -> bytes:
    out = bytearray(size * size * 4)
    inv_n = 1.0 / (samples * samples)
    for y in range(size):
        for x in range(size):
            ar = ag = ab = aa = 0.0
            for sy in range(samples):
                v = (y + (sy + 0.5) / samples) / size
                for sx in range(samples):
                    u = (x + (sx + 0.5) / samples) / size
                    r, g, b, a = _sample(u, v)
                    ar += r * a
                    ag += g * a
                    ab += b * a
                    aa += a
            aa *= inv_n
            if aa > 1e-6:
                r_out = int(_clamp((ar * inv_n) / aa) * 255 + 0.5)
                g_out = int(_clamp((ag * inv_n) / aa) * 255 + 0.5)
                b_out = int(_clamp((ab * inv_n) / aa) * 255 + 0.5)
            else:
                r_out = g_out = b_out = 0
            a_out = int(_clamp(aa) * 255 + 0.5)
            idx = (y * size + x) * 4
            out[idx : idx + 4] = bytes((r_out, g_out, b_out, a_out))
    return bytes(out)


def encode_png(size: int, rgba: bytes) -> bytes:
    def _chunk(ctype: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(ctype + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", crc)

    raw_rows = bytearray()
    stride = size * 4
    for y in range(size):
        raw_rows.append(0)  # filter type None
        raw_rows.extend(rgba[y * stride : (y + 1) * stride])

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(raw_rows), level=9)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")


def encode_ico(png_entries: list[tuple[int, bytes]]) -> bytes:
    """Packs PNG-compressed icon frames into a modern Windows multi-size .ico container."""
    count = len(png_entries)
    header = struct.pack("<HHH", 0, 1, count)
    offset = 6 + 16 * count
    entries = bytearray()
    payload = bytearray()
    for sz, png_bytes in png_entries:
        dim_byte = 0 if sz >= 256 else sz
        entries.extend(
            struct.pack("<BBBBHHII", dim_byte, dim_byte, 0, 0, 1, 32, len(png_bytes), offset)
        )
        payload.extend(png_bytes)
        offset += len(png_bytes)
    return header + bytes(entries) + bytes(payload)


def main() -> None:
    TAURI_ICONS.mkdir(parents=True, exist_ok=True)
    PUBLIC_DIR.mkdir(parents=True, exist_ok=True)
    DOCS_ASSETS.mkdir(parents=True, exist_ok=True)

    frames: dict[int, bytes] = {}
    for sz, ss in ((16, 4), (32, 4), (48, 3), (64, 3), (128, 3), (256, 2)):
        png = encode_png(sz, render_rgba(sz, samples=ss))
        frames[sz] = png
        print(f"Rendered {sz}x{sz} PNG ({len(png)} bytes)")

    (TAURI_ICONS / "32x32.png").write_bytes(frames[32])
    (TAURI_ICONS / "128x128.png").write_bytes(frames[128])
    (TAURI_ICONS / "128x128@2x.png").write_bytes(frames[256])
    (DOCS_ASSETS / "app-icon-256.png").write_bytes(frames[256])

    ico_bytes = encode_ico([(s, frames[s]) for s in (16, 32, 48, 64, 128, 256)])
    (TAURI_ICONS / "icon.ico").write_bytes(ico_bytes)
    (PUBLIC_DIR / "favicon.ico").write_bytes(ico_bytes)
    print(f"Wrote multi-size ICO ({len(ico_bytes)} bytes)")


if __name__ == "__main__":
    main()
