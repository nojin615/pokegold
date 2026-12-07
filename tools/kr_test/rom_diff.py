"""Byte ranges that differ between two ROMs of the same size (bank:offset length) — to check a new build differs from the
served one only where the patch log says. Usage: python -X utf8 tools/kr_test/rom_diff.py <old> <new>"""
import sys

a, b = (open(p, "rb").read() for p in sys.argv[1:3])
assert len(a) == len(b), "size differs"
i, total = 0, 0
while i < len(a):
    if a[i] != b[i]:
        j = i
        while j < len(a) and (a[j] != b[j] or a[j + 1:j + 8] != b[j + 1:j + 8]):
            j += 1
        print(f"{i // 0x4000:02x}:{i:06x} {j - i}")
        total += j - i
        i = j
    i += 1
print("total", total)
