"""Re-encode the Xbox 999 archive to a separate, byte-for-byte verified file."""
import csv
import hashlib
import json
import os
from pathlib import Path
import runpy
import struct

ROOT = Path(os.environ.get("ZE_RESEARCH_DIR", Path(__file__).parent))
decode = runpy.run_path(str(ROOT / "archive_audit.py"))["decode"]
summary = json.loads((ROOT / "summary.json").read_text(encoding="utf-8"))
original = Path(summary["input"])
target = ROOT / "roundtrip" / "ze1_data.bin"
target.parent.mkdir(exist_ok=True)
partial = target.with_suffix(".partial")
BLOCK = 1024 * 1024

def transform(data, key, offset):
    key_bytes = key.to_bytes(4, "little")
    pattern = bytes(key_bytes[index % 4] ^ ((offset + index) & 255) for index in range(256))
    mask = (pattern * ((len(data) + 255) // 256))[:len(data)]
    return (int.from_bytes(data, "little") ^ int.from_bytes(mask, "little")).to_bytes(len(data), "little")

def transfer(source, output, span, source_hash, output_hash, key=None, start=0):
    position = 0
    while position < span:
        count = min(BLOCK, span - position)
        data = source.read(count)
        if len(data) != count:
            raise ValueError("Unexpected end of source")
        source_hash.update(data)
        if key is not None:
            data = transform(transform(data, key, start + position), key, start + position)
        output.write(data)
        output_hash.update(data)
        position += count

with (ROOT / "archive.tsv").open(encoding="utf-8", newline="") as file:
    rows = sorted([(int(r["archive_offset"]), int(r["stored_size"]), int(r["key"],16)) for r in csv.DictReader(file, delimiter="\t")], key=lambda r: r[0])
original_hash, result_hash = hashlib.sha256(), hashlib.sha256()
_, index, payload_start, _ = summary["header_fields"]
assert not target.exists() and not partial.exists()
assert original.stat().st_size == summary["bytes"]
try:
    with original.open("rb") as source, partial.open("xb") as output:
        first = source.read(32)
        key = int.from_bytes(first[:4], "little") ^ int.from_bytes(b"bin.", "little") ^ 0x03020100
        decoded = decode(first, key)
        encoded = transform(decoded, key, 0)
        original_hash.update(first)
        result_hash.update(encoded)
        output.write(encoded)
        transfer(source, output, index-32, original_hash, result_hash)
        transfer(source, output, payload_start-index, original_hash, result_hash, key, index)
        pos = payload_start
        for offset, span, entry_key in rows:
            if not span:
                continue
            if offset < pos:
                raise ValueError("Overlapping resources")
            transfer(source, output, offset-pos, original_hash, result_hash)
            transfer(source, output, span, original_hash, result_hash, entry_key)
            pos = offset + span
        transfer(source, output, summary["bytes"]-pos, original_hash, result_hash)
    with partial.open("rb") as file:
        disk_hash = hashlib.sha256()
        for data in iter(lambda: file.read(BLOCK), b""):
            disk_hash.update(data)
    assert original_hash.hexdigest() == result_hash.hexdigest() == disk_hash.hexdigest() == summary["sha256"]
    partial.rename(target)
except BaseException:
    partial.unlink(missing_ok=True)
    raise

result = {"entries":len(rows),"bytes":target.stat().st_size,"source_sha256":original_hash.hexdigest(),"output_sha256":disk_hash.hexdigest(),"byte_identical":True}
(target.parent / "roundtrip.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
print(result)

