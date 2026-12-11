from collections import Counter, defaultdict
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import struct

ROOT = Path(os.environ.get("ZE_RESEARCH_DIR", Path(__file__).parent))
decode = runpy.run_path(str(ROOT / "archive_audit.py"))["decode"]
BLOCK_SIZE = 131072
STEAM_KEY = 0xFABACEDA
ROW = struct.Struct("<QIIIIII")
TALK = re.compile(rb"(?<![A-Za-z0-9_])([A-Za-z_][A-Za-z0-9_]{2,79})\x00Talk\x00([^\x00]*)\x00([^\x00]*)\x00")


class Blocks:
    def __init__(self, group):
        self.data = {int(path.stem): path.read_bytes() for path in (ROOT / "steam-files" / group).glob("*.patch")}
        magic, _, self.index, self.payload, duplicate = struct.unpack_from("<4sIIQQ", decode(self.data[0][:32], STEAM_KEY))
        assert magic == b"bin." and self.payload == duplicate
        relative, self.count = struct.unpack("<II", decode(self.read(self.index, 8), STEAM_KEY, self.index))
        self.table = self.index + relative

    def read(self, offset, size):
        parts = []
        while size:
            block, start = divmod(offset, BLOCK_SIZE)
            span = min(size, BLOCK_SIZE - start)
            chunk = self.data.get(block * BLOCK_SIZE, b"")
            if start + span > len(chunk):
                return None
            parts.append(chunk[start:start + span])
            offset += span
            size -= span
        return b"".join(parts)

    def rows(self):
        for ordinal in range(self.count):
            offset = self.table + ordinal * ROW.size
            raw = self.read(offset, ROW.size)
            if raw:
                yield ordinal, ROW.unpack(decode(raw, STEAM_KEY, offset))


old, new = Blocks("p_o"), Blocks("p_n")
assert (old.index, old.payload, old.table, old.count) == (new.index, new.payload, new.table, new.count)
old_rows = dict(old.rows())
new_rows = dict(new.rows())
assert old_rows.keys() == new_rows.keys()
with (ROOT / "archive.tsv").open(encoding="utf-8", newline="") as file:
    xbox = {int(row["key"], 16): row for row in csv.DictReader(file, delimiter="\t")}
with (ROOT / "dialogue.tsv").open(encoding="utf-8", newline="") as file:
    xbox_talk = defaultdict(list)
    for record in csv.DictReader(file, delimiter="\t"):
        xbox_talk[record["entry_id"], record["message_id"]].append(record["text"])

print("Steam archive index", old.index, old.payload, old.count, "available rows", len(new_rows))
print("Same resource key and IDs on Xbox among available rows", sum(row[1] in xbox for row in old_rows.values()), sum(row[1] in xbox and int(xbox[row[1]]["id"]) == row[4] for row in old_rows.values()))
print("Xbox directly matches original patch blocks:", end=" ")
with open(json.loads((ROOT / "summary.json").read_text(encoding="utf-8"))["input"], "rb") as game:
    matches = 0
    for pos, block in old.data.items():
        if block:
            game.seek(pos)
            matches += game.read(len(block)) == block
print(matches, "/", sum(bool(block) for block in old.data.values()))
old_by_key = {row[1]: row for row in old_rows.values()}
changed = [(ordinal, row) for ordinal, row in new_rows.items() if row != old_rows[ordinal]]
print("Changed index rows:", len(changed), "key differs:", sum(row[1] != old_rows[i][1] for i,row in changed))
print("Equal-size physical blocks changed:", sum(len(old.data[i]) == len(d) and old.data[i] != d for i,d in new.data.items()))
print("New-only nonempty physical blocks:", sum(bool(d) and not old.data[i] for i,d in new.data.items()))

stats = Counter()
xbox_alignment = Counter()
original_alignment = Counter()
cn_unique = set()
samples = []
with (ROOT / "steam-dialogue.tsv").open("w", encoding="utf-8", newline="") as file, (
    ROOT / "steam-changed-resources.tsv"
).open("w", encoding="utf-8", newline="") as manifest:
    output = csv.writer(file, delimiter="\t")
    output.writerow(("key", "steam_id", "xbox_id", "message_id", "translated_hex", "old_steam_text_exact_matches", "xbox_candidate_count"))
    resource_rows = csv.writer(manifest, delimiter="\t")
    resource_rows.writerow(("key", "steam_id", "xbox_id", "signature", "bytes", "sha256"))
    for ordinal, row in new_rows.items():
        offset, key, size, field16, entry_id, flags, field28 = row
        previous = old_by_key.get(key)
        previous_offset, previous_size = (previous[0], previous[2]) if previous else (0, 0)
        if not size or size > 32 * 1024**2:
            continue
        patch = new.read(new.payload + offset, size)
        if patch is None:
            if row != old_rows[ordinal]:
                stats["changed row with incomplete payload"] += 1
            continue
        prev = old.read(old.payload + previous_offset, previous_size) if previous else None
        if patch == prev:
            continue
        data = decode(patch, key)
        target = xbox.get(key, {})
        expected_xbox = target.get("entry_id", target.get("id",""))
        spec = data[:4].hex()
        stats["potential changed " + spec] += 1
        resource_rows.writerow((f"{key:08x}", entry_id, expected_xbox, spec, size, hashlib.sha256(data).hexdigest()))
        if len(samples)<40 or data.startswith((b"SIR0",b"SIR1")):
            samples.append((entry_id, expected_xbox, spec, size))
        if data.startswith(b"DDS ") and len(data) >= 128:
            height, width = struct.unpack_from("<II", data, 12)
            stats[f"DDS dimensions {width}x{height}"] += 1
        if data.startswith(b"SIR0"):
            stats[f"SIR0 size {len(data)}"] += 1
        if not data.startswith(b"SIR1"):
            continue
        old_messages = defaultdict(set)
        if prev is not None:
            for msg, _, text in TALK.findall(decode(prev, key)):
                try:
                    old_messages[msg].add(text.decode("cp932"))
                except UnicodeDecodeError:
                    pass
        for msg, _, text in TALK.findall(data):
            msgid = msg.decode("ascii")
            if not text:
                continue
            stats["nonempty patched Talk"] += 1
            if text.isascii():
                continue
            stats["patched Talk with non-ASCII"] += 1
            try:
                chinese = text.decode("gbk")
            except UnicodeDecodeError:
                stats["GBK errors"] += 1
                continue
            if not re.search(r"[\u4e00-\u9fff]", chinese):
                stats["GBK without Han"] += 1
            candidates = xbox_talk.get((expected_xbox,msgid),[])
            old_exact = old_messages[msg].intersection(candidates)
            if candidates:
                xbox_alignment["same path key and message ID"] += 1
            if old_exact:
                original_alignment["exact old Steam and Xbox text matches"] += 1
            if candidates:
                cn_unique.add((key,msg))
            output.writerow((f"{key:08x}", entry_id, expected_xbox, msgid, text.hex(), len(old_exact), len(candidates)))
print("Resource stats:", stats.most_common(30))
print("Dialogue matches:",xbox_alignment,original_alignment,"unique aligned key and id",len(cn_unique))
print("Samples (IDs, formats, sizes):",samples[:20])

