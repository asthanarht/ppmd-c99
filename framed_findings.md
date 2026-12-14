# v1-framed: full-file scale results

## Outcome

Implemented a streaming, bounded-memory C99 container and persistent worker pool
for both encoding and decoding. The legacy block codec is unchanged. The new
format uses `CTX1` magic with a distinct version byte, default 128 KiB chunks,
per-frame lengths, checksums, ordering, and a required checked end record.

On the **56,077,044-byte** corpus of 32 complete Gutenberg bodies in eight
languages, 12 workers achieved **16.577 MB/s encoding and 20.021 MB/s decoding**:
**5.130x / 5.590x** the corresponding single-worker framed measurements.
The 12-worker peak native working set was **157.164 MB / 151.671 MB**.
Worker count did not change archive bytes.

**The compression-ratio advantage did not survive this full-file benchmark.**
At the frozen 128 KiB setting, v1-framed produced larger archives than Brotli-11
and Zstd-19 on all five complete books and on the complete multilingual corpus.
This is a successful streaming/concurrency implementation, not evidence of
full-file compression superiority or attainment of the earlier 50-100 MB/s goal.

## 56.08 MB corpus scoreboard

Every size is the actual complete archive on disk. Ratio is original/archive.
Throughput uses uncompressed decimal MB/s; RAM uses decimal MB.

| Codec / workers | Archive bytes | Ratio | Encode MB/s | Decode MB/s | Encode peak MB | Decode peak MB |
|---|---:|---:|---:|---:|---:|---:|
| v1-framed / 1 | 16,899,379 | 3.318 | 3.231 | 3.581 | 15.938 | 15.933 |
| v1-framed / 12 | 16,899,379 | 3.318 | 16.577 | 20.021 | 157.164 | 151.671 |
| Brotli-11 / 1 | 15,262,990 | 3.674 | 0.308 | 169.891 | 224.899 | 25.260 |
| Zstd-19 / 1 | 15,470,843 | 3.625 | 0.982 | 211.685 | 163.455 | 78.451 |
| Zstd-19 / 12 encoder, 1 decoder | 15,471,310 | 3.625 | 1.700 | 213.840 | 320.295 | 78.455 |

Relative to Brotli, the framed archive is **1,636,389 bytes (10.721%) larger**.
Relative to single-worker Zstd it is **1,428,536 bytes (9.234%) larger**.
The 12-worker encoder is faster than these high-quality baselines, but its
decoder remains much slower. This is a trade-off, not a Pareto improvement.

Zstd uses an ARM64 native driver over the installed official 1.5.7 DLL, at level
19 with checksum enabled. Single-worker bytes were checked against the official
`zstd -19` CLI on Moby Dick. **Its reported RAM includes whole-file driver
buffers; it is not the memory footprint of the official streaming Zstd CLI.**
The official ARM64 Brotli 1.2.1 CLI is used directly. No x64-emulated timing
appears in this scoreboard.

## Complete-book results

| Complete input | Language | Original bytes | v1-framed bytes | Brotli-11 bytes | Zstd-19 bytes |
|---|---|---:|---:|---:|---:|
| Moby Dick | English | 1,256,503 | 417,204 | 407,337 | 416,398 |
| Middlemarch | English | 1,845,984 | 563,730 | 542,542 | 551,716 |
| Don Quijote | Spanish | 2,205,975 | 662,418 | 626,767 | 633,226 |
| Journey to the West | Chinese | 2,243,462 | 819,164 | 760,073 | 768,074 |
| War and Peace | English translation | 3,339,794 | 996,744 | 925,353 | 937,152 |

For these five books, the Zstd 1/12-worker archive sizes and hashes coincided;
the large-corpus Zstd archives differ by 467 bytes. CTX1 1/12-worker archives
coincided on every input.

### All individual-book timing and memory rows

| Input | Configuration | Ratio | Encode MB/s | Decode MB/s | Encode peak MB | Decode peak MB |
|---|---|---:|---:|---:|---:|---:|
| Moby Dick | v1-framed / 1 | 3.012 | 3.002 | 3.012 | 14.557 | 14.561 |
| Moby Dick | v1-framed / 12 | 3.012 | 9.746 | 9.099 | 86.307 | 85.541 |
| Moby Dick | Brotli-11 | 3.085 | 0.425 | 27.057 | 33.546 | 9.490 |
| Moby Dick | Zstd-19 / 1 | 3.018 | 1.864 | 22.618 | 43.164 | 8.626 |
| Moby Dick | Zstd-19 / 12 | 3.018 | 1.748 | 39.293 | 45.302 | 8.618 |
| Middlemarch | v1-framed / 1 | 3.275 | 2.892 | 3.472 | 14.234 | 14.225 |
| Middlemarch | v1-framed / 12 | 3.275 | 9.382 | 9.712 | 99.172 | 104.935 |
| Middlemarch | Brotli-11 | 3.402 | 0.389 | 26.563 | 41.079 | 10.072 |
| Middlemarch | Zstd-19 / 1 | 3.346 | 1.706 | 43.705 | 43.913 | 9.322 |
| Middlemarch | Zstd-19 / 12 | 3.346 | 1.459 | 43.236 | 46.731 | 9.331 |
| Don Quijote | v1-framed / 1 | 3.330 | 3.087 | 3.498 | 14.246 | 14.242 |
| Don Quijote | v1-framed / 12 | 3.330 | 13.582 | 11.124 | 108.978 | 96.965 |
| Don Quijote | Brotli-11 | 3.520 | 0.388 | 18.686 | 44.102 | 10.392 |
| Don Quijote | Zstd-19 / 1 | 3.484 | 1.508 | 56.318 | 61.092 | 9.781 |
| Don Quijote | Zstd-19 / 12 | 3.484 | 1.436 | 63.626 | 64.340 | 9.794 |
| Journey to the West | v1-framed / 1 | 2.739 | 2.673 | 2.930 | 15.802 | 15.819 |
| Journey to the West | v1-framed / 12 | 2.739 | 11.127 | 9.455 | 124.297 | 113.992 |
| Journey to the West | Brotli-11 | 2.952 | 0.404 | 39.512 | 43.897 | 10.379 |
| Journey to the West | Zstd-19 / 1 | 2.921 | 1.988 | 69.343 | 61.338 | 9.933 |
| Journey to the West | Zstd-19 / 12 | 2.921 | 1.705 | 55.367 | 64.795 | 9.941 |
| War and Peace | v1-framed / 1 | 3.351 | 3.112 | 3.359 | 14.352 | 14.352 |
| War and Peace | v1-framed / 12 | 3.351 | 11.072 | 11.834 | 117.912 | 142.254 |
| War and Peace | Brotli-11 | 3.609 | 0.366 | 51.590 | 54.972 | 11.543 |
| War and Peace | Zstd-19 / 1 | 3.564 | 1.420 | 55.009 | 62.566 | 11.194 |
| War and Peace | Zstd-19 / 12 | 3.564 | 1.522 | 68.401 | 67.252 | 11.207 |

Zstd "12" denotes requested encoder workers, not twelve-thread decoding or a
guarantee that small files provide twelve jobs.

## Why the earlier window result cannot be generalized

The prior preregistered study measured one bounded window per work. This study
measures complete bodies and a larger corpus, while baselines see whole files
and v1 explicitly resets at each independent frame. The corpus also introduces
new works and genres, including plays, essays and religious text. Neither the
old p-values nor a universal prose-win claim transfers to these measurements.

The large archive contains 428 frames. Outer framing costs exactly
`72 + 32*428 = 13,768` bytes. Including the 32-byte inner block headers gives
27,464 bytes of headers/framing. The 1.636 MB Brotli gap is therefore not
explained by container bytes. Independent frames lose cross-boundary learning;
whole-file baselines can exploit longer-range repetition. This was not a
controlled ablation isolating those effects from corpus coverage, so it does
not identify the exact causal contribution of each.

No chunk size, context probability, reset threshold or model parameter was
tuned after these outcomes. The 256 KiB and 1 MiB chunk options were checked for
correctness, not searched for a winning scoreboard.

## Corpus and measurement method

The corpus is a deterministic concatenation of 32 complete Gutenberg bodies,
each once, with one LF between bodies. Original source downloads and their
licensing/provenance are retained. Only Gutenberg wrapper boundaries are
removed; no chapters, beginnings or endings of the body are cropped.
The five individual inputs also occur in the aggregate: these are overlapping
engineering workloads, not independent statistical observations.

Body bytes by language, excluding the 31 joining LF bytes:

| Language | Bytes |
|---|---:|
| English | 50,005,881 |
| Spanish | 2,205,975 |
| French | 214,341 |
| Portuguese | 398,185 |
| German | 658,112 |
| Italian | 268,873 |
| Chinese | 2,243,462 |
| Russian | 82,184 |

The corpus is English-dominated. A complete volume as supplied by Gutenberg
is retained as such (for example Werther volume 1); this is not a claim that
every selected entry contains every volume of the work. Complete source
identities and extraction offsets are in `corpus-members.json`.

Hardware: Snapdragon X1E80100, 12 cores/logical processors, Windows ARM64.
The source and native binary hashes, corpus hashes, default 128 KiB setting,
three repetitions, and shuffled job order were frozen before measurement.

There are **30 scoreboard rows, 90 encode/decode trial pairs and 180 measured
fresh native processes**. Rates are median end-to-end wall rates, including
startup, model allocation, I/O, checksums and thread shutdown. Post-run
hash/equality comparisons are outside timing. RAM is the maximum of three
native process lifetime peak working sets, including native buffers and DLLs,
but excluding the Python orchestrator. It is not a model-only measurement.

On the 56 MB input, the three 12-worker encode rates were
14.034 / 19.295 / 16.577 MB/s; decode rates were
25.557 / 14.864 / 20.021 MB/s. This visible variation matters: the shared machine
was not CPU-isolated, frequency-locked or cache-flushed. These are measured
medians, not guaranteed maximum throughput. There is no new significance claim.

## Correctness and implementation evidence

- Seven release tests, seven UBSan tests, and seven Windows x64 tests passed.
  Coverage includes empty/short/exact-boundary streams, random data, UTF-8
  boundary splits, default/alias behavior, 128/256/1024 KiB chunks,
  multi-megabyte inputs, worker-count identity, checked metadata and payload
  corruption, missing/truncated footers, trailing bytes, legacy rejection,
  no-overwrite behavior, and cleanup of failed outputs.
- All 180 measured operations completed successfully; every restored file
  matched its complete input SHA256 and length.
- An independent post-run audit reconciled all 30 physical archives, all raw
  trials, all rates and memory values, and all frozen implementation hashes.
- All **514 frame payloads** across the six inputs were re-encoded with the
  previously frozen native v1 DLL and matched byte-for-byte. The first full-size
  Moby Dick and Chinese frames also matched Python encoding and decoding.
- The frozen block source SHA256 remains
  `6bd6b371050910e3a8b03f0471ce54c1055d3702be963a8ecd673744aadf4059`.
- The pthreads source cross-compiled for ARM64 Linux with strict C99 warnings.
  It was not runtime-tested on Linux. No ASan or security-certification claim
  is made.

Each worker owns its input/output buffers and its live model. Only per-frame
handoff is synchronized; there are no shared context locks in the hot loop.
The runtime allocator and operating system can still contend. The earlier
~40 MB figure included Python and should not be multiplied by worker count as
an exact model-RAM prediction.

The file-level cap is removed with bounded streaming and 64-bit totals. Actual
runtime validation reaches 56.08 MB, not multi-terabyte files. File totals remain
bounded by UINT64_MAX and the host filesystem. This version has no index,
stdin/stdout CLI mode, crash-atomic publication or authentication.

## Saved stages, complete results and runnable deliverables

`FRAMED_README.md` contains usage/build/reproduction commands and the evidence
map. `framed_spec.md` is the exact wire specification.

The requested stage file is **`framed-benchmark\tmp\stages.jsonl`**.
Acquisition and test failures encountered during development are retained
alongside successful retries, rather than concealed. The initial console
encoding failure was corrected by explicit UTF-8 output; a misplaced test
fixture reference was fixed before successful sanitizer/release/x64 runs.

The kit contains native binaries, source, specification, all raw trial/result
JSON, CSV/JSON scoreboards, stage history, logs, manifests and hashes.
Separate evidence bundles preserve the full corpus/source files and every
actual benchmark archive. Extract the bundles into the same directory.
Published SHA256 inventories allow verifying each member independently.

The underlying sources retain their original terms. Gutenberg availability
does not imply worldwide public-domain status.
