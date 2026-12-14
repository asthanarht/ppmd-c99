# CTX2 native port: bit-identical, substantially faster, below the speed target

The C99 port preserves every byte of the frozen `v2-context` archives. It does
**not** meet the requested 50-100 MB/s decode target: measured decoding across
the 17-file suite is **3.61-9.38 MB/s**. This is a useful implementation
improvement, not a new compression breakthrough or a production-ready format.

A separate randomized, five-repetition Alice comparison measured Python at
2,646.712 ms and C at 42.318 ms: **62.5x faster**. The full-scoreboard experiment
measured C at 37.386 ms on Alice. These are separate runs on a shared machine,
not interchangeable timing samples.

## Complete-archive scoreboard

All sizes below are actual files on disk, including the 32-byte CTX2 header and
arithmetic termination/guard bytes. Native baseline frames match the retained
`brotli -q 11` and `zstd -19` CLI frames byte-for-byte, not merely in length.

| Input | Codec | Archive bytes | BPC | Peak RAM MB | Encode MB/s | Decode MB/s |
|---|---|---:|---:|---:|---:|---:|
| Alice, 152,089 B | CTX2 C99 | 42,796 | 2.25110 | 35.185 | 3.224 | 4.068 |
| Alice | Brotli-11 | 46,487 | 2.44525 | 34.890 | 0.452 | 177.962 |
| Alice | Zstd-19 | 49,215 | 2.58875 | 30.826 | 2.088 | 487.382 |
| Pride and Prejudice, 772,386 B | CTX2 C99 | 193,812 | 2.00741 | 45.175 | 3.698 | 4.068 |
| Pride and Prejudice | Brotli-11 | 219,371 | 2.27214 | 46.240 | 0.418 | 190.053 |
| Pride and Prejudice | Zstd-19 | 226,032 | 2.34113 | 45.289 | 2.239 | 660.396 |
| NGINX, 238,963 B | CTX2 C99 | 9,703 | 0.32484 | 34.464 | 8.760 | 9.376 |
| NGINX | Brotli-11 | 6,339 | 0.21222 | 43.565 | 0.335 | 806.136 |
| NGINX | Zstd-19 | 6,467 | 0.21650 | 30.736 | 0.970 | 2614.490 |

`native-benchmark/scoreboard.csv` and `.json` contain **all 51 rows**, covering
all 17 inputs, not only the examples above. They also report separate encoding
and decoding peak RAM and median latency.

The size comparison remains workload-dependent: CTX2 saves 7.94% against
Brotli on Alice and 11.65% on the previously held-out novel, but its NGINX
archive is **53.07% larger**. Native compilation changes none of these sizes.

| Entire 17-file suite, 2,786,566 input bytes | Archive bytes | BPC | Peak RAM MB | Aggregate encode MB/s | Aggregate decode MB/s |
|---|---:|---:|---:|---:|---:|
| CTX2 C99 | 624,481 | 1.79283 | 45.175 | 3.95 | 4.50 |
| Brotli-11 | 668,112 | 1.91809 | 46.240 | 0.43 | 219.43 |
| Zstd-19 | 698,054 | 2.00406 | 45.289 | 1.82 | 674.84 |

Aggregate speed divides total input bytes by the sum of per-file median
latencies; it is not an arithmetic mean of speeds or one solid archive.
Aggregate RAM is the maximum observed per-file peak, not the sum.

**Measurement definitions:** MB means 1,000,000 bytes. BPC is
`8 * complete_archive_bytes / original_bytes`, i.e. bits per original **byte**,
not per Unicode code point. Peak RAM is the **total fresh Python-host process
peak working set**, including DLLs, interpreter, buffers, and model, measured
with Windows `GetProcessMemoryInfo`. It is not codec-only allocation, and
resident shared pages are included. Each codec/direction/file has its own
fresh process; the summary column is the larger encode/decode peak.

## Profiling: what actually cost time

Alice's Python decode profile recorded 7,289,727 calls and 5.368590 s.
Self times are non-overlapping; cumulative times must not be added together.

| Function | Calls | Self seconds | Cumulative seconds |
|---|---:|---:|---:|
| `context_v2.ContextModel.update` | 152,089 | 1.202524 | 1.919370 |
| `context_v1.ContextModel.process` | 152,089 | 1.155638 | 5.205581 |
| `ArithmeticDecoder.interval` | 185,293 | 0.525217 | 1.040481 |
| Dictionary `.get` | 1,520,870 | 0.423732 | 0.423732 |
| `BitReader.get` | 342,077 | 0.367015 | 0.515276 |
| `sum` | 196,087 | 0.308392 | 0.569422 |
| `ContextModel.contexts` | 152,089 | 0.292856 | 0.337301 |
| `ArithmeticDecoder.target` | 185,293 | 0.105437 | 0.105437 |

The main Python bottleneck is per-byte model maintenance and prediction:
dictionary operations, context tuples, temporary eligible-symbol lists and
sets, summation, and interpreted loops. The target-division routine accounts
for about 2% of profiled self time; replacing it alone would not solve this.
NGINX independently shows the same pattern: update self time 1.696853 s and
dictionary lookup self time 0.584436 s out of 5.338680 profiled seconds.

The profiler distorts throughput. `python-hotspots.json` preserves attribution;
`python-native-alice.json` contains the separate unprofiled measurements.

## Changes that preserve the wire format

The standalone `context_native.c` uses only C99 and the platform C runtime.
There is no NumPy, Python model execution, grammar, raw mode, or dependency on
Brotli/Zstd in the core.

- Replace tuple keys with packed four-byte history. Orders 0-2 use direct
  indexing; orders 3-4 use open-addressed tables with full-key equality checks.
  Hash collisions never merge probability models.
- Preallocate bounded context/hash tables; use compact contiguous arenas for
  insertion-ordered symbol counts. Context records are 16 bytes and ordinary
  symbol records are 4 bytes on the tested targets.
- Store singleton distributions inline. Use optional 256-entry position maps
  for distributions with more than 16 symbols, and reuse the prediction's
  matched position during updating.
- Replace Python exclusion sets with four 64-bit masks. Maintain raw count
  totals rather than rebuilding/summing an unexcluded distribution.
- Use exact count-halving shifts and power-of-two table indexing.
- For a singleton with escape frequency one, compute the arithmetic split
  directly with one division instead of finding a target and recomputing
  interval endpoints. For interval width `w` and total `t`:
  `floor(w*(t-1)/t) = w - ceil(w/t)`.
- Consume common leading interval bits together during decode renormalization;
  preserve the original E3 underflow semantics and the exact bit order.
  Encoding buffers output and emits pending-bit runs in byte-sized pieces.
- Copy only the written output from the ctypes buffer, not its full capacity.

Development-only paired experiments are retained. The inline-singleton change
was mainly a representation improvement. A successor-transition cache gave no
convincing decode improvement and increased record size, so it was removed.
The common-prefix batching experiment measured 38.083 versus 38.652 ms on
As You Like It: a small difference, not evidence for a large standalone win.
The major demonstrated gain is the native port as a whole.

**Why not tANS or a different range coder?** Those change the emitted bitstream.
Rounding variable probability totals to powers of two also changes intervals.
The port retains exact integer divisions where no exact simplification applies.
It preserves symbol insertion order, exclusions, v2 aging, context-capacity
resets with retained history, and the original inclusive 32-bit arithmetic
state with 64-bit products.

## Remaining constraints

Decoding still performs causally dependent arithmetic decisions and updates up
to five adaptive contexts for each output byte. It cannot replace this work
with the long copy operations available to dictionary codecs. The measurements
show that the native implementation is still far below 50 MB/s; they do not
prove that every possible compatible optimization must fail.

With the alphabet fixed at 256 and the table cap fixed at 262,144, per-byte
work is bounded and decoding is linear in input length. When treating the
capacity `C` as variable, hash lookup is expected constant time but can take
`O(C)` in an adversarial collision cluster. There is no worst-case constant-time
hashing claim, no backtracking, and no quadratic parse search.

The fixed context/hash/direct-index reservations are at most approximately
10.75 MB, before dynamic symbol/index arenas and I/O buffers. Arena storage
scales with the peak epoch's observed records, and position maps cost 512 bytes
for each indexed distribution, plus arena growth slack. The measured RAM
numbers above, not this allocation accounting, are the empirical footprint.

The original **1 MiB maximum per archive** remains. This is not a new
multi-block archive/container or a production hardening claim. CRC32 detects
accidental corruption but is not authentication; some noncanonical termination
bits can decode to the same checked output, as in the Python reference.

## Native API and executable adapter

```c
size_t ctx_compress_bound(size_t size);
int ctx_compress_block(const uint8_t *src, size_t size,
                       uint8_t *dst, size_t capacity, size_t *written);
int ctx_decompress_block(const uint8_t *src, size_t size,
                         uint8_t *dst, size_t capacity, size_t *written);
const char *ctx_error_name(int status);
```

`ctx_compress_bound(n)` is the conservative `12*n+64` bound for inputs up to
1 MiB, and zero beyond that limit. Status values are 0 success, 1 argument,
2 malformed stream, 3 insufficient output, 4 allocation failure, 5 CRC mismatch.
Buffers must not overlap. On failure, `*written` is zero; the destination may
contain partial output and must not be consumed. Calls share no mutable state.

The existing CTX2 header stays little-endian `<4sBBHQQII>`:

| Offset | Bytes | Meaning |
|---:|---:|---|
| 0 | 4 | `CTX2` |
| 4 | 1 | order 4 |
| 5 | 1 | flags 0 |
| 6 | 2 | reserved 0 |
| 8 | 8 | original byte count |
| 16 | 8 | token count, equal to original byte count |
| 24 | 4 | meaningful arithmetic-bit count |
| 28 | 4 | IEEE CRC32 of original bytes |
| 32 | variable | MSB-first arithmetic stream, including 32 zero guard bits |

The physical payload is `ceil(bit_count/8)` bytes. Low padding bits must be
zero. No dictionary or model parameters beyond the fixed order are added.

### Build and immediately run on this Windows ARM64 machine

The supplied ARM64 DLL is under `native-benchmark\bin`. Rebuilding requires a
C compiler, not a Python package. The measured build used official Zig 0.14.1:

```powershell
& .\native-benchmark\tools\zig-aarch64-windows-0.14.1\zig.exe cc `
  -target aarch64-windows-gnu -std=c99 -O3 `
  -Wall -Wextra -Wpedantic -Werror -shared .\context_native.c `
  -o .\native-benchmark\bin\context_native.dll

python .\native_context.py .\context-benchmark\corpus\alice29.txt `
  --output .\alice.native.bin `
  --reference .\context-benchmark\archives\alice29.txt.v2.bin

python -m unittest -v test_native_context test_context_codecs
python .\benchmark_native.py --repeat 5
```

The CLI refuses to overwrite existing outputs, measures the stored `.bin`,
checks the frozen reference if supplied, decodes with an equality assertion,
and writes the restored file. Use a new output name for another run.
The comparison harness additionally needs same-architecture Brotli and Zstd
DLLs: it looks beside `brotli.exe` on PATH, or in `--baseline-dir DIRECTORY`.
Those third-party baseline binaries are not bundled or used by the CTX2 core.

The compiler itself is not bundled in the kit. Official download:
https://ziglang.org/download/0.14.1/zig-aarch64-windows-0.14.1.zip

Archive size: 78,125,379 bytes. Verified SHA256:
`b5aac0ccc40dd91e8311b1f257717d8e3903b5fefb8f659de6d65a840ad1d0e7`.
Extract it beneath `native-benchmark\tools` to use the exact command above.
Other C99 compilers can build the core; use `--library` to point the Python
adapter at a differently named shared library. The included benchmark/RAM
harness is specifically for Windows.

`native_smoke.c` is a small standalone C driver for architecture checks,
compiled together with the core via its include. Its `e`/`d` modes take input
and new output paths; it is not used for speed measurements.

## Reproducibility and qualification

Hardware: Snapdragon X 12-core X1E80100, nominal 3.40 GHz; Windows ARM64;
Python 3.12.10 ARM64. Native baseline libraries: Brotli 1.2.1 and Zstd 1.5.7.
All timed Python/DLL binaries have PE machine `0xaa64`. The existing emulated
x64 Zstd executable was **not** used for throughput measurements.

Each timing worker warms up once, then records five batches targeting about
60 ms each, capped at 1,000 operations per batch. Jobs are shuffled with seed
2801 and run sequentially. Timing includes codec/model allocation, CRC or
checksum work present in the format, ctypes overhead, and output copying. It
excludes process startup, imports, file I/O, and equality checks. Raw batch
samples and process memory observations are retained. The machine was shared;
there was no CPU isolation, fixed clock, or cross-machine replication.

Brotli's file-length-dependent window must be reproduced: for this suite,
`lgwin = max(10, ceil(log2(input_size+16)))`, bounded by 24. A fixed `lgwin=22`
would not reproduce all retained CLI frames. Zstd uses level 19 and checksum
enabled. All 34 native baseline archives match their earlier CLI references.
The matching Brotli CLI logic is in:
https://github.com/google/brotli/blob/v1.2.0/c/tools/brotli.c

The frozen Python source hashes and corpus manifest are unchanged. Existing
development/evaluation labels are retained; the evaluation files are not
newly unseen in this porting experiment. No compression parameter was tuned.
This result does **not** reverse the earlier finding that v2 lost to v1 on
pooled held-out archive size; **v1 remains the official model baseline**.

Verification records:

- All 17 native archives match frozen Python CTX2 bytes and decode correctly.
- Native/reference cross-decodes cover empty input, binary alphabets, noise,
  count-aging boundaries, and singleton promotion. A native-only round trip
  also exercises the 1 MiB maximum, and independent concurrent calls agree.
- A 150,000-byte seeded-noise case triggers the real 262,144-context reset,
  matches the Python encoder, and cross-decodes in both directions.
- Explicit framing/capacity cases, output canaries, and 2,000 seeded archive
  mutations exercise failure paths.
- All 17 independently compiled x64 archives and cross-decodes match ARM64 and
  Python; x64 execution was only a correctness check, not a speed baseline.
- The final native suite and existing Python suite passed under an ARM64
  UndefinedBehaviorSanitizer trap build. This is not a proof of memory safety.
  AddressSanitizer could not link with this toolchain because its Windows ARM64
  runtime was unavailable (`__asan_*` unresolved); no ASan pass is claimed.

`measurement-freeze.json` fingerprints source and timed binaries.
`archive-verification.json`, `cross-architecture.json`, `python-hotspots.json`,
all timing samples, complete archives, and the 51-row scoreboard are retained
in the reproducibility kit. Source provenance and existing split definitions
remain in `context-benchmark\manifest.json`.
