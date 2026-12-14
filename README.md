# ppmd-c99

Experimental lossless text compression in dependency-free C99, with Python
references, test suites, and the complete retained research record.

**This is a PPM method-D-style research codec, not a new compression principle
and not Dmitry Shkarin's PPMd. It is not compatible with PPMd or 7-Zip archives.**
The name describes the model's lineage, not compatibility or affiliation.
See the [novelty audit](CONTEXT_NOVELTY_REVIEW.md) before interpreting older
research proposals as current claims.

The original project code, documentation, records, and original examples are
available under [Apache-2.0](LICENSE). External corpora and tools are not
relicensed or bundled; see [THIRD_PARTY.md](THIRD_PARTY.md).

## Build and try it

The native codecs require a C99 compiler and the platform C runtime; the
parallel containers additionally use Win32 threads or pthreads. Python 3.11+
is used only for the build helper, reference implementations and tests.

```powershell
python build_native.py --cc zig cc
python run_tests.py
.\build\ctx1-scale.exe encode --threads 4 --chunk-kib 4096 examples\sample.txt example.bin
.\build\ctx1-scale.exe decode --threads 4 example.bin restored.txt
```

With GCC or Clang on a POSIX host, `python build_native.py --cc cc` builds the
same targets without the `.exe` suffix. The helper supplies `-pthread` where
needed. `CC` is also supported as a single compiler executable name/path.
No compression library is linked into the CTX codecs. The separate
`zstd_native_cli.c` comparison driver requires upstream Zstd and is not part
of this dependency-free build.

Output files must be new: the CLIs refuse to overwrite existing files.
The portable test entry point uses original/synthetic data, not downloaded
books, and explicitly lists omitted external-corpus tests. Historical,
dataset-dependent test modules remain intact.

`examples` contains original text and actual archives for the C99 variants,
with complete on-disk sizes and SHA256 hashes in `examples/results.json`.
Run `python create_samples.py --output-dir build/sample-check` to recreate
them separately and confirm native/Python identity. These tiny samples are
interoperability demonstrations, not competitive compression benchmarks.

## Which implementation?

| Implementation | Entry point | Scope |
|---|---|---|
| Frozen Python v1 | `context_v1.py` | Order-4 context model; 1 MiB block limit |
| Frozen C99 v1 | `context_v1_cli.c` / `build/ctx1` | Bit-identical single-block reference |
| Experimental v2 | `context_v2.py`, `context_native.c` | Aging refinement; not promoted over v1 |
| Original framed v1 | `context_v1_framed.c` / `build/ctx1f` | Parallel frames through 1 MiB |
| Frame-size adapter | `context_scaling_framed.c` / `build/ctx1-scale` | Parallel frames through 4 MiB |
| Continuous stream | `context_scaling_stream.c` / `build/ctx1-stream` | One model/arithmetic stream across I/O buffers |

The framing adapters default to **128 KiB**, not the best-ratio 4 MiB setting.
All preserve the original inner model's capacity-triggered global clears.
A 4 MiB frame is not a 4 MiB prediction context: predictions still use up to
four preceding bytes. The containers have different version fields; use the
matching decoder. See [framing specification](framed_spec.md),
[scaling specification](scaling_plan.md), and [scaling guide](SCALING_README.md).

## Measured results, not estimates

On the exact **56,077,044-byte** complete-book multilingual corpus:

| Configuration | Complete archive bytes | Encode MB/s | Decode MB/s |
|---|---:|---:|---:|
| Brotli quality 11 reference | 15,262,990 | Not remeasured in sweep | Not remeasured in sweep |
| Zstd level 19 reference | 15,470,843 | Not remeasured in sweep | Not remeasured in sweep |
| 128 KiB, 12 workers | 16,899,379 | 14.742 | 20.153 |
| 512 KiB, 12 workers | 15,220,251 | 21.456 | 17.438 |
| 1 MiB, 12 workers | 14,711,812 | 14.142 | 15.034 |
| 2 MiB, 12 workers | 14,431,695 | 15.598 | 14.614 |
| 4 MiB, 12 workers | 14,287,264 | 12.850 | 15.436 |
| Continuous, 1 worker | 14,605,686 | 4.009 | 4.161 |

Rates are median end-to-end decimal MB/s from three runs on Windows ARM64.
The shared machine was not frequency-locked; substantial variability remains
in the raw trials. Peak RAM, timing ranges and all exact values are in
[scaling findings](scaling_findings.md) and
[the scoreboard](scaling-benchmark/scoreboard.csv).

512 KiB was the **first tested** crossover, not a proven optimal boundary.
4 MiB was 6.3928% smaller than Brotli on this corpus, but defaults lost.
Continuous mode was larger than 4 MiB framing. None of these observations
establish global state of the art or algorithmic novelty.

The separate preregistered 22-work, eight-language study achieved 20/22 wins
against Brotli and 22/22 against Zstd and XZ, with 7.877%, 12.699% and 11.695%
aggregate byte savings respectively. See [prose findings](prose_findings.md)
for exact signed-rank p-values, Holm correction and sampling limitations.
Structured logs/code exposed weaknesses. Modern PPMd was not benchmarked.

## All efforts and evidence

[RESEARCH_HISTORY.md](RESEARCH_HISTORY.md) maps the rejected keyed/grammar
approaches, context ablations, native optimization snapshots, prose study,
framed/continuous experiments, and rejected non-ngram proposal.

All retained original project source and textual result records are included:
CSV/JSON scoreboards, individual measurements/trials, acquisition metadata,
freeze files, audits, sanitizer logs, failed attempts, and stage journals.
Original relative paths are preserved so the historical scripts remain
inspectable. Frozen code is not reformatted or given hash-changing headers.

[publication-manifest.json](publication-manifest.json) records original and
published hashes, explicit local-path redactions, and hashes/sizes of omitted
binary or dataset artifacts. Full downloaded texts, their compressed copies,
old executable builds, compiler distributions, binary profiler dumps and
duplicate ZIP deliveries are not checked into Git. Reacquire inputs under
their own terms and rebuild executables; the manifest is not a claim that
omitted artifacts are present.

Historical audit scripts require those exact external payloads and in some
cases the original compiler/baseline binaries. Fresh builds may not match old
binary hashes. Run new timing campaigns in a separate workspace rather than
overwriting the archived freezes or trial results. See
[THIRD_PARTY.md](THIRD_PARTY.md) for acquisition entry points.

## Publication validation

The fresh Windows ARM64 build passed **38 data-independent tests**, including
Python/native identity, capacity resets, malformed streams, output bounds,
concurrent calls, multi-frame ordering, continuous streams and published-file
hashes. The [machine-readable result](publication-results/windows-arm64.json)
and [complete log](publication-results/windows-arm64.log) are retained.
Seven historical tests requiring omitted external data or the old executable
layout are explicitly excluded, not reported as passing. Their original
campaign logs remain in the benchmark directories. The Linux CI workflow also
passed all 38 tests from source using the pinned Node 24 actions; its
[result](publication-results/linux-ci.json) and
[complete log](publication-results/linux-ci.log) are retained.
See the [publication evidence index](publication-results/README.md).

## Limitations

This is research software, not a security-certified archival format. CRC32
detects accidental corruption; it is not authentication. There is no random
access index, and a crash can leave a partial newly created output. Reported
speed does not meet the earlier 50-100 MB/s decoding objective. Do not equate
successful round trips or statistical significance with production readiness.
