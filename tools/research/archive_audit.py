"""可复现的 999 Xbox 归档格式分析脚本。

原脚本在本地 ``local-data/research-999-xbox-1.1.0.0/`` 中运行；提交到仓库的是
同一份工具代码，输入输出路径由命令行参数指定，便于复核归档结构、索引与文本记录。
需要本地持有对应版本的 ``ze1_data.bin``，脚本不会写入原件。
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path
from struct import Struct, unpack_from

HEADER = Struct("<4sIIQQ")
ENTRY = Struct("<QIIIIII")
TALK = re.compile(rb"(?<![A-Za-z0-9_])([A-Za-z_][A-Za-z0-9_]{2,79})\x00Talk\x00([^\x00]*)\x00([^\x00]*)\x00")
MARKERS = re.compile(rb"\x00([A-Za-z][A-Za-z_0-9]{2,30})\x00")
CANDIDATE = re.compile(r"choi|select|branch|jump|font|glyph|label|option", re.I)
KNOWN = (b"SIR0", b"SIR1", b"OggS", b"RIFF", b"DDS ", b"GNF ", b"\x89PNG", b"LOOP", b"DXBC")
XOR_TABLES = tuple(bytes(i ^ key for i in range(256)) for key in range(256))


def decode(data, key, relative_offset=0):
    key_bytes = key.to_bytes(4, "little")
    decoded = bytearray(len(data))
    for lane, key_byte in enumerate(key_bytes):
        delta = (relative_offset + lane) % 256
        for i in range(64):
            start = lane + 4 * i
            decoded[start::256] = data[start::256].translate(XOR_TABLES[key_byte ^ ((delta + 4 * i) % 256)])
    return bytes(decoded)


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(4 * 1024**2), b""):
            digest.update(block)
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    with args.archive.open("rb") as stream:
        size = args.archive.stat().st_size
        raw = stream.read(28)
        key = int.from_bytes(raw[:4], "little") ^ int.from_bytes(b"bin.", "little") ^ 0x03020100
        signature, unknown1, index_start, payload_base, field4 = HEADER.unpack_from(decode(raw, key))
        assert signature == b"bin." and 28 <= index_start < payload_base <= size
        assert payload_base - index_start <= 8 * 1024**2
        stream.seek(index_start)
        index = decode(stream.read(payload_base - index_start), key, index_start)
        table_start, count = unpack_from("<II", index)
        assert 8 <= table_start <= len(index) and 0 < count <= (len(index) - table_start) // ENTRY.size
        entries = list(ENTRY.iter_unpack(index[table_start : table_start + count * ENTRY.size]))
        assert all(offset + stored_size <= size - payload_base for offset, _, stored_size, *_ in entries)
        spans = sorted((offset, offset + stored_size) for offset, _, stored_size, *_ in entries if stored_size)
        overlaps = sum(a[1] > b[0] for a, b in zip(spans, spans[1:]))
        assert not overlaps and len({entry[4] for entry in entries}) == count

        signatures = Counter()
        text_stats = Counter()
        markers = Counter()
        encoding_errors = 0
        with (args.output / "archive.tsv").open("w", encoding="utf-8", newline="") as manifest, (
            args.output / "dialogue.tsv"
        ).open("w", encoding="utf-8", newline="") as texts, (
            args.output / "resource-references.tsv"
        ).open("w", encoding="utf-8", newline="") as refs:
            archive_rows = csv.writer(manifest, delimiter="\t")
            dialogue_rows = csv.writer(texts, delimiter="\t")
            ref_rows = csv.writer(refs, delimiter="\t")
            archive_rows.writerow(("id", "archive_offset", "stored_size", "key", "field16", "flags", "field28", "header_hex"))
            dialogue_rows.writerow(("entry_id", "byte_offset", "message_id", "speaker", "text"))
            ref_rows.writerow(("entry_id", "byte_offset", "token"))
            for offset, entry_key, stored_size, field16, entry_id, flags, field28 in entries:
                stream.seek(payload_base + offset)
                first = decode(stream.read(min(12, stored_size)), entry_key)
                archive_rows.writerow((entry_id, payload_base + offset, stored_size, f"{entry_key:08x}", field16, f"{flags:x}", field28, first.hex()))
                magic = first[:4]
                if magic in KNOWN:
                    signatures[magic.decode("ascii", "backslashreplace")] += 1
                if first[4:8] == b"ftyp":
                    signatures["MP4 (ftyp)"] += 1
                if magic not in (b"SIR0", b"SIR1") or stored_size > 8 * 1024**2:
                    continue
                stream.seek(payload_base + offset)
                decoded = decode(stream.read(stored_size), entry_key)
                for match in TALK.finditer(decoded):
                    message, speaker, line = match.groups()
                    if not line:
                        continue
                    text_stats[magic.decode("ascii")] += 1
                    try:
                        line_text = line.decode("cp932")
                    except UnicodeDecodeError:
                        encoding_errors += 1
                        continue
                    dialogue_rows.writerow((entry_id, match.start(3), message.decode("ascii"), speaker.decode("cp932", "replace"), line_text))
                for match in MARKERS.finditer(decoded):
                    token = match.group(1).decode("ascii")
                    if CANDIDATE.search(token):
                        markers[token] += 1
                        ref_rows.writerow((entry_id, match.start(1), token))

    result = {
        "input": str(args.archive.resolve()),
        "sha256": sha256(args.archive),
        "python": sys.version.split()[0],
        "bytes": size,
        "archive_signature": signature.decode("ascii"),
        "public_999_parameter_header": decode(raw[:4], 0xFABACEDA).hex(),
        "header_fields": [unknown1, index_start, payload_base, field4],
        "index_table_relative_offset": table_start,
        "entries": count,
        "nonzero_field16": sum(entry[3] != 0 for entry in entries),
        "overlaps": overlaps,
        "signatures": dict(signatures),
        "nonempty_talk_records": dict(text_stats),
        "cp932_text_errors": encoding_errors,
        "reference_candidates": sum(markers.values()),
    }
    (args.output / "summary.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
