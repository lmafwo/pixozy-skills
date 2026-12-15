#!/usr/bin/env python3
"""Helper utilities for preparing pixel-aligned modular Pixozy clipart parts.

Helps external AI agents turn raw transparent part PNGs (eyes, hats, glasses,
hairstyles, accessories) into:
  1. `align`     — Shared-canvas transparent PNGs anchored into an exact box
                   (so swappable parts snap onto the base character with 0px drift),
                   optionally emitting a zoomed square swatch thumbnail.
  2. `thumb`     — Zoomed square swatch thumbnails (`thumb_image`) tightly cropped
                   around non-transparent pixels so tiny parts (eyes/glasses/hats)
                   are crisp and readable in the storefront picker.
  3. `composite` — Quick layered PNG smoke-test combining base + eyes + hat so
                   the agent can visually verify alignment before packing the ZIP.

Uses Pillow when installed (supports PNG/WebP/JPEG/etc.), and falls back to a
built-in zero-dependency pure-Python RGBA PNG backend so every agent can run it
out of the box without `pip install`.
"""

from __future__ import annotations

import argparse
import struct
import sys
import zlib
from pathlib import Path
from typing import List, Optional, Tuple

try:
    from PIL import Image as _PIL_Image  # type: ignore
except ImportError:
    _PIL_Image = None


# ---------------------------------------------------------------------------
# Pure-Python RGBA PNG fallback (zero external dependencies)
# ---------------------------------------------------------------------------

class _SimpleRGBA:
    """Minimal RGBA image buffer (`bytearray` of w*h*4 bytes) for stdlib fallback."""

    def __init__(self, width: int, height: int, pixels: bytearray):
        self.width = width
        self.height = height
        self.pixels = pixels

    @classmethod
    def new(cls, width: int, height: int, rgba: Tuple[int, int, int, int]) -> "_SimpleRGBA":
        r, g, b, a = rgba
        row = bytes((r, g, b, a)) * width
        return cls(width, height, bytearray(row * height))

    def getpixel(self, xy: Tuple[int, int]) -> Tuple[int, int, int, int]:
        x, y = xy
        i = (y * self.width + x) * 4
        return (self.pixels[i], self.pixels[i + 1], self.pixels[i + 2], self.pixels[i + 3])

    def getbbox(self, alpha_threshold: int = 1) -> Optional[Tuple[int, int, int, int]]:
        min_x, min_y = self.width, self.height
        max_x, max_y = -1, -1
        px = self.pixels
        w = self.width
        for y in range(self.height):
            row_off = y * w * 4
            for x in range(w):
                if px[row_off + x * 4 + 3] >= alpha_threshold:
                    if x < min_x:
                        min_x = x
                    if x > max_x:
                        max_x = x
                    if y < min_y:
                        min_y = y
                    if y > max_y:
                        max_y = y
        if max_x < min_x:
            return None
        return (min_x, min_y, max_x + 1, max_y + 1)

    def crop(self, bbox: Tuple[int, int, int, int]) -> "_SimpleRGBA":
        x0, y0, x1, y1 = bbox
        nw, nh = max(1, x1 - x0), max(1, y1 - y0)
        out = bytearray(nw * nh * 4)
        src_stride = self.width * 4
        dst_stride = nw * 4
        for y in range(nh):
            s = (y0 + y) * src_stride + x0 * 4
            d = y * dst_stride
            out[d : d + dst_stride] = self.pixels[s : s + dst_stride]
        return _SimpleRGBA(nw, nh, out)

    def resize(self, new_w: int, new_h: int) -> "_SimpleRGBA":
        """Premultiplied-alpha bilinear resize (prevents dark halos on transparent edges)."""
        if new_w == self.width and new_h == self.height:
            return _SimpleRGBA(self.width, self.height, bytearray(self.pixels))
        out = bytearray(new_w * new_h * 4)
        sw, sh = self.width, self.height
        src = self.pixels
        for dy in range(new_h):
            fy = (dy + 0.5) * sh / new_h - 0.5
            y0 = max(0, min(sh - 1, int(fy)))
            y1 = min(sh - 1, y0 + 1)
            wy = max(0.0, fy - y0)
            row0 = y0 * sw * 4
            row1 = y1 * sw * 4
            out_row = dy * new_w * 4
            for dx in range(new_w):
                fx = (dx + 0.5) * sw / new_w - 0.5
                x0 = max(0, min(sw - 1, int(fx)))
                x1 = min(sw - 1, x0 + 1)
                wx = max(0.0, fx - x0)
                i00 = row0 + x0 * 4
                i10 = row0 + x1 * 4
                i01 = row1 + x0 * 4
                i11 = row1 + x1 * 4
                o = out_row + dx * 4
                w00 = (1.0 - wx) * (1.0 - wy)
                w10 = wx * (1.0 - wy)
                w01 = (1.0 - wx) * wy
                w11 = wx * wy

                a00 = src[i00 + 3] * w00
                a10 = src[i10 + 3] * w10
                a01 = src[i01 + 3] * w01
                a11 = src[i11 + 3] * w11
                sum_a = a00 + a10 + a01 + a11
                if sum_a <= 1e-6:
                    out[o : o + 4] = b"\x00\x00\x00\x00"
                    continue
                for c in range(3):
                    pre = src[i00 + c] * a00 + src[i10 + c] * a10 + src[i01 + c] * a01 + src[i11 + c] * a11
                    out[o + c] = max(0, min(255, int(round(pre / sum_a))))
                out[o + 3] = max(0, min(255, int(round(sum_a))))
        return _SimpleRGBA(new_w, new_h, out)

    def alpha_composite(self, overlay: "_SimpleRGBA", dest: Tuple[int, int] = (0, 0)) -> None:
        ox, oy = dest
        dst = self.pixels
        src = overlay.pixels
        for sy in range(overlay.height):
            ty = oy + sy
            if ty < 0 or ty >= self.height:
                continue
            srow = sy * overlay.width * 4
            drow = ty * self.width * 4
            for sx in range(overlay.width):
                tx = ox + sx
                if tx < 0 or tx >= self.width:
                    continue
                si = srow + sx * 4
                sa = src[si + 3]
                if sa == 0:
                    continue
                di = drow + tx * 4
                if sa == 255:
                    dst[di : di + 4] = src[si : si + 4]
                    continue
                da = dst[di + 3]
                sf = sa / 255.0
                df = da / 255.0
                out_a = sf + df * (1.0 - sf)
                if out_a <= 0.0:
                    dst[di : di + 4] = b"\x00\x00\x00\x00"
                else:
                    for c in range(3):
                        val = (src[si + c] * sf + dst[di + c] * df * (1.0 - sf)) / out_a
                        dst[di + c] = max(0, min(255, int(round(val))))
                    dst[di + 3] = max(0, min(255, int(round(out_a * 255.0))))


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    return b if pb <= pc else c


def _read_png_rgba(path: Path) -> _SimpleRGBA:
    raw = path.read_bytes()
    if raw[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"Unsupported non-PNG file without Pillow installed: {path}")
    pos = 8
    width = height = bit_depth = color_type = interlace = 0
    idat = bytearray()
    plte: bytes = b""
    trns: bytes = b""
    while pos + 8 <= len(raw):
        length, ctype = struct.unpack(">I4s", raw[pos : pos + 8])
        cdata = raw[pos + 8 : pos + 8 + length]
        pos += 12 + length
        if ctype == b"IHDR":
            width, height, bit_depth, color_type, _comp, _filt, interlace = struct.unpack(">IIBBBBB", cdata)
        elif ctype == b"PLTE":
            plte = cdata
        elif ctype == b"tRNS":
            trns = cdata
        elif ctype == b"IDAT":
            idat.extend(cdata)
        elif ctype == b"IEND":
            break

    supported_indexed = color_type == 3 and bit_depth in (1, 2, 4, 8)
    supported_direct = color_type in (0, 2, 4, 6) and bit_depth == 8
    if interlace != 0 or not (supported_indexed or supported_direct):
        raise ValueError(
            f"PNG format (bit_depth={bit_depth}, color_type={color_type}, interlace={interlace}) "
            f"requires Pillow (`pip install pillow`): {path}"
        )

    palette_rgba: List[Tuple[int, int, int, int]] = []
    gray_trns: Optional[int] = None
    rgb_trns: Optional[Tuple[int, int, int]] = None
    if color_type == 3:
        if not plte or len(plte) % 3 != 0:
            raise ValueError(f"Indexed PNG missing valid PLTE chunk: {path}")
        n_entries = len(plte) // 3
        for idx in range(n_entries):
            alpha = trns[idx] if idx < len(trns) else 255
            palette_rgba.append((plte[idx * 3], plte[idx * 3 + 1], plte[idx * 3 + 2], alpha))
    elif color_type == 0 and len(trns) >= 2:
        gray_trns = struct.unpack(">H", trns[:2])[0] & 0xFF
    elif color_type == 2 and len(trns) >= 6:
        r_k, g_k, b_k = struct.unpack(">HHH", trns[:6])
        rgb_trns = (r_k & 0xFF, g_k & 0xFF, b_k & 0xFF)

    if color_type == 3:
        bpp = 1
        stride = (width * bit_depth + 7) // 8
    else:
        bpp = {0: 1, 2: 3, 4: 2, 6: 4}[color_type]
        stride = width * bpp

    decompressed = zlib.decompress(bytes(idat))
    prev = bytearray(stride)
    out = bytearray(width * height * 4)
    src_pos = 0
    for y in range(height):
        ftype = decompressed[src_pos]
        src_pos += 1
        row = bytearray(decompressed[src_pos : src_pos + stride])
        src_pos += stride
        if ftype == 1:
            for i in range(bpp, stride):
                row[i] = (row[i] + row[i - bpp]) & 0xFF
        elif ftype == 2:
            for i in range(stride):
                row[i] = (row[i] + prev[i]) & 0xFF
        elif ftype == 3:
            for i in range(stride):
                left = row[i - bpp] if i >= bpp else 0
                row[i] = (row[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif ftype == 4:
            for i in range(stride):
                a = row[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                row[i] = (row[i] + _paeth(a, b, c)) & 0xFF
        elif ftype != 0:
            raise ValueError(f"Unknown PNG filter type {ftype}")
        prev = row
        dst_off = y * width * 4
        if color_type == 6:
            out[dst_off : dst_off + width * 4] = row
        elif color_type == 2:
            for x in range(width):
                si = x * 3
                di = dst_off + x * 4
                r, g, b = row[si], row[si + 1], row[si + 2]
                out[di] = r
                out[di + 1] = g
                out[di + 2] = b
                out[di + 3] = 0 if rgb_trns is not None and (r, g, b) == rgb_trns else 255
        elif color_type == 4:
            for x in range(width):
                g, a = row[x * 2], row[x * 2 + 1]
                di = dst_off + x * 4
                out[di] = out[di + 1] = out[di + 2] = g
                out[di + 3] = a
        elif color_type == 0:
            for x in range(width):
                g = row[x]
                di = dst_off + x * 4
                out[di] = out[di + 1] = out[di + 2] = g
                out[di + 3] = 0 if gray_trns is not None and g == gray_trns else 255
        else:  # color_type == 3 (indexed palette with optional tRNS)
            mask = (1 << bit_depth) - 1
            ppb = 8 // bit_depth
            for x in range(width):
                byte_val = row[x // ppb]
                shift = 8 - bit_depth * ((x % ppb) + 1)
                idx = (byte_val >> shift) & mask
                rgba = palette_rgba[idx] if idx < len(palette_rgba) else (0, 0, 0, 0)
                di = dst_off + x * 4
                out[di] = rgba[0]
                out[di + 1] = rgba[1]
                out[di + 2] = rgba[2]
                out[di + 3] = rgba[3]
    return _SimpleRGBA(width, height, out)


def _write_png_rgba(img: _SimpleRGBA, out_path: Path) -> None:
    def chunk(ctype: bytes, cdata: bytes) -> bytes:
        return struct.pack(">I", len(cdata)) + ctype + cdata + struct.pack(">I", zlib.crc32(ctype + cdata) & 0xFFFFFFFF)

    raw_rows = bytearray()
    stride = img.width * 4
    for y in range(img.height):
        raw_rows.append(0)
        raw_rows.extend(img.pixels[y * stride : (y + 1) * stride])
    ihdr = struct.pack(">IIBBBBB", img.width, img.height, 8, 6, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(bytes(raw_rows), 6)) + chunk(b"IEND", b"")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(png)


# ---------------------------------------------------------------------------
# Public helpers
# ---------------------------------------------------------------------------

def _parse_size(spec: str) -> Tuple[int, int]:
    parts = spec.lower().replace("×", "x").split("x")
    if len(parts) != 2:
        raise ValueError(f"Invalid size '{spec}'; expected WxH (e.g. 1000x1000)")
    w, h = int(parts[0]), int(parts[1])
    if w <= 0 or h <= 0:
        raise ValueError(f"Size must be positive: '{spec}'")
    return w, h


def _parse_box(spec: str) -> Tuple[int, int, int, int]:
    parts = [int(x.strip()) for x in spec.split(",")]
    if len(parts) != 4:
        raise ValueError(f"Invalid anchor '{spec}'; expected x,y,w,h")
    x, y, w, h = parts
    if w <= 0 or h <= 0:
        raise ValueError(f"Anchor width/height must be positive: '{spec}'")
    return x, y, w, h


def _parse_rgba(hex_color: Optional[str]) -> Tuple[int, int, int, int]:
    if not hex_color or hex_color.lower() == "transparent":
        return (0, 0, 0, 0)
    raw = hex_color.strip().lstrip("#")
    if len(raw) == 3:
        raw = "".join(ch * 2 for ch in raw)
    if len(raw) == 6:
        return (int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16), 255)
    if len(raw) == 8:
        return (int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16), int(raw[6:8], 16))
    raise ValueError(f"Invalid hex color '{hex_color}'")


def _compute_anchor_pos(
    anchor: Tuple[int, int, int, int], new_w: int, new_h: int, align: str
) -> Tuple[int, int]:
    ax, ay, aw, ah = anchor
    if align == "center":
        return ax + (aw - new_w) // 2, ay + (ah - new_h) // 2
    if align == "bottom-center":
        return ax + (aw - new_w) // 2, ay + (ah - new_h)
    if align == "top-center":
        return ax + (aw - new_w) // 2, ay
    if align == "left-center":
        return ax, ay + (ah - new_h) // 2
    if align == "right-center":
        return ax + (aw - new_w), ay + (ah - new_h) // 2
    raise ValueError(f"Unsupported align mode: '{align}'")


def make_zoomed_thumbnail(
    src_path: Path,
    out_path: Path,
    size: int = 256,
    padding_ratio: float = 0.12,
    bg_color: Optional[str] = "transparent",
    alpha_threshold: int = 8,
) -> Path:
    pad = max(0, int(round(size * padding_ratio)))
    inner = max(1, size - 2 * pad)
    bg_rgba = _parse_rgba(bg_color)

    if _PIL_Image is not None:
        src = _PIL_Image.open(src_path).convert("RGBA")
        alpha = src.getchannel("A")
        mask = alpha.point(lambda p: 255 if p >= alpha_threshold else 0) if alpha_threshold > 0 else alpha
        bbox = mask.getbbox()
        cropped = src.crop(bbox) if bbox else src
        scale = min(inner / max(1, cropped.width), inner / max(1, cropped.height))
        new_w, new_h = max(1, int(round(cropped.width * scale))), max(1, int(round(cropped.height * scale)))
        resized = cropped.resize((new_w, new_h), _PIL_Image.Resampling.LANCZOS)
        canvas = _PIL_Image.new("RGBA", (size, size), bg_rgba)
        canvas.alpha_composite(resized, ((size - new_w) // 2, (size - new_h) // 2))
        out_path.parent.mkdir(parents=True, exist_ok=True)
        canvas.save(out_path, format="PNG", optimize=True)
        return out_path

    src = _read_png_rgba(src_path)
    bbox = src.getbbox(alpha_threshold=max(1, alpha_threshold))
    cropped = src.crop(bbox) if bbox else src
    scale = min(inner / max(1, cropped.width), inner / max(1, cropped.height))
    new_w, new_h = max(1, int(round(cropped.width * scale))), max(1, int(round(cropped.height * scale)))
    resized = cropped.resize(new_w, new_h)
    canvas = _SimpleRGBA.new(size, size, bg_rgba)
    canvas.alpha_composite(resized, ((size - new_w) // 2, (size - new_h) // 2))
    _write_png_rgba(canvas, out_path)
    return out_path


def align_part_to_canvas(
    src_path: Path,
    out_path: Path,
    canvas_size: Tuple[int, int],
    anchor: Tuple[int, int, int, int],
    align: str = "center",
    alpha_threshold: int = 8,
    thumb_path: Optional[Path] = None,
    thumb_size: int = 256,
    thumb_bg: Optional[str] = "transparent",
) -> Path:
    _ax, _ay, aw, ah = anchor

    if _PIL_Image is not None:
        src = _PIL_Image.open(src_path).convert("RGBA")
        alpha = src.getchannel("A")
        mask = alpha.point(lambda p: 255 if p >= alpha_threshold else 0) if alpha_threshold > 0 else alpha
        bbox = mask.getbbox()
        cropped = src.crop(bbox) if bbox else src
        scale = min(aw / max(1, cropped.width), ah / max(1, cropped.height))
        new_w, new_h = max(1, int(round(cropped.width * scale))), max(1, int(round(cropped.height * scale)))
        resized = cropped.resize((new_w, new_h), _PIL_Image.Resampling.LANCZOS)
        dx, dy = _compute_anchor_pos(anchor, new_w, new_h, align)
        canvas = _PIL_Image.new("RGBA", canvas_size, (0, 0, 0, 0))
        canvas.alpha_composite(resized, (dx, dy))
        out_path.parent.mkdir(parents=True, exist_ok=True)
        canvas.save(out_path, format="PNG", optimize=True)
    else:
        src = _read_png_rgba(src_path)
        bbox = src.getbbox(alpha_threshold=max(1, alpha_threshold))
        cropped = src.crop(bbox) if bbox else src
        scale = min(aw / max(1, cropped.width), ah / max(1, cropped.height))
        new_w, new_h = max(1, int(round(cropped.width * scale))), max(1, int(round(cropped.height * scale)))
        resized = cropped.resize(new_w, new_h)
        dx, dy = _compute_anchor_pos(anchor, new_w, new_h, align)
        canvas = _SimpleRGBA.new(canvas_size[0], canvas_size[1], (0, 0, 0, 0))
        canvas.alpha_composite(resized, (dx, dy))
        _write_png_rgba(canvas, out_path)

    if thumb_path is not None:
        make_zoomed_thumbnail(
            out_path,
            thumb_path,
            size=thumb_size,
            bg_color=thumb_bg,
            alpha_threshold=alpha_threshold,
        )
    return out_path


def composite_layers(
    layer_paths: List[Path],
    out_path: Path,
    bg_color: Optional[str] = "#ffffff",
) -> Path:
    if not layer_paths:
        raise ValueError("Provide at least one layer PNG to composite")
    bg_rgba = _parse_rgba(bg_color)

    if _PIL_Image is not None:
        imgs = [_PIL_Image.open(p).convert("RGBA") for p in layer_paths]
        w, h = imgs[0].size
        canvas = _PIL_Image.new("RGBA", (w, h), bg_rgba)
        for img in imgs:
            if img.size != (w, h):
                img = img.resize((w, h), _PIL_Image.Resampling.LANCZOS)
            canvas.alpha_composite(img)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        canvas.save(out_path, format="PNG", optimize=True)
        return out_path

    imgs = [_read_png_rgba(p) for p in layer_paths]
    w, h = imgs[0].width, imgs[0].height
    canvas = _SimpleRGBA.new(w, h, bg_rgba)
    for img in imgs:
        if img.width != w or img.height != h:
            img = img.resize(w, h)
        canvas.alpha_composite(img)
    _write_png_rgba(canvas, out_path)
    return out_path


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Align modular Pixozy clipart parts, generate zoomed swatches, and composite checks."
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_align = sub.add_parser("align", help="Fit cropped transparent part into a shared master canvas anchor box")
    p_align.add_argument("input", help="Input transparent part PNG")
    p_align.add_argument("output", help="Output shared-canvas transparent PNG")
    p_align.add_argument("--canvas", required=True, help="Master canvas WxH (e.g. 1000x1000)")
    p_align.add_argument("--anchor", required=True, help="Target box x,y,w,h on master canvas")
    p_align.add_argument(
        "--align",
        default="center",
        choices=["center", "bottom-center", "top-center", "left-center", "right-center"],
        help="Alignment inside the anchor box (use bottom-center for hats!)",
    )
    p_align.add_argument("--alpha-threshold", type=int, default=8)
    p_align.add_argument("--thumb", help="Optional output path for zoomed swatch thumbnail PNG")
    p_align.add_argument("--thumb-size", type=int, default=256)
    p_align.add_argument("--thumb-bg", default="transparent", help="Hex color or 'transparent'")

    p_thumb = sub.add_parser("thumb", help="Crop transparent bounds and emit a zoomed swatch thumbnail PNG")
    p_thumb.add_argument("input", help="Input part PNG (full-canvas or cropped)")
    p_thumb.add_argument("output", help="Output swatch thumbnail PNG")
    p_thumb.add_argument("--size", type=int, default=256)
    p_thumb.add_argument("--padding", type=float, default=0.12)
    p_thumb.add_argument("--bg", default="transparent", help="Hex color (e.g. #f8f9fb) or 'transparent'")
    p_thumb.add_argument("--alpha-threshold", type=int, default=8)

    p_comp = sub.add_parser("composite", help="Stack bottom-to-top part PNGs for visual alignment verification")
    p_comp.add_argument("layers", nargs="+", help="Bottom-to-top PNG paths (e.g. base.png eyes.png hat.png)")
    p_comp.add_argument("--out", required=True, help="Output verification PNG path")
    p_comp.add_argument("--bg", default="#ffffff", help="Background hex color or 'transparent'")

    args = parser.parse_args(argv)
    if args.cmd == "align":
        out = align_part_to_canvas(
            Path(args.input),
            Path(args.output),
            canvas_size=_parse_size(args.canvas),
            anchor=_parse_box(args.anchor),
            align=args.align,
            alpha_threshold=args.alpha_threshold,
            thumb_path=Path(args.thumb) if args.thumb else None,
            thumb_size=args.thumb_size,
            thumb_bg=args.thumb_bg,
        )
        print(f"Aligned part: {out}")
        if args.thumb:
            print(f"Zoomed swatch: {args.thumb}")
    elif args.cmd == "thumb":
        out = make_zoomed_thumbnail(
            Path(args.input),
            Path(args.output),
            size=args.size,
            padding_ratio=args.padding,
            bg_color=args.bg,
            alpha_threshold=args.alpha_threshold,
        )
        print(f"Zoomed swatch: {out}")
    elif args.cmd == "composite":
        out = composite_layers([Path(p) for p in args.layers], Path(args.out), bg_color=args.bg)
        print(f"Verification composite: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
