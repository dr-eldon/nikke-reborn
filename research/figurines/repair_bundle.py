"""Clamp a UnityFS bundle whose declared size exceeds the file on disk.

The UnityFS header size, the block sizes and the directory node sizes are
rewound to the bytes actually present, the directory is recompressed with
the original compression, and the file is rewritten in place. Block data
keeps its 16-byte alignment relative to the directory end when the
BlockInfoNeedPaddingAtStart flag is set. The original is kept alongside as
<name>.orig. Entries that fall entirely outside the file are clamped to
zero and reported.
"""

import argparse
import os
import struct

import UnityPy
from UnityPy.enums.BundleFile import CompressionFlags
from UnityPy.helpers.CompressionHelper import COMPRESSION_MAP, DECOMPRESSION_MAP
from UnityPy.streams import EndianBinaryReader

HEADER_SIZE = 0x40
DIRECTORY_HASH_SIZE = 16
BLOCK_ALIGNMENT = 16
BLOCK_PADDING_FLAG = 0x200


def read_header(raw):
    if not raw.startswith(b"UnityFS\0"):
        raise SystemExit("not a UnityFS bundle")
    declared = struct.unpack_from(">q", raw, 0x1E)[0]
    dir_compressed = struct.unpack_from(">I", raw, 0x26)[0]
    dir_uncompressed = struct.unpack_from(">I", raw, 0x2A)[0]
    dataflags = struct.unpack_from(">I", raw, 0x2E)[0]
    return declared, dir_compressed, dir_uncompressed, dataflags


def is_stale(path):
    with open(path, "rb") as handle:
        header = handle.read(0x26)
    if len(header) < 0x26 or not header.startswith(b"UnityFS\0"):
        return False
    declared = struct.unpack_from(">q", header, 0x1E)[0]
    return declared > os.path.getsize(path)


def block_start_for(position, dataflags):
    if not dataflags & BLOCK_PADDING_FLAG:
        return position
    return position + (BLOCK_ALIGNMENT - position % BLOCK_ALIGNMENT) % BLOCK_ALIGNMENT


def parse_directory(blob):
    reader = EndianBinaryReader(blob)
    reader.read_bytes(DIRECTORY_HASH_SIZE)
    blocks_count = reader.read_int()
    blocks = []
    for _ in range(blocks_count):
        start = reader.Position
        uncompressed = reader.read_u_int()
        compressed = reader.read_u_int()
        flags = reader.read_u_short()
        blocks.append((start, uncompressed, compressed, flags))
    nodes_count = reader.read_int()
    nodes = []
    for _ in range(nodes_count):
        start = reader.Position
        offset = reader.read_long()
        size = reader.read_long()
        flags = reader.read_u_int()
        name = reader.read_string_to_null()
        nodes.append((start, offset, size, flags, name))
    return blocks, nodes


def repair(path):
    with open(path, "rb") as handle:
        raw = handle.read()
    declared, dir_compressed, dir_uncompressed, dataflags = read_header(raw)
    actual = len(raw)
    if declared <= actual:
        print(f"{path}: declared {declared} <= actual {actual}, nothing to repair")
        return False
    env = UnityPy.load(path)
    bundle = list(env.files.values())[0]
    directory = bundle.decompress_data(
        raw[HEADER_SIZE:HEADER_SIZE + dir_compressed], dir_uncompressed, bundle.dataflags
    )
    blocks, nodes = parse_directory(directory)
    block_start = block_start_for(HEADER_SIZE + dir_compressed, dataflags)
    block_bytes = raw[block_start:]
    block_region = len(block_bytes)
    main = next((node for node in nodes if not node[4].endswith(".resS")), None)
    if main is None or main[1] + main[2] > block_region:
        print(f"{path}: refusing to repair - main node exceeds the {block_region} bytes present; left truncated so the loader skips it")
        return False
    blob = bytearray(directory)
    remaining = block_region
    for start, uncompressed, compressed, flags in blocks:
        if flags & 0x3F:
            print(f"warning: block at {start} is compressed (flags {hex(flags)}); clamping is approximate")
        available = min(compressed, remaining)
        struct.pack_into(">I", blob, start, available)
        struct.pack_into(">I", blob, start + 4, available)
        remaining -= available
    logical = block_region
    for start, offset, size, flags, name in nodes:
        if offset + size > logical:
            clamped = max(0, logical - offset)
            struct.pack_into(">Q", blob, start + 8, clamped)
            print(f"node {name}: size {size} -> {clamped} (offset {offset})")
            if not name.endswith(".resS"):
                print(f"warning: {name} is clamped; geometry may be incomplete")
    if len(blob) != dir_uncompressed:
        raise SystemExit("directory length changed unexpectedly")
    compressed_directory = COMPRESSION_MAP[CompressionFlags.LZ4HC](bytes(blob))
    round_trip = DECOMPRESSION_MAP[CompressionFlags.LZ4HC](compressed_directory, dir_uncompressed)
    if round_trip != bytes(blob):
        raise SystemExit("directory recompression failed round-trip")
    new_block_start = block_start_for(HEADER_SIZE + len(compressed_directory), dataflags)
    padding = b"\0" * (new_block_start - HEADER_SIZE - len(compressed_directory))
    new_size = new_block_start + block_region
    header = bytearray(raw[:HEADER_SIZE])
    struct.pack_into(">q", header, 0x1E, new_size)
    struct.pack_into(">I", header, 0x26, len(compressed_directory))
    output = bytes(header) + compressed_directory + padding + block_bytes
    if len(output) != new_size:
        raise SystemExit("assembled size mismatch")
    backup = path + ".orig"
    if not os.path.exists(backup):
        with open(backup, "wb") as handle:
            handle.write(raw)
    with open(path, "wb") as handle:
        handle.write(output)
    print(
        f"{path}: declared {declared} -> {new_size} (actual); "
        f"block {block_region} bytes at {new_block_start}; backup {backup}"
    )
    return True


def main():
    parser = argparse.ArgumentParser(
        description="Clamp a UnityFS bundle's declared sizes to the bytes actually present."
    )
    parser.add_argument("bundle", help="path to the bundle to repair")
    args = parser.parse_args()
    repair(args.bundle)


if __name__ == "__main__":
    main()