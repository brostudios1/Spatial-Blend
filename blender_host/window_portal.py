#!/usr/bin/env python3
"""
SpatialBlend Floating Blender Window Portal (Zero-Dependency Win32 Capture & Input Bridge).

Captures a live Desktop Blender GUI window via Win32 `PrintWindow(PW_RENDERFULLCONTENT)`,
encodes a compact SBVP v1 PNG binary frame using stdlib `zlib` + NumPy, and streams it
to a floating 3D quad inside Godot VR. Also forwards VR laser hover/click/scroll back
to the captured Blender window so artists can tweak Shader Nodes, Geometry Nodes, UV
Editor, or Outliner right beside their 1:1 sculpture in VR.

Binary packet format (SBVP v1, little-endian):
    Offset  Size  Type    Field
    0       4     bytes   Magic: b"SBVP"
    4       1     uint8   Version: 1
    5       1     uint8   Format: 1 (PNG)
    6       2     uint16  Width
    8       2     uint16  Height
    10      2     uint16  Reserved (0)
    12      ...   bytes   Raw PNG payload
"""

from __future__ import annotations

import ctypes
import os
import struct
import sys
import zlib
from typing import Any

if sys.platform == "win32":
    from ctypes import wintypes
else:
    wintypes = None  # type: ignore[assignment]

try:
    import numpy as np

    HAS_NUMPY = True
except ImportError:
    np = None  # type: ignore[assignment]
    HAS_NUMPY = False

SBVP_MAGIC = b"SBVP"
SBVP_VERSION = 1
SBVP_FMT_PNG = 1


def _encode_png_rgb(rgb_bytes: bytes, width: int, height: int) -> bytes:
    """Pure-stdlib fast PNG encoder (zlib level 1 for low-latency VR streaming)."""
    def _chunk(ctype: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(ctype + data) & 0xFFFFFFFF
        return struct.pack("!I", len(data)) + ctype + data + struct.pack("!I", crc)

    stride = width * 3
    # Prefix each scanline with filter byte 0x00 (None)
    if HAS_NUMPY:
        arr = np.frombuffer(rgb_bytes, dtype=np.uint8).reshape(height, stride)
        filtered = np.empty((height, stride + 1), dtype=np.uint8)
        filtered[:, 0] = 0
        filtered[:, 1:] = arr
        raw = filtered.tobytes()
    else:
        raw = b"".join(b"\x00" + rgb_bytes[y * stride : (y + 1) * stride] for y in range(height))

    ihdr = struct.pack("!IIBBBBB", width, height, 8, 2, 0, 0, 0)
    idat = zlib.compress(raw, level=1)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")


def pack_sbvp_frame(width: int, height: int, png_bytes: bytes) -> bytes:
    header = struct.pack("<4sBBHHH", SBVP_MAGIC, SBVP_VERSION, SBVP_FMT_PNG, width, height, 0)
    return header + png_bytes


def find_blender_hwnds() -> list[tuple[int, str]]:
    """Return [(hwnd, window_title), ...] for visible windows owned by this Blender process."""
    if sys.platform != "win32":
        return []
    user32 = ctypes.windll.user32
    pid = os.getpid()
    results: list[tuple[int, str]] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def _cb(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        win_pid = ctypes.c_ulong(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(win_pid))
        if win_pid.value != pid:
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        results.append((int(hwnd), buf.value))
        return True

    user32.EnumWindows(_cb, 0)
    return results


if sys.platform == "win32" and wintypes is not None:
    class _BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", wintypes.DWORD),
            ("biWidth", wintypes.LONG),
            ("biHeight", wintypes.LONG),
            ("biPlanes", wintypes.WORD),
            ("biBitCount", wintypes.WORD),
            ("biCompression", wintypes.DWORD),
            ("biSizeImage", wintypes.DWORD),
            ("biXPelsPerMeter", wintypes.LONG),
            ("biYPelsPerMeter", wintypes.LONG),
            ("biClrUsed", wintypes.DWORD),
            ("biClrImportant", wintypes.DWORD),
        ]

    class _BITMAPINFO(ctypes.Structure):
        _fields_ = [("bmiHeader", _BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]


def capture_hwnd_sbvp(hwnd: int, max_width: int = 864) -> bytes | None:
    """Capture a Win32 window via PrintWindow(PW_RENDERFULLCONTENT) into an SBVP v1 PNG frame."""
    if sys.platform != "win32" or not hwnd:
        return None
    try:
        user32 = ctypes.windll.user32
        gdi32 = ctypes.windll.gdi32

        rect = wintypes.RECT()
        if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
            return None
        w = int(rect.right - rect.left)
        h = int(rect.bottom - rect.top)
        if w < 32 or h < 32:
            return None

        hwnd_dc = user32.GetDC(hwnd)
        if not hwnd_dc:
            return None
        mem_dc = gdi32.CreateCompatibleDC(hwnd_dc)

        bmi = _BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = w
        bmi.bmiHeader.biHeight = -h  # Top-down DIB
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = 0  # BI_RGB

        bits_ptr = ctypes.c_void_p()
        hbmp = gdi32.CreateDIBSection(mem_dc, ctypes.byref(bmi), 0, ctypes.byref(bits_ptr), None, 0)
        if not hbmp:
            gdi32.DeleteDC(mem_dc)
            user32.ReleaseDC(hwnd, hwnd_dc)
            return None

        old_obj = gdi32.SelectObject(mem_dc, hbmp)
        try:
            # PW_CLIENTONLY (1) | PW_RENDERFULLCONTENT (2) = 3
            ok = user32.PrintWindow(hwnd, mem_dc, 3)
            if not ok:
                gdi32.BitBlt(mem_dc, 0, 0, w, h, hwnd_dc, 0, 0, 0x00CC0020)

            buf_size = w * h * 4
            raw_bgra = ctypes.string_at(bits_ptr, buf_size)
        finally:
            gdi32.SelectObject(mem_dc, old_obj)
            gdi32.DeleteObject(hbmp)
            gdi32.DeleteDC(mem_dc)
            user32.ReleaseDC(hwnd, hwnd_dc)

        if HAS_NUMPY:
            img = np.frombuffer(raw_bgra, dtype=np.uint8).reshape(h, w, 4)
            step = max(1, (w + max_width - 1) // max_width)
            rgb = np.ascontiguousarray(img[::step, ::step, [2, 1, 0]])
            out_h, out_w = int(rgb.shape[0]), int(rgb.shape[1])
            png_bytes = _encode_png_rgb(rgb.tobytes(), out_w, out_h)
            return pack_sbvp_frame(out_w, out_h, png_bytes)

        return None
    except Exception:
        return None


def send_portal_input(
    hwnd: int,
    action: str,
    u: float,
    v: float,
    button: str = "left",
    wheel_delta: int = 0,
) -> bool:
    """Forward VR laser pointer coordinates (u, v in 0..1) into the Blender window."""
    if sys.platform != "win32" or not hwnd:
        return False
    try:
        user32 = ctypes.windll.user32
        rect = wintypes.RECT()
        if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
            return False
        cx = int(max(0.0, min(1.0, u)) * max(1, rect.right - rect.left))
        cy = int(max(0.0, min(1.0, v)) * max(1, rect.bottom - rect.top))

        pt = wintypes.POINT(cx, cy)
        user32.ClientToScreen(hwnd, ctypes.byref(pt))
        lparam = (cy << 16) | (cx & 0xFFFF)

        WM_MOUSEMOVE = 0x0200
        WM_LBUTTONDOWN = 0x0201
        WM_LBUTTONUP = 0x0202
        WM_RBUTTONDOWN = 0x0204
        WM_RBUTTONUP = 0x0205
        WM_MOUSEWHEEL = 0x020A

        if action == "move":
            user32.PostMessageW(hwnd, WM_MOUSEMOVE, 0, lparam)
        elif action == "down":
            user32.SetCursorPos(pt.x, pt.y)
            msg = WM_RBUTTONDOWN if button == "right" else WM_LBUTTONDOWN
            wparam = 0x0002 if button == "right" else 0x0001
            user32.PostMessageW(hwnd, msg, wparam, lparam)
        elif action == "up":
            msg = WM_RBUTTONUP if button == "right" else WM_LBUTTONUP
            user32.PostMessageW(hwnd, msg, 0, lparam)
        elif action == "wheel":
            wp = (int(wheel_delta) * 120) << 16
            user32.PostMessageW(hwnd, WM_MOUSEWHEEL, wp & 0xFFFFFFFF, (pt.y << 16) | (pt.x & 0xFFFF))
        return True
    except Exception:
        return False
