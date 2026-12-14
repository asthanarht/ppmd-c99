"""Acquire only preregistered works; never inspect compression outcomes."""
import datetime
import hashlib
import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

from benchmark_contexts import save, save_json

ROOT = Path(__file__).parent
OUT = ROOT/"prose-benchmark"
START = re.compile(rb"(?mi)^[^\r\n]*\*{3}\s*START OF (?:THE|THIS) PROJECT GUTENBERG[^\r\n]*\r?\n")
END = re.compile(rb"(?mi)^[^\r\n]*\*{3}\s*END OF (?:THE|THIS) PROJECT GUTENBERG[^\r\n]*")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def protocol():
    raw = (OUT/"preregistered-protocol.json").read_bytes()
    registration = json.loads((OUT/"preregistration.json").read_text())
    if digest(raw) != registration["protocol_sha256"]:
        raise ValueError("preregistered protocol changed")
    p = json.loads(raw)
    if digest((ROOT/"context_v1.py").read_bytes()) != p["frozen_model"]["sha256"]:
        raise ValueError("frozen Python model changed")
    return p


def sample(raw, gutenberg, p):
    raw.decode("utf-8")
    if gutenberg:
        start = START.search(raw)
        if not start:
            raise ValueError("missing Gutenberg START marker")
        end = END.search(raw, start.end())
        if not end:
            raise ValueError("missing Gutenberg END marker")
        body_start, body_end = start.end(), end.start()
    else:
        body_start, body_end = 0, len(raw)
    body = raw[body_start:body_end]
    if len(body) < p["minimum_body_bytes"]:
        raise ValueError("body shorter than preregistered minimum")
    begin = max(0, (len(body)-p["target_sample_bytes"])//2)
    while begin < len(body) and body[begin] & 0xC0 == 0x80:
        begin += 1
    end = min(begin+p["target_sample_bytes"], len(body))
    while end < len(body) and body[end] & 0xC0 == 0x80:
        end -= 1
    selected = body[begin:end]
    selected.decode("utf-8")
    return selected, {"body_start": body_start, "body_end": body_end,
                      "sample_start_in_body": begin, "sample_end_in_body": end,
                      "body_bytes": len(body)}


def main():
    p = protocol()
    manifest, failures = [], []
    for row in p["documents"]:
        raw_path = OUT/"sources"/(row["id"]+".txt")
        meta_path = OUT/"sources"/(row["id"]+".json")
        if raw_path.exists() and meta_path.exists():
            raw, meta = raw_path.read_bytes(), json.loads(meta_path.read_text())
            if digest(raw) != meta["sha256"]:
                raise ValueError("retained source changed")
        else:
            errors, raw, meta = [], None, None
            kind = "gutenberg" if "pg" in row else "rfc"
            for template in p["source_url_rules"][kind]:
                url = template.format(**row)
                for attempt in range(3):
                    try:
                        request = urllib.request.Request(
                            url, headers={"User-Agent": "FrozenProseBenchmark/1.0"})
                        with urllib.request.urlopen(request, timeout=60) as response:
                            candidate = response.read()
                            resolved = response.url
                        sample(candidate, "pg" in row, p)
                    except (urllib.error.URLError, TimeoutError, ValueError) as error:
                        errors.append({"url": url, "attempt": attempt+1, "error": str(error)})
                        time.sleep(attempt+1)
                        continue
                    raw = candidate
                    meta = {"requested_url": url, "resolved_url": resolved,
                            "retrieved_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                            "sha256": digest(raw), "bytes": len(raw), "earlier_failures": errors}
                    break
                if raw is not None:
                    break
            if raw is None:
                failures.append({"id": row["id"], "attempts": errors})
                print(row["id"]+" ACQUISITION FAILED", flush=True)
                continue
            save(raw_path, raw)
            save_json(meta_path, meta)
        selected, offsets = sample(raw, "pg" in row, p)
        path = OUT/"corpus"/(row["id"]+".txt")
        save(path, selected)
        manifest.append({**row, **offsets, "file": path.name, "bytes": path.stat().st_size,
                         "sha256": digest(selected), "source_sha256": meta["sha256"],
                         "source_url": meta["requested_url"]})
        print(f"{row['id']} {row['language']} {len(selected)} bytes", flush=True)
        time.sleep(0.2)
    if failures:
        save_json(OUT/"acquisition-failures.json", failures)
        raise RuntimeError("preregistered corpus incomplete; no confirmatory benchmark permitted")
    if len(manifest) != p["planned_documents"]:
        raise AssertionError("document count differs")
    save_json(OUT/"corpus-manifest.json", manifest)
    save_json(OUT/"corpus-freeze.json", {
        "frozen_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "manifest_sha256": digest((OUT/"corpus-manifest.json").read_bytes()),
        "documents": len(manifest), "bytes": sum(r["bytes"] for r in manifest)})
    print("All corpus hashes frozen before compression measurement.")


if __name__ == "__main__":
    main()
