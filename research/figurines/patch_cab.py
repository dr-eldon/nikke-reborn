#!/usr/bin/env python3
"""Rewrite the main-asset PPtr of a CAB bundle so a chosen object becomes
the loadable main asset (LoadAsset(GetAllAssetNames()[0]) returns it).

The main PPtr is the unique {file_id=0, path_id, 8 zero bytes} pattern
inside the manifest object region (the pid-1 self-reference is excluded).
"""

import argparse
import io
import os
import struct
import sys


def manifest_region(data: bytes) -> tuple[int, int, list[int]]:
    import UnityPy

    env = UnityPy.load(io.BytesIO(data))
    cab = data.find(b"CAB-")
    if cab < 0:
        raise RuntimeError("no CAB- header")
    manifest = [o for o in env.objects if o.type == 142]
    if not manifest:
        raise RuntimeError("no manifest object")
    base = cab + 63
    start = base + manifest[0].byte_start
    end = start + manifest[0].byte_size
    pids = [o.path_id for o in env.objects if o.path_id != 1]
    return start, end, pids


def find_main_pptr(data: bytes, start: int, end: int, pids: list[int]) -> int:
    candidates = []
    for pid in pids:
        pattern = struct.pack("<iq", 0, pid) + b"\x00" * 8
        i = data.find(pattern, start)
        while i >= 0 and i + 20 <= end:
            candidates.append((i, pid))
            i = data.find(pattern, i + 1)
    if len(candidates) != 1:
        raise RuntimeError(f"expected 1 main-PPtr candidate, found {len(candidates)}: {candidates}")
    return candidates[0][0]


def patch_bundle(bundle: str, pid: int, out: str) -> None:
    with open(bundle, "rb") as f:
        data = bytearray(f.read())

    start, end, pids = manifest_region(bytes(data))
    off = find_main_pptr(bytes(data), start, end, pids)
    current = struct.unpack_from("<q", data, off + 4)[0]
    struct.pack_into("<q", data, off + 4, pid)

    header = data.find(b"CAB-")
    if header >= 0:
        hex_end = header + 4
        while hex_end < len(data) and data[hex_end:hex_end + 1] in b"0123456789abcdef":
            hex_end += 1
        data[hex_end - 4:hex_end] = b"1d1e"

    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    with open(out, "wb") as f:
        f.write(data)

    print(f"{bundle}: main PPtr @{off:#x} pid {current} -> {pid} => {out}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("bundle")
    ap.add_argument("--pid", type=int, required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    patch_bundle(args.bundle, args.pid, args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
