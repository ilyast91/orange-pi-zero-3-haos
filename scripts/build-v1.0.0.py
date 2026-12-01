#!/usr/bin/env python3
"""Repack the two pinned input images into the tested v1.0.0 disk image."""

import argparse
import hashlib
import lzma
import os
from pathlib import Path
import struct
import tempfile
import zlib

SECTOR = 512
SPL = 16 * SECTOR
BOOT_SIZE = 847_581
GPT_TABLE = 1792 * SECTOR
ESP = 2048 * SECTOR
HAOS_SHA = "16580d8baad9eae15e6e912a044526bed885cb8037cd0d426946bc03e1c0267b"
DONOR_SHA = "895ebf5aa4c937cb8421dcae6b9e37a0fee66adbfa4493630760b12b610ac9a4"
IMAGE_SHA = "2001e6e6150c7c496c1e55c9c46a875b9cfd9f7ece0e707009e6522fa99b5ad1"
CMDLINE = (
    b"console=ttyS0 console=tty0 earlycon=uart8250,mmio32,0x05000000 "
    b"keep_bootcon ignore_loglevel initcall_blacklist=dw8250_platform_driver_init "
    b"clk_ignore_unused\n"
)
OLD_FALLBACK = b'''# No bootable slot found, choose rescue...
if [ "$default" -eq 99 ]; then
    if [ "$A_OK" -eq 1 ]; then
        default=2
    fi
    if [ "$B_OK" -eq 1 ]; then
        default=3
    fi
fi'''
NEW_FALLBACK = b'''# No bootable slot found, keep A if B is not marked OK.
if [ "$default" -eq 99 ]; then
    if [ "$B_OK" -eq 0 ]; then
        default=0
    else
        default=3
    fi
fi'''


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(file):
    file.seek(0)
    return hashlib.file_digest(file, "sha256").hexdigest()


def update_gpt(header, table_lba=None):
    require(header[:8] == b"EFI PART", "Invalid GPT signature")
    if table_lba is not None:
        struct.pack_into("<Q", header, 72, table_lba)
    struct.pack_into("<Q", header, 40, 1824)  # First usable LBA.
    size = struct.unpack_from("<I", header, 12)[0]
    struct.pack_into("<I", header, 16, 0)
    struct.pack_into("<I", header, 16, zlib.crc32(header[:size]))
    return header


def patch_esp(image):
    # FAT16 directory entries and data offsets for the pinned HAOS 18.4 ESP.
    def patch(entry, offset, capacity, name, transform):
        image.seek(ESP + entry)
        record = image.read(32)
        require(record[:11] == name, f"Unexpected FAT entry: {name!r}")
        size = struct.unpack_from("<I", record, 28)[0]
        image.seek(ESP + offset)
        replacement = transform(image.read(size))
        require(max(size, len(replacement)) <= capacity, f"Not enough space: {name!r}")
        image.seek(ESP + offset)
        image.write(replacement.ljust(max(size, len(replacement)), b"\x00"))
        image.seek(ESP + entry + 28)
        image.write(struct.pack("<I", len(replacement)))

    def grub(value):
        require(value.count(OLD_FALLBACK) == value.count(b"set timeout=1\n") == 1,
                "Unexpected original GRUB configuration")
        return value.replace(OLD_FALLBACK, NEW_FALLBACK).replace(b"set timeout=1\n", b"set timeout=3\n")

    def cmdline(value):
        require(value == b"console=ttyS0 console=tty0\n", "Unexpected original cmdline")
        return CMDLINE

    patch(86_144, 901_120, 4096, b"GRUB    CFG", grub)
    patch(67_648, 905_216, 2048, b"CMDLINE TXT", cmdline)


def build(haos_path, donor_path, output):
    require(not output.exists() and not output.is_symlink(), "Output already exists")
    with haos_path.open("rb") as haos, donor_path.open("rb") as donor:
        require(digest(haos) == HAOS_SHA, "Unrecognized HAOS archive SHA-256")
        require(digest(donor) == DONOR_SHA, "Unrecognized Orange Pi donor SHA-256")
        donor.seek(SPL)
        boot = donor.read(BOOT_SIZE)
        require(boot[4:12] == b"eGON.BT0", "Missing SPL signature")
        haos.seek(0)
        with lzma.LZMAFile(haos) as source, tempfile.NamedTemporaryFile(
            mode="w+b", dir=output.parent, suffix=".img.part"
        ) as image:
            prefix = source.read(ESP)
            primary = update_gpt(bytearray(prefix[SECTOR:2 * SECTOR]), GPT_TABLE // SECTOR)
            backup_lba = struct.unpack_from("<Q", primary, 32)[0]
            table = prefix[2 * SECTOR:34 * SECTOR]
            require(zlib.crc32(table) == struct.unpack_from("<I", primary, 88)[0], "Invalid GPT array")
            image.write(prefix[:SECTOR])
            image.write(primary)
            image.seek(SPL)
            image.write(boot)
            image.seek(GPT_TABLE)
            image.write(table)
            image.seek(ESP)
            remaining = backup_lba * SECTOR - ESP
            while remaining:
                chunk = source.read(min(remaining, 4 * 1024 * 1024))
                require(chunk, "Truncated HAOS image")
                image.write(chunk)
                remaining -= len(chunk)
            image.write(update_gpt(bytearray(source.read(SECTOR))))
            require(not source.read(1), "Unexpected data after backup GPT")
            patch_esp(image)
            image.flush()
            require(digest(image) == IMAGE_SHA, "Result does not match the tested v1.0.0 image")
            os.link(image.name, output)  # Publish only a verified file; never overwrite.


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("haos", type=Path, help="Official HAOS 18.4 generic-aarch64 .img.xz")
    parser.add_argument("donor", type=Path, help="Orange Pi Zero 3 Ubuntu Noble 1.0.6 .img")
    parser.add_argument("output", type=Path, help="New output .img in an existing directory")
    args = parser.parse_args()
    try:
        build(args.haos, args.donor, args.output)
    except (OSError, ValueError, lzma.LZMAError) as error:
        parser.exit(1, f"error: {error}\n")
    print(f"{args.output}\nSHA-256: {IMAGE_SHA}")


if __name__ == "__main__":
    main()
