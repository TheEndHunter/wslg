#!/usr/bin/env python3
# Licensed under the MIT license.
"""Validate the fixed VHD produced by hcsshim tar2ext4 -vhd."""
import json
from pathlib import Path
import struct
import sys


def validate(path):
    with path.open("rb") as image:
        size = image.seek(0, 2) - 512
        if size <= 0 or size % 512:
            raise ValueError("invalid VHD payload length")
        image.seek(size)
        footer = image.read(512)
        if footer[:8] != b"conectix" or footer[16:24] != b"\xff" * 8:
            raise ValueError("missing fixed VHD footer")
        current_size, _, disk_type, checksum = struct.unpack_from(">QIII", footer, 48)
        if disk_type != 2 or current_size != size:
            raise ValueError("incorrect VHD type or virtual size")
        if checksum != (~sum(footer[:64] + footer[68:]) & 0xffffffff):
            raise ValueError("invalid VHD footer checksum")
        # The exported filesystem starts at byte zero, without a partition table.
        image.seek(1024 + 56)
        if image.read(2) != b"\x53\xef":
            raise ValueError("missing ext superblock signature")
    return {"filename": path.name, "format": "vpc", "virtual-size": size}


if __name__ == "__main__":
    try:
        print(json.dumps(validate(Path(sys.argv[1])), indent=2))
    except (OSError, ValueError, struct.error) as error:
        sys.exit(f"Invalid WSLg system image: {error}")
