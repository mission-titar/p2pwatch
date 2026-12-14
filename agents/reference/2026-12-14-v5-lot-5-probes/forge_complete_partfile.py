"""Forges a complete partfile from a real one's .part.met: its gap tags removed, the .part filled.

Usage: forge_complete_partfile.py <gapped.part.met> <content file> <output directory>
"""
import pathlib, struct, sys

met = bytearray(pathlib.Path(sys.argv[1]).read_bytes())
gap_start = bytes([0x03, 0x02, 0x00, 0x09, 0x30])  # uint32 tag, 2-byte name "\x09" "0": FT_GAPSTART
gap_end = bytes([0x03, 0x02, 0x00, 0x0A, 0x30])  # FT_GAPEND
assert met.count(gap_start) == 1 and met.count(gap_end) == 1, "one gap expected"
for marker in (gap_start, gap_end):
    i = met.index(marker)
    del met[i : i + 9]
tag_count_at = 1 + 4 + 16 + 2  # version, date, file hash, part hash count (0 for one part)
(count,) = struct.unpack_from("<I", met, tag_count_at)
struct.pack_into("<I", met, tag_count_at, count - 2)
temp = pathlib.Path(sys.argv[3]) / "temp"
temp.mkdir(parents=True, exist_ok=True)
(temp / "001.part.met").write_bytes(bytes(met))
(temp / "001.part").write_bytes(pathlib.Path(sys.argv[2]).read_bytes())
