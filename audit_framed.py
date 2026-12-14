"""Reconcile every physical archive and trial, and compare every inner block."""
import binascii
import json
import statistics
import struct
from pathlib import Path

import context_v1
from native_v1 import NativeV1
from benchmark_framed import VARIANTS, EXT, sha, tools
from prepare_framed_corpus import OUT, ROOT, save_json, stage


def verify_frames(blob, original, native, python_first=False):
    assert blob[:8] == b"CTX1\x01\x00\x20\x00"
    assert struct.unpack_from("<I", blob, 28)[0] == binascii.crc32(blob[:28])
    chunk = struct.unpack_from("<I", blob, 8)[0]
    offset, used, count, payload_bytes = 32, 0, 0, 0
    while blob[offset:offset + 4] == b"FRM1":
        header = blob[offset:offset + 32]
        assert struct.unpack_from("<I", header, 28)[0] == binascii.crc32(header[:28])
        compressed, plain, crc, ordinal, reserved = struct.unpack_from("<IIIQI", header, 4)
        assert ordinal == count and reserved == 0 and 1 <= plain <= chunk
        payload = blob[offset + 32:offset + 32 + compressed]
        data = original[used:used + plain]
        assert len(data) == plain and binascii.crc32(payload) == crc
        assert native.compress(data) == payload
        if python_first and count == 0:
            assert context_v1.compress(data) == payload
            assert context_v1.decompress(payload) == data
        used += plain
        payload_bytes += compressed
        count += 1
        offset += 32 + compressed
    footer = blob[offset:]
    assert len(footer) == 40 and footer[:4] == b"END1"
    assert struct.unpack_from("<IQQQI", footer, 4) == (40, count, used, payload_bytes, 0)
    assert struct.unpack_from("<I", footer, 36)[0] == binascii.crc32(footer[:36])
    assert used == len(original) and len(blob) == 72 + 32 * count + payload_bytes
    return {"frames": count, "input_bytes": used, "archive_bytes": len(blob),
            "outer_framing_bytes": 72 + 32 * count, "payload_bytes": payload_bytes}


def main():
    freeze = json.loads((OUT / "measurement-freeze.json").read_text())
    for name, digest in freeze["sha256"].items():
        assert sha(ROOT / name) == digest, name
    for name, digest in freeze["binary_sha256"].items():
        assert sha(tools()[name]) == digest, name
    manifest = json.loads((OUT / "corpus-manifest.json").read_text())
    rows = json.loads((OUT / "scoreboard.json").read_text())
    assert len(rows) == len(manifest) * len(VARIANTS)
    native = NativeV1()
    frame_audit, records = {}, 0
    for source in manifest:
        original_path = OUT / "corpus" / source["file"]
        assert sha(original_path) == source["sha256"]
        for variant in VARIANTS:
            key = source["file"] + "." + variant
            archive = OUT / "archives" / (key + EXT[variant])
            result = json.loads((OUT / "results" / (key + ".json")).read_text())
            score = next(r for r in rows if r["file"] == source["file"] and r["codec"] == variant)
            assert archive.stat().st_size == result["archive_bytes"] == score["archive_bytes"]
            assert sha(archive) == result["archive_sha256"] == score["archive_sha256"]
            assert len(result["trials"]) == freeze["repetitions"]
            for trial in result["trials"]:
                assert trial["archive_bytes"] == archive.stat().st_size
                assert trial["archive_sha256"] == sha(archive)
                assert trial["restored_sha256"] == source["sha256"]
                for direction in ("encode", "decode"):
                    assert trial[direction]["wall_seconds"] > 0
                    assert trial[direction]["peak_working_set_bytes"] > 0
                records += 1
            for direction in ("encode", "decode"):
                samples = [t[direction] for t in result["trials"]]
                rate = source["bytes"] / statistics.median(t["wall_seconds"] for t in samples) / 1e6
                peak = max(t["peak_working_set_bytes"] for t in samples) / 1e6
                assert score[direction + "_MB_s"] == rate
                assert score[direction + "_peak_MB"] == peak
        one = OUT / "archives" / (source["file"] + ".ctx1f-t1.bin")
        many = OUT / "archives" / (source["file"] + ".ctx1f-t12.bin")
        assert sha(one) == sha(many)
        frame_audit[source["file"]] = verify_frames(
            one.read_bytes(), original_path.read_bytes(), native,
            python_first=source["file"] in ("pg2701.txt", "pg23962.txt"))
        print(f"Audited {source['file']}: {frame_audit[source['file']]['frames']} exact inner blocks",
              flush=True)
    for line in (OUT / "tmp" / "stages.jsonl").read_text().splitlines():
        json.loads(line)
    audit = {"scoreboard_rows": len(rows), "trial_pairs": records,
             "all_frozen_fingerprints_match": True, "worker_count_identity": True,
             "all_native_inner_blocks_identical": True,
             "full_size_python_frame_checks": ["pg2701.txt:first", "pg23962.txt:first"],
             "frames": frame_audit}
    save_json(OUT / "audit.json", audit)
    stage("independent-audit", "done", rows=len(rows), trials=records,
          inner_blocks=sum(v["frames"] for v in frame_audit.values()))


if __name__ == "__main__":
    main()
