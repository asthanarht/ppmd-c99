"""Full bodies only; selection is independent of compression outcomes."""
import datetime
import hashlib
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).parent
OUT = ROOT / "framed-benchmark"
NEW_IDS = [100, 2600, 1184, 135, 3600, 1399, 1727, 4300, 2554, 10, 25717, 28054]
START = re.compile(rb"(?mi)^[^\r\n]*\*{3}\s*START OF (?:THE|THIS) PROJECT GUTENBERG[^\r\n]*\r?\n")
END = re.compile(rb"(?mi)^[^\r\n]*\*{3}\s*END OF (?:THE|THIS) PROJECT GUTENBERG[^\r\n]*")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() != data:
            raise ValueError(f"refusing to alter retained evidence: {path}")
    else:
        path.write_bytes(data)


def save_json(path, data):
    save(path, (json.dumps(data, indent=2, ensure_ascii=True) + "\n").encode())


def stage(name, status, **details):
    destination = OUT / "tmp" / "stages.jsonl"
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                            "stage": name, "status": status, **details}) + "\n")


def body(raw):
    raw.decode("utf-8-sig")
    start = START.search(raw)
    end = END.search(raw, start.end()) if start else None
    if not start or not end:
        raise ValueError("Gutenberg wrapper markers not found")
    result = raw[start.end():end.start()]
    result.decode("utf-8")
    return result, start.end(), end.start()


def acquire(pg):
    target = OUT / "sources" / f"pg{pg}.txt"
    metadata = target.with_suffix(".json")
    if target.exists() and metadata.exists():
        raw = target.read_bytes()
        meta = json.loads(metadata.read_text())
        if digest(raw) != meta["sha256"]:
            raise ValueError("source changed")
        return raw, meta
    errors = []
    for url in (f"https://www.gutenberg.org/ebooks/{pg}.txt.utf-8",
                f"https://www.gutenberg.org/cache/epub/{pg}/pg{pg}.txt"):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "FramedTextScaleBenchmark/1.0"})
            with urllib.request.urlopen(req, timeout=90) as response:
                raw, resolved = response.read(), response.url
            body(raw)
        except (urllib.error.URLError, TimeoutError, ValueError) as error:
            errors.append({"url": url, "error": str(error)})
            continue
        meta = {"requested_url": url, "resolved_url": resolved, "sha256": digest(raw),
                "bytes": len(raw), "earlier_errors": errors,
                "retrieved_utc": datetime.datetime.now(datetime.timezone.utc).isoformat()}
        save(target, raw)
        save_json(metadata, meta)
        return raw, meta
    save_json(OUT / "tmp" / f"acquisition-failure-{pg}.json", errors)
    raise RuntimeError(f"could not acquire declared PG{pg}: {errors}")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    old = json.loads((ROOT / "prose-benchmark" / "corpus-manifest.json").read_text())
    old = [row for row in old if "pg" in row]
    save_json(OUT / "corpus-plan.json", {
        "old_complete_pg_ids": [r["pg"] for r in old], "new_complete_pg_ids": NEW_IDS,
        "preprocessing": "Remove Gutenberg wrapper only; retain entire body, byte order, UTF-8 and line endings.",
        "aggregate": "Concatenate each complete body exactly once, in listed order, separated by one LF.",
        "individuals": [2701, 145, 2000, 23962, 2600],
        "minimum_aggregate_bytes": 50_000_000,
        "interpretation": "Engineering scale test, not a new held-out or independent statistical study."})
    members, pieces = [], []
    for pg in [r["pg"] for r in old] + NEW_IDS:
        if pg in {r["pg"] for r in old}:
            raw = (ROOT / "prose-benchmark" / "sources" / f"pg{pg}.txt").read_bytes()
            meta = json.loads((ROOT / "prose-benchmark" / "sources" / f"pg{pg}.json").read_text())
            if digest(raw) != meta["sha256"]:
                raise ValueError("previous source changed")
            save(OUT / "sources" / f"pg{pg}.txt", raw)
            save_json(OUT / "sources" / f"pg{pg}.json", meta)
        else:
            raw, meta = acquire(pg)
        text, begin, end = body(raw)
        header = raw[:begin].decode("utf-8-sig")
        title = re.search(r"(?mi)^Title:\s*(.+)", header)
        old_row = next((r for r in old if r["pg"] == pg), {})
        member = {"pg": pg, "title": title.group(1).strip() if title else old_row.get("title", f"PG{pg}"),
                  "language": old_row.get("language", "en"),
                  "bytes": len(text), "sha256": digest(text), "body_start": begin, "body_end": end,
                  "source_sha256": digest(raw), "source_url": meta["requested_url"]}
        save(OUT / "books" / f"pg{pg}.txt", text)
        members.append(member)
        pieces.append(text)
        print(f"PG{pg} {member['title']} {len(text)} bytes", flush=True)
        stage("corpus-member", "saved", **member)
        time.sleep(0.25)
    if len({r["sha256"] for r in members}) != len(members):
        raise ValueError("duplicate complete bodies")
    aggregate = b"\n".join(pieces)
    if len(aggregate) < 50_000_000:
        save_json(OUT / "tmp" / "corpus-too-small.json", {"bytes": len(aggregate), "members": members})
        raise ValueError(f"declared corpus has only {len(aggregate)} bytes")
    save_json(OUT / "corpus-members.json", members)
    rows = []
    for pg in (2701, 145, 2000, 23962, 2600):
        row = next(r for r in members if r["pg"] == pg)
        filename = f"pg{pg}.txt"
        save(OUT / "corpus" / filename, (OUT / "books" / filename).read_bytes())
        rows.append({**row, "file": filename, "kind": "complete-book"})
    save(OUT / "corpus" / "multilingual-complete.txt", aggregate)
    rows.append({"file": "multilingual-complete.txt", "title": "32 complete works, eight languages",
                 "kind": "complete-work-concatenation", "bytes": len(aggregate), "sha256": digest(aggregate),
                 "members": [r["pg"] for r in members], "separator": "one LF", "duplicates": False})
    save_json(OUT / "corpus-manifest.json", rows)
    stage("corpus", "done", bytes=len(aggregate), works=len(members))
    print(f"Complete multilingual corpus: {len(aggregate)} bytes", flush=True)


if __name__ == "__main__":
    main()
