# v1-framed: streaming, parallel CTX1

The CLI no longer has a 1 MiB **file** limit. It streams bounded independent
blocks through a persistent worker pool. The unchanged legacy block codec still
limits an individual block to 1 MiB. Default blocks are 128 KiB.

## Run on Windows

Extract the kit, then run in its directory:

```powershell
.\framed-benchmark\bin\ctx1f.exe encode --threads 12 book.txt book.ctx1f
.\framed-benchmark\bin\ctx1f.exe decode --threads 12 book.ctx1f restored.txt
.\framed-benchmark\bin\ctx1f.exe encode --threads 4 --chunk-kib 256 book.txt book-256.ctx1f
```

`ctx1f.exe` is native ARM64; `ctx1f.x64.exe` is the separately verified x64 build.
Neither requires Python, an external codec library, or the compiler at runtime.
Output paths must not exist. Omit `--threads` to use the online CPU count capped
at 16. Explicit thread counts are 1..64. Only encoding accepts `--chunk-kib`;
decoding reads that value from the archive. `compress`/`decompress` are aliases.

The new header starts `CTX1 01 00 20 00`, unlike legacy `CTX1 04 00 00 00`.
It intentionally does not masquerade as an old single-block archive. Use the
original `ctx1` decoder for old archives. UTF-8 bytes can cross frame boundaries;
the complete original file is recovered exactly, without normalization.

See `framed_spec.md` for exact offsets, lengths, checksums, footer, ordering,
failure behavior, memory bounds, and portable C99/pthreads build instructions.
Windows ARM64/x64 are runtime-tested; the pthreads path is cross-compiled only.
This is not a security certification or a crash-atomic archival tool. CRC32 is
not authentication. There is no random-access index or solid inter-frame model.

## Evidence and retained stages

All stages and raw results remain in the workspace; nothing is summarized away:

| Path | Contents |
|---|---|
| `framed-benchmark\tmp\stages.jsonl` | Append-only timestamped stage/trial history |
| `framed-benchmark\tmp\*.log` | Acquisition, test attempts, sanitizer and benchmark logs |
| `framed-benchmark\measurement-freeze.json` | Source/binary hashes, settings and measurement policy |
| `framed-benchmark\corpus-plan.json` | Declared full-book selection and preprocessing |
| `framed-benchmark\corpus-members.json` | Every member, source URL, body offsets and hashes |
| `framed-benchmark\corpus-manifest.json` | Six scale-test inputs |
| `framed-benchmark\trials\*.json` | Every timed command, wall time, process peak RAM and round-trip hash |
| `framed-benchmark\results\*.json` | Per-input/codec grouped raw trials |
| `framed-benchmark\scoreboard.csv` and `.json` | Complete derived size/ratio/time/RAM table |
| `framed-benchmark\audit.json` | Physical archive reconciliation and inner-block identity |
| `framed-benchmark\archives\*` | Actual complete archives, including all framing overhead |
| `framed-benchmark\sources\*` | Original downloads with source licensing/provenance |
| `framed-benchmark\books\*` | Complete bodies, not sample windows |
| `framed-benchmark\corpus\*` | Five individual books and the complete multilingual concatenation |

Failed exploratory/test attempts are retained with the successful reruns.
Scratch encode/decode files are removed only after their successful results and
hashes are persisted. Baseline smoke-test files are not benchmark observations.

## What this benchmark means

This is a scale/performance study, not a new held-out significance test. The
corpus includes previously examined works, and its individual books also occur
inside the aggregate. Do not pool these overlapping inputs for a new p-value.
All Gutenberg body bytes are retained. Wrapper removal excludes only the
Gutenberg header/license wrapper, not chapters or trailing book content.
The aggregate is English-dominated, not language-balanced.

There are five configurations: CTX1 framed with 1 or 12 workers; official native
Brotli CLI at quality 11; and official native Zstd 1.5.7 library at level 19 with
checksum enabled and 1 or 12 requested encoder workers. Zstd decoding remains
single-threaded. On small inputs Zstd may use only one job even when 12 workers
are requested.

The Zstd native file driver exists to avoid emulated x64 timing on this ARM64
host. Its single-worker bytes were checked against the official `zstd -19` CLI.
**Its RAM includes whole-input/output buffers and is not the memory footprint
of the official streaming Zstd CLI.** The driver is a benchmark adapter for
trusted inputs, not part of the zero-dependency CTX1 implementation.

Three fresh native processes are timed per direction/configuration/input.
Report median end-to-end wall throughput, including startup, allocation, file
I/O, checksums and thread shutdown; correctness hashing is outside timing.
Peak RAM is the maximum of the three native process lifetime peak working sets,
read from Windows after exit while the process handle is still open. It excludes
the Python orchestrator. There is no cache flush, affinity or clock control on
this shared machine. Raw trial variability is retained.

`MB` means 1,000,000 bytes. Ratio means original bytes divided by complete
archive bytes. The CSV's `bpc` field is bits per **input byte**, not bits per
Unicode character. Do not compare these end-to-end rates directly with the
earlier in-memory ctypes timings.

## Reproduce

Extract the optional corpus and archive evidence bundles into the same directory
as the code kit. They preserve original relative paths. No third-party baseline
binary distributions or compiler distribution are included.

With the previously used native ARM64 Brotli executable and DLLs on PATH:

```powershell
$env:PYTHONDONTWRITEBYTECODE = '1'
python -m unittest -v test_framed
python benchmark_framed.py --freeze-only
python audit_framed.py
```

The frozen manifest deliberately rejects changed source/baseline binary hashes.
Existing measurements are reused, never silently replaced. To conduct a new
measurement campaign on another machine/toolchain, use a separate copy of the
code and corpus, with a new `framed-benchmark` result directory; preserve the
published freeze and measurements. CPU architectures must all match the
measurement policy; this supplied performance harness is Windows ARM64-specific.
The codec itself is not restricted to that measurement harness.

`prepare_framed_corpus.py` can rebuild the corpus from retained downloads; it
needs the earlier source manifest supplied with the evidence. It does not choose
new books according to their compression ratios.

Source texts retain their own provenance/licensing terms. Project Gutenberg
availability is not a declaration of worldwide public-domain status.
