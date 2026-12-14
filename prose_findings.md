# Frozen v1-context: preregistered prose study and native CTX1 port

## Result

**The preregistered superiority criterion passed against all three baselines.**
Across 22 previously unused works in eight languages, complete CTX1 archives
totaled **834,089 bytes** for **2,816,355 input bytes**. All results, including
the two Brotli losses, remain in the primary analysis.

This supports a specialized prose compressor on this suite. It is **not proof
of universal superiority or production readiness**. The C99 binary preserves
the frozen Python format, but aggregate decoding is only **3.77 MB/s**, and
the original **1 MiB per-archive limit** remains.

| Comparator | Complete archive bytes | Bytes saved by v1 | Savings | v1 wins/ties/losses | Exact two-sided Wilcoxon p | Holm-adjusted p |
|---|---:|---:|---:|---|---|---|
| Brotli-11 | 905,407 | 71,318 | 7.87689956% | 20 / 0 / 2 | 5/2097152 | 5/2097152 |
| Zstd-19 | 955,412 | 121,323 | 12.69850075% | 22 / 0 / 0 | 1/2097152 | 3/2097152 |
| XZ-9 | 944,556 | 110,467 | 11.69512448% | 22 / 0 / 0 | 1/2097152 | 3/2097152 |

The raw p-values are exactly `0.000002384185791015625` for Brotli and
`0.000000476837158203125` for Zstd and XZ. The latter two Holm-adjusted values
are exactly `0.000001430511474609375`.

The byte totals include all headers, checksums, coder finalization and other
format overhead. They are sums of physical files, not entropy estimates.
Aggregate CTX1 BPC is **2.36927234 bits per original byte**, not per Unicode
code point. Median paired relative savings are 8.496%, 13.119%, and 12.249%
against Brotli, Zstd, and XZ respectively; these are distinct from pooled
byte-weighted savings.

## What was preregistered

The local protocol was timestamped **2026-12-14 06:42:55.211321 UTC**, before
source-body acquisition and before any held-out compression outcomes. Its
digest was published in the conversation before acquisition:

`f7faa896039292e0abb34b850eb23e12ed425ae0b3562adce5e47eae602adfcf`

This is a local, conversation-recorded preregistration, **not an external
registry submission**. The corpus was subsequently frozen by SHA256, and the
implementation, analysis code and measurement harness were frozen at
**2026-12-14 06:50:20.664882 UTC**, before held-out compression.

The selected works span 16th-century fiction through 2022 technical
documentation: 15 fiction works, four science/philosophy works, one historical
prose work, and two RFCs. Languages are English, Spanish, French, Portuguese,
German, Italian, Chinese and Russian. There is one unit per work, not multiple
chapters treated as independent observations. None of these works was used in
the earlier codec tuning.

**These are bounded text samples, not complete large-book archives.** Each
sample is the deterministic central window of at most 131,072 bytes. Gutenberg
wrappers are removed; all remaining selected bytes, line endings and Unicode
normalization are preserved. Window edges are adjusted only to preserve valid
UTF-8. Werther's body is 112,732 bytes and the Russian work's body is 82,184
bytes, so those bodies are used in full. Candide's boundary adjustment yields
131,071 bytes. The other windows are 131,072 bytes.

RFCs deliberately retain headings, tables, syntax, form feeds and examples.
They are technical-document boundary cases, not prose purified after observing
results. All 22 sources were acquired successfully; no source was replaced,
no result excluded, and no model parameter changed.

Frozen settings: byte alphabet 256; order 4; count rescaling at 32,768;
262,144 contexts; history retained at resets; CTX1 framing; no grammar; no raw
fallback; maximum original length 1 MiB. The Python source hash remains:

`3c08d6630fae3c27e1d1f61aec48c1f4e28329bf0a29a4f4a1d9d2609a58b9ca`

## All work-level archive sizes

| Work | Language | Input bytes | CTX1 | Brotli-11 | Zstd-19 | XZ-9 |
|---|---|---:|---:|---:|---:|---:|
| Frankenstein | en | 131,072 | 39,122 | 42,785 | 45,656 | 45,264 |
| The Adventures of Sherlock Holmes | en | 131,072 | 39,912 | 43,325 | 46,502 | 46,060 |
| Moby Dick | en | 131,072 | 42,883 | 46,180 | 49,336 | 48,928 |
| Dracula | en | 131,072 | 39,827 | 43,509 | 46,368 | 45,720 |
| The Picture of Dorian Gray | en | 131,072 | 40,487 | 43,656 | 46,646 | 46,136 |
| A Tale of Two Cities | en | 131,072 | 39,832 | 42,930 | 46,034 | 45,572 |
| Wuthering Heights | en | 131,072 | 41,662 | 46,077 | 48,989 | 48,548 |
| Adventures of Huckleberry Finn | en | 131,072 | 39,981 | 43,750 | 46,000 | 45,440 |
| Middlemarch | en | 131,072 | 40,761 | 43,968 | 47,168 | 46,844 |
| On the Origin of Species | en | 131,072 | 35,221 | 37,022 | 39,905 | 39,604 |
| The Chemical History of a Candle | en | 131,072 | 34,538 | 37,960 | 40,533 | 40,104 |
| The Analysis of Mind | en | 131,072 | 35,376 | 36,769 | 40,345 | 39,932 |
| Don Quijote | es | 131,072 | 40,317 | 44,762 | 46,295 | 45,720 |
| Candide | fr | 131,071 | 39,279 | 44,244 | 45,405 | 44,908 |
| Dom Casmurro | pt | 131,072 | 41,277 | 46,242 | 47,529 | 46,932 |
| Die Leiden des jungen Werther, Band 1 | de | 112,732 | 35,462 | 40,767 | 41,545 | 41,024 |
| Also sprach Zarathustra | de | 131,072 | 40,272 | 45,461 | 46,333 | 45,896 |
| Le avventure di Pinocchio | it | 131,072 | 38,491 | 42,284 | 43,411 | 42,908 |
| Journey to the West | zh | 131,072 | 47,543 | 51,976 | 52,905 | 52,080 |
| Moscovia in foreign accounts | ru | 82,184 | 20,676 | 21,918 | 23,196 | 22,436 |
| RFC 9110: HTTP Semantics | en | 131,072 | 30,503 | 29,805 | 32,664 | 32,196 |
| RFC 8446: TLS 1.3 | en | 131,072 | 30,667 | 30,017 | 32,647 | 32,304 |
| **Total** | | **2,816,355** | **834,089** | **905,407** | **955,412** | **944,556** |

Every book window beats all three comparators. **The two RFC windows lose to
Brotli**, by 698 and 650 bytes. Thus the original 100%-win observation does
not extend to documentation generally. The overall confirmatory test includes
these losses; the 20/20 book observation is descriptive, not a second primary
test formed by removing unfavorable data.

`scoreboard.csv` additionally contains each work's era, genre, BPC, native
encoding/decoding rate, and both peak-memory measurements.

## Exact statistical calculation

For each comparator, a paired difference is
`baseline_complete_bytes - CTX1_complete_bytes`; positive favors CTX1.
The preregistered zero rule is to remove exact zeros before ranking and report
their count. There are no zeros here.

Absolute differences receive average ranks for ties. Brotli has a tied pair
at 4,965 bytes, with rank 19.5 each. Ranks are doubled to become integers.
The exact conditional null distribution is computed by subset-sum dynamic
programming over **all 4,194,304 sign assignments**. The two-sided p-value is
twice the smaller inclusive tail, capped at one.

| Comparator | W+ | W- | Assignments in the upper tail |
|---|---:|---:|---:|
| Brotli | 250 | 3 | 5 |
| Zstd | 253 | 0 | 1 |
| XZ | 253 | 0 | 1 |

An independent Gray-code enumeration of every sign assignment reproduced
every tail count and exact p-value. Small unit cases separately compare the
dynamic program with exhaustive enumeration, including ties and zeros.
No normal approximation or continuity correction is used.

Holm correction controls the three-comparison family at alpha 0.05. Each
comparison has positive total byte savings, W+ greater than W-, and adjusted
p below 0.05, satisfying the predeclared superiority criterion.

The secondary exact sign test gives `127/1048576` for Brotli and `1/2097152`
for Zstd and XZ. It is a sensitivity check, not a replacement primary test.
Language and genre subgroups in `analysis.json` remain descriptive.

**Limits of inference:** exact computation does not eliminate assumptions.
Signed-rank sign randomization assumes independent work-level differences
symmetric under the zero-effect null. This is a purposive convenience corpus,
not a probability sample of all prose. Related languages, common publishing
conventions and the two RFCs can induce dependence. The sample contains little
contemporary writing outside standards documentation and only one or two
works in most non-English languages. It does not establish performance on all
news, documentation, NLP corpora, languages, full novels or multi-gigabyte data,
nor does it establish text-compression state of the art beyond these baselines.

## Independent native v1 implementation

`context_v1_native.c` is a standalone C99 implementation with no external codec
dependencies. `context_v1_cli.c` builds an actual `ctx1.exe` encoder/decoder;
Python is not required to run that executable. A DLL and thin ctypes adapter
are also supplied for reproducible measurements.

The port is an independent snapshot of the verified native implementation,
without modifying the earlier v2 code or results. Its only codec-semantic
differences from that implementation are **CTX1 magic and fixed 32,768-count
aging**. There is no v2 early-aging heuristic and no grammar layer.

The core uses packed history, direct low-order context lookup, exact-key
hashing for higher orders, compact insertion-ordered count arenas, inline
singleton distributions and integer exclusion masks. Exact singleton split
math and batched common-prefix renormalization preserve the original
arithmetic decisions. It uses no floating-point model state, tANS replacement,
lossy count normalization, or architecture-dependent serialized structs.

All 22 held-out `.bin` files were written by the standalone ARM64 binary.
Each matches the frozen Python encoder byte-for-byte, and Python and native
decoders recover the original sample bytes. Independently compiled x64
encoders produce identical archives, and both standalone architectures
cross-decode every held-out file. The 17 older frozen v1 archives also match.

The C API is:

```c
size_t ctx_compress_bound(size_t size);
int ctx_compress_block(const uint8_t *src, size_t size,
                       uint8_t *dst, size_t capacity, size_t *written);
int ctx_decompress_block(const uint8_t *src, size_t size,
                         uint8_t *dst, size_t capacity, size_t *written);
const char *ctx_error_name(int status);
```

The conservative output bound is `12*n+64` for valid input sizes. Status 0
means success; 1 argument, 2 format, 3 output-capacity, 4 allocation, and 5
CRC failure. Buffers must not overlap. On failure `*written` is zero, and
partial output must not be used. The CLI creates outputs exclusively, refuses
overwrite, validates decoded content before opening its output, and reports
I/O errors explicitly.

The wire layout remains the original 32-byte little-endian `<4sBBHQQII>`
header: `CTX1`, order 4, zero flags/reserved, original length, equal token
count, meaningful arithmetic-bit count, and CRC32. The MSB-first payload
includes the original termination and 32 zero guard bits, with zero padding
to the final byte. No model or dictionary side file is needed to decode.

## Native performance and memory

| Native CTX1 operation | Aggregate MB/s | Per-file MB/s range | Maximum peak RAM MB |
|---|---:|---:|---:|
| Encode | 3.325 | 2.503-4.022 | 40.149 |
| Decode | 3.772 | 2.766-4.870 | 38.777 |

Aggregate speed divides total input bytes by summed per-file median times.
MB is decimal. **Peak RAM is total fresh-process peak working set, including
the Python measurement host, imported libraries, buffers and native model;
it is not isolated C-code allocation or standalone-executable-only RAM.**
The executable itself does not depend on Python.

Measurement hardware was a Snapdragon X 12-core X1E80100, nominal 3.40 GHz,
running Windows ARM64 and Python 3.12.10 ARM64. The timed DLL/interpreter are
ARM64. There was one warmup, then five batches targeting 60 ms each, capped at
1,000 calls per batch. File/direction jobs were shuffled with seed 42173 and
run sequentially in fresh processes. Measurements include native model
allocation, checksums, ctypes overhead and output copying, but exclude
interpreter startup, imports, file I/O and post-timing equality checks.
The machine was shared and clocks were not controlled.

Reference archive sizes came from actual CLI executions: Brotli 1.2.1
`-q 11`, Zstd 1.5.7 `-19`, and XZ/liblzma 5.8.5
`-9 --threads=1 --check=crc64`, all using regular input files. Zstd and XZ
CLIs were x64; **their execution times are not used in any throughput claim**.
No emulated baseline is being compared to native ARM64 timing.

## Reproduce

Run the included ARM64 executable directly; output paths must not exist:

```powershell
.\prose-benchmark\bin\ctx1.exe compress `
  .\prose-benchmark\corpus\pg84.txt .\frankenstein.ctx1.bin
.\prose-benchmark\bin\ctx1.exe decompress `
  .\frankenstein.ctx1.bin .\frankenstein.restored.txt
```

The kit also includes a tested x64 Windows executable as `ctx1.x64.exe`.
Build the ARM64 executable and DLL with the verified Zig 0.14.1 compiler:

```powershell
$zig = '.\native-benchmark\tools\zig-aarch64-windows-0.14.1\zig.exe'
& $zig cc -target aarch64-windows-gnu -std=c99 -O3 `
  -Wall -Wextra -Wpedantic -Werror .\context_v1_cli.c `
  -o .\prose-benchmark\bin\ctx1.exe
& $zig cc -target aarch64-windows-gnu -std=c99 -O3 `
  -Wall -Wextra -Wpedantic -Werror -shared .\context_v1_native.c `
  -o .\prose-benchmark\bin\context_v1.dll
```

The compiler and third-party baseline executables are not bundled. Compiler:
https://ziglang.org/download/0.14.1/zig-aarch64-windows-0.14.1.zip

Compiler archive SHA256:
`b5aac0ccc40dd91e8311b1f257717d8e3903b5fefb8f659de6d65a840ad1d0e7`.

The official XZ archive used:
https://github.com/tukaani-project/xz/releases/download/v5.8.5/xz-5.8.5-windows.zip

Its SHA256, checked against GitHub's release-asset digest:
`af1b1e7a2fab7bece9ea8d3d65e8d944de572db079253ed0ce356fa95b2e4264`.

Harness commands from the kit root:

```powershell
python -m unittest -v test_prose_study
python .\benchmark_prose.py --brotli PATH_TO_BROTLI --zstd PATH_TO_ZSTD --xz PATH_TO_XZ
python .\analyze_prose.py
```

The benchmark resumes immutable retained results rather than silently
overwriting them, and checks implementation/tool/environment fingerprints.
For a genuinely fresh timing run, preserve this run and use a separate working
copy with its results, measurements, scoreboards, analysis and implementation
freeze moved aside. Keep the protocol and corpus hashes fixed. Source downloads
can be reconstructed by `fetch_prose_corpus.py`; retained source/sample hashes
detect later upstream changes.

The full kit preserves the protocol, registration timestamps, source URLs and
raw sources, sample offsets/hashes, all **88 complete archives**, **44 native
measurement records**, exact analysis, cross-architecture records, test logs,
and source/binary fingerprints. Historical fixtures needed by the compatibility
tests are included separately under `context-benchmark`.

## Readiness boundary

This is a **verified research binary, not a production release**. The frozen
format still rejects inputs over 1 MiB rather than silently introducing an
incompatible streaming/container format. It lacks streaming/multi-block
archival features, and its measured throughput remains far below the previous
50-100 MB/s goal. CRC32 is accidental-corruption detection, not authentication.

Ten targeted/reused tests passed, including real context-capacity resets,
count-aging boundaries, binary/UTF-8-related cases, malformed framing, buffer
canaries, concurrent calls, exclusive output creation and exact statistics.
Five native stress cases and all 22 held-out archives also passed an ARM64
UndefinedBehaviorSanitizer trap build. This is not a comprehensive fuzzing
campaign or proof of memory safety; no AddressSanitizer pass is claimed.
Only Windows ARM64 and x64 execution were verified.

The narrow supported conclusion is therefore: **frozen v1 achieves statistically
significant smaller archives on this preregistered suite, and now has a
bit-identical native implementation. Universal prose wins, high-throughput
viability, and production readiness remain unestablished.**
