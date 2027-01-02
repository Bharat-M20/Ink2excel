"""Check 16 KiB ELF load segment alignment in the release APK or app bundle."""
import re
from pathlib import Path
from struct import unpack_from
import sys
from zipfile import ZipFile


def check_elf(name, data):
    if data[:6] != b"\x7fELF\x02\x01":
        raise ValueError(f"Expected 64-bit little-endian ELF in {name}")
    table = unpack_from("<Q", data, 32)[0]
    size, count = unpack_from("<HH", data, 54)
    loads = 0
    for i in range(count):
        pos = table + size * i
        if unpack_from("<I", data, pos)[0] != 1:  # PT_LOAD
            continue
        loads += 1
        offset, address = unpack_from("<QQ", data, pos + 8)
        alignment = unpack_from("<Q", data, pos + 48)[0]
        if alignment < 16384 or (address - offset) % 16384:
            raise ValueError(f"Check 16 KiB alignment in {name}, segment {i}")
    if not loads:
        raise ValueError(f"Missing load segments in {name}")


def verify(path):
    with ZipFile(path) as archive:
        libraries = [n for n in archive.namelist()
                     if re.search(r"(^|/)lib/(arm64-v8a|x86_64)/[^/]+\.so$", n)]
        if not any("/arm64-v8a/" in n for n in libraries):
            raise ValueError(f"Missing ARM64 libraries in {path}")
        for name in libraries:
            check_elf(name, archive.read(name))
        print(f"{path.name} passed 16 KiB ELF checks for {len(libraries)} libraries")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("Provide one or more APK or AAB paths")
    for artifact in sys.argv[1:]:
        verify(Path(artifact))
