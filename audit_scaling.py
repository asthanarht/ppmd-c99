"""Verify physical archives, counter accounting and the reported crossover grid."""
import binascii
import json
import re
import statistics
import struct

from benchmark_scaling import ROOT, OUT, CORPUS, CORPUS_SHA, CONFIGS, REPEATS, stage
from benchmark_framed import sha
from native_context import NativeContext
from native_v1 import NativeV1
from prepare_framed_corpus import save_json


def main():
    frozen = json.loads((OUT / "freeze.json").read_text())
    for name, digest in frozen["source_sha256"].items():
        assert sha(ROOT / name) == digest
    for name, digest in frozen["binary_sha256"].items():
        assert sha(OUT / "bin" / name) == digest
    assert sha(CORPUS) == CORPUS_SHA
    source = CORPUS.read_bytes()
    rows = json.loads((OUT / "scoreboard.json").read_text())
    assert len(rows) == len(CONFIGS)
    native = NativeContext(OUT / "bin" / "scaling-core.dll")
    original = NativeV1()
    checks = []
    for config in CONFIGS:
        name = config["name"]
        row = next(r for r in rows if r["name"] == name)
        path = OUT / "archives" / (name + ".bin")
        blob = path.read_bytes()
        assert len(blob) == row["archive_bytes"] and sha(path) == row["archive_sha256"]
        trials = [json.loads((OUT / "trials" / f"{name}.{i}.json").read_text()) for i in range(REPEATS)]
        for trial in trials:
            assert trial["archive_bytes"] == len(blob) and trial["archive_sha256"] == sha(path)
            assert trial["restored_sha256"] == CORPUS_SHA
            assert trial["capacity_resets"] == row["capacity_resets"]
            assert all(int(re.search(r"capacity_resets=(\d+)", trial[d]["stderr"]).group(1)) ==
                       row["capacity_resets"] for d in ("encode", "decode"))
        for direction in ("encode", "decode"):
            rate = len(source) / statistics.median(t[direction]["wall_seconds"] for t in trials) / 1e6
            peak = max(t[direction]["peak_working_set_bytes"] for t in trials) / 1e6
            assert row[direction + "_MB_s"] == rate
            assert row[direction + "_peak_MB"] == peak
        if config["kib"]:
            assert blob[:8] == b"CTX1\x02\x00\x20\x00"
            assert struct.unpack_from("<I", blob, 8)[0] == config["kib"] * 1024
            assert struct.unpack_from("<I", blob, 28)[0] == binascii.crc32(blob[:28])
            count, position, plain_position, total_payload = 0, 32, 0, 0
            payloads = []
            while blob[position:position + 4] == b"FRM1":
                h = blob[position:position + 32]
                assert struct.unpack_from("<I", h, 28)[0] == binascii.crc32(h[:28])
                compressed, plain, crc, ordinal, reserved = struct.unpack_from("<IIIQI", h, 4)
                assert ordinal == count and reserved == 0
                assert plain == min(config["kib"] * 1024, len(source) - plain_position)
                data = source[plain_position:plain_position + plain]
                payload = blob[position + 32:position + 32 + compressed]
                assert len(payload) == compressed and binascii.crc32(payload) == crc
                assert payload[:8] == b"CTX1\x04\x00\x00\x00"
                assert struct.unpack_from("<QQ", payload, 8) == (plain, plain)
                assert struct.unpack_from("<I", payload, 28)[0] == binascii.crc32(data)
                bits = struct.unpack_from("<I", payload, 24)[0]
                assert compressed == 32 + (bits + 7) // 8
                payloads.append((data, payload))
                count += 1
                total_payload += compressed
                plain_position += plain
                position += 32 + compressed
            footer = blob[position:]
            assert len(footer) == 40 and footer[:4] == b"END1"
            assert struct.unpack_from("<IQQQI", footer, 4) == (40, count, len(source), total_payload, 0)
            assert struct.unpack_from("<I", footer, 36)[0] == binascii.crc32(footer[:36])
            assert count == row["independent_models"] and plain_position == len(source)
            for index in sorted({0, count // 2, count - 1}):
                data, payload = payloads[index]
                assert (original if len(data) <= 1 << 20 else native).compress(data) == payload
            if config["kib"] == 128:
                old = (ROOT / "framed-benchmark" / "archives" / "multilingual-complete.txt.ctx1f-t1.bin").read_bytes()
                assert len(old) == len(blob) and old[32:] == blob[32:]
            checks.append({"name": name, "frames": count,
                           "framing_bytes": 72 + 32 * count,
                           "independent_block_rechecks": sorted({0, count // 2, count - 1})})
        else:
            assert blob[:8] == b"CTX1\x03\x04\x40\x00"
            assert struct.unpack_from("<I", blob, 60)[0] == binascii.crc32(blob[:60])
            n, bits, crc = struct.unpack_from("<QQI", blob, 8)
            payload, footer = blob[64:-32], blob[-32:]
            assert n == len(source) and crc == binascii.crc32(source)
            assert len(payload) == (bits + 7) // 8
            assert int.from_bytes(payload[-5:], "big") & ((1 << (32 + (-bits & 7))) - 1) == 0
            assert footer[:4] == b"END3"
            assert struct.unpack_from("<IQQI", footer, 4) == (32, n, len(payload), binascii.crc32(payload))
            assert struct.unpack_from("<I", footer, 28)[0] == binascii.crc32(footer[:28])
            checks.append({"name": name, "framing_bytes": 96, "meaningful_bits": bits})
        assert row["delta_vs_brotli_bytes"] == len(blob) - 15262990
        assert row["delta_vs_zstd_bytes"] == len(blob) - 15470843
        print(f"Audited {name}: {len(blob)} bytes; capacity resets {row['capacity_resets']}", flush=True)
    assert (OUT / "archives" / "frame-128-t1.bin").read_bytes() == (
        OUT / "archives" / "frame-128-t12.bin").read_bytes()
    parallel = [r for r in rows if r["workers"] == 12]
    crossovers = {}
    for baseline, limit in (("brotli-q11", 15262990), ("zstd-19-t1", 15470843)):
        winning = [r for r in parallel if r["archive_bytes"] < limit]
        crossovers[baseline] = min((r["kib"] for r in winning), default=None)
    audit = {"physical_archives": len(rows), "trial_pairs": len(rows) * REPEATS,
             "all_hashes_and_metrics_match": True, "checks": checks,
             "first_tested_parallel_crossover_kib": crossovers,
             "not_a_global_minimum_proof": True}
    save_json(OUT / "audit.json", audit)
    stage("audit", "done", **audit)


if __name__ == "__main__":
    main()
