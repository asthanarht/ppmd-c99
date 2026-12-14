# CTX1 / v1-context: novelty audit and positioning

Reviewed against the current source, execution, retained benchmark evidence,
and published prior art on 2026-12-14.

## Verdict

**This is a functioning experimental compressor, but the current implementation
does not demonstrate a new compression algorithm in the research sense.**
Its core is a bounded-order PPM variant using a known half-count estimator and
integer arithmetic coding. The implementation and container are custom; the
central probability model is not a newly discovered principle.

The strongest evidence is unusually direct: the code's `2*c - 1` symbol
weights and distinct-symbol escape weight reproduce the probability estimator
published by Paul Howard in 1993 as PPMD. This is not just a loose resemblance.

That conclusion does not mean the implementation has no value, or that its
measured size wins are fabricated. It means **engineering results and
algorithmic novelty are different claims**. A new combination, data layout or
wire format is not automatically a new predictive model. This targeted
technical review is not an exhaustive patent/priority clearance.

## Claim-by-claim cross-check

| Claimed distinction | What the code actually does | Prior art and verdict |
|---|---|---|
| Context-only next-symbol prediction | Uses suffix contexts of lengths 4, 3, 2, 1, 0, escaping when necessary, then a uniform order-minus-one fallback | The defining bounded-order PPM strategy, described by Cleary and Witten (1984), and by Howard section 4.3. **Established.** |
| Special probability weights / escape model | Symbol weight `2*c - 1`; escape weight is the number of eligible distinct symbols | Howard's PPM method D (1993), table 4.1 and section 4.3.2. **The key estimator is already published.** |
| Exclusion across contexts | Removes previously rejected symbols from lower-order predictions | Prediction exclusion is established PPM practice; discussed explicitly by Howard and Teahan. **Established.** |
| Adaptive learning without a transmitted grammar or trained model | Encoder and decoder build counts from the same reconstructed byte prefix | Standard adaptive statistical coding / PPM. Learning costs remain in escapes and initially poor predictions. **Not a new solution to model overhead.** |
| Count aging and bounded model memory | Halves counts at 32768; clears context tables near 262144 records while retaining four-byte history | Count rescaling is longstanding arithmetic-coding/PPM practice. The precise threshold and reset schedule are implementation choices; no novel estimator or selective eviction rule is demonstrated. |
| Native C99, compact tables and singleton fast paths | Inline singleton storage; direct tables for order 1/2; hash lookup for order 3/4; equivalent binary interval shortcut | Useful implementation engineering. Exact layout may be specific to this code, but the review establishes no research novelty for it. It does not change the predicted probabilities. |
| CRC-framed, parallel encode/decode | Compresses independent pieces in private worker states, then writes them in order | Independent framing/checksums are established; RFC 8878 and pbzip2 provide concrete prior examples. **A custom container/integration, not a new compression principle.** |
| Continuous state across I/O buffers | Retains model and arithmetic interval across refills; preserves intrinsic capacity clears | Normal incremental adaptive coding, not unbounded-context PPM*. **Established concept.** |
| Better sizes than Brotli/Zstd on this corpus | A real measured result for specific settings and files | **Valid empirical finding, not evidence of novelty or global state of the art.** Closely related PPM competitors were not benchmarked. |

The table does not claim that every engineering detail has an identical
published implementation. It distinguishes a directly matched mathematical
estimator from details whose originality has simply not been established.

### Decisive mathematical match

Let `c_s` be the stored count for an eligible symbol, `N = sum(c_s)`, and `K`
the number of eligible symbols in one nonempty context. The implementation uses:

```text
symbol_weight(s) = 2*c_s - 1
escape_weight   = K
total_weight    = sum(2*c_s - 1) + K = 2*N

P(s | this context)      = (2*c_s - 1)/(2*N) = (c_s - 1/2)/N
P(escape | this context) = K/(2*N)
```

These are the method-D probabilities in Howard's 1993 thesis, table 4.1,
printed page 84 (PDF page 102). Section 4.3.2, printed page 86 (PDF page 104),
explains the half-count initialization for a newly seen symbol and its escape
event. Later occurrences add one to the symbol's effective count.

The current code computes these weights literally at
`context_scaling_core.c:471-478`; after prediction exclusions it recomputes
the same form over the remaining entries at `491-502`. This is a match of
the estimator, not a claim that every exclusion/update/rescaling convention
matches every historical implementation.

For example, after a context has been followed by `c` three times and `d`
once, the code assigns weights `5, 1, 2` to `c, d, escape`. The probabilities
are `5/8, 1/8, 2/8`. This is exactly the half-count rule, not a new formula.
The live probe below observes that interval and the subsequent count update.

**Important naming distinction:** Howard's **PPM method D** is an estimator.
The widely distributed **PPMd** by Dmitry Shkarin implements a more developed
PPM family; 7-Zip documents its PPMdH-derived implementation. The present code
is not proven equivalent to that codec, does not claim its additional
techniques, and is not archive-compatible with it.

## Implementation trace

The initial observation used the actual framed executable with **no option
overrides**. No codec settings or source files were changed for this review.

1. `context_scaling_framed.c:418-455`, `int main(int argc, char **argv)`, sets
   `kib = 128` and workers from `cpu_count()`, capped at 16. On this machine
   the run selected 12 workers. The encoder receives `kib * 1024u`.
2. `encode(FILE *in, FILE *out, unsigned threads, uint32_t chunk, ...)`
   at `290-331` reads one chunk per submitted job.
   `pool_init(...)` at `224-244` gives each worker its own buffers.
   `work(Worker *w)` at `63-81` calls the block encode/decode stats API.
3. Both `context_scaling_framed.c:29` and `context_scaling_stream.c:23`
   include `context_scaling_core.c`. The framed block encoder
   `ctx_compress_block_stats(...)`, at `575-612`, initializes a fresh
   `Model` and `Arithmetic`, then calls `process(...)` once per input byte.
4. `process(Model *m, Arithmetic *a, unsigned *symbol, int decoding)`,
   `context_scaling_core.c:428-555`, constructs contexts from longest to
   shortest (`435-439`), tries the known-symbol/escape intervals (`441-531`),
   and uses a uniform fallback over unexcluded bytes (`532-545`).
   It updates **all** active contexts (`549-552`) and keeps only four history
   bytes (`553-554`). Prediction exclusion here does not imply the
   separate PPM technique called *update exclusion*: this implementation
   still updates every active context.
5. `context_id(Model *m, unsigned length)`, `304-335`, indexes the last
   one/two bytes directly and hashes the last three/four bytes.
   `update_context(...)`, `373-422`, maintains counts, using
   `(count + 1) >> 1` for multivalued-context rescaling at total 32768;
   singleton rescaling has the equivalent half-total fast path.
   `model_reset(Model *m)`, `295-302`, clears the maps/arena usage and
   counts a reset, but does not erase the four-byte history.
6. `encode_interval(Arithmetic *a, uint32_t start, uint32_t end, uint32_t total)`
   at `207-213` uses `width = high - low + 1`, then integer interval updates:
   `high = low + floor(width*end/total) - 1` and
   `low = low + floor(width*start/total)`. Renormalization at `189-205`
   handles lower/upper-half output and the middle-half pending-bit case.
   This is established finite-precision arithmetic coding, not tANS or a
   new entropy coder. The leading-zero decoder path and singleton shortcut
   preserve those arithmetic results.
7. The decoder API at `614-668` initializes the same empty model and calls
   `process(..., decoding=1)` for every output byte. It checks lengths,
   padding, guard bits and decoded CRC. The framed decoder at `333-400`
   also checks version, sizes, ordinals and framing CRCs; `work()` checks
   the payload CRC. Errors become explicit statuses/messages and the CLI
   removes its new partial output on ordinary failures (`459-470`).
   No silent raw-storage fallback lies on this path. CRC is corruption
   detection, not authentication.
8. `encode_stream(FILE *in, FILE *out, uint64_t *n, uint64_t *bits,
   uint64_t *resets)` at `context_scaling_stream.c:118-176` initializes
   the model and arithmetic state **outside** the read loop. Its matching
   decoder at `178-245` likewise carries state across I/O refills.
   The `count + 5 > 262144` reset inside `process()` still applies.

This trace describes the executed v1/scaling path, not the earlier discarded
grammar prototype. The current model is bytewise PPM backoff; calling it a new
neural or learned-expert context mixer would be inaccurate. PPM literature
does sometimes use "blending" for its escape-based combination of contexts.

## What is genuinely different from the comparison baselines?

**Relative to Brotli/Zstd:** these codecs rely heavily on matching and copying
repeated strings. CTX1 directly models the distribution of the next byte after
short suffixes, even if a long exact string match is unavailable. This is a
different established algorithm family, not a new family. Brotli itself also
uses context modeling and a static dictionary; it is incorrect to describe it
as doing only substring matching.

**Relative to existing PPM compressors:** the demonstrated distinctions are
the chosen fixed order, full-context count updates, aging/reset schedule,
data layout, native implementation, container and parallel/continuous options.
We have not shown that these choices outperform modern PPMd at matched memory,
order, settings, hardware and framing.

**Frame size is not context length.** Four-byte context means the immediate
suffix used as a table key. A 4 MiB frame means how much input is processed
before an externally imposed fresh model. It does not create four-megabyte
prediction keys or semantic long-term reasoning.

**Implicit learning is not free model information.** The decoder reconstructs
the statistics, so they need not be serialized as a trained-model section.
Their acquisition cost appears in escapes and inaccurate early predictions,
along with ordinary framing/termination bytes.

## What the evidence supports

The retained 4 MiB / 12-worker result is 14,287,264 physical bytes, compared
with 15,262,990 for Brotli-11 and 15,470,843 for Zstd-19 on the same
56,077,044-byte corpus: reductions of 6.39% and 7.65%. The continuous result,
14,605,686 bytes, is larger than 4 MiB framing and includes three intrinsic
capacity clears. The defaults remain 128 KiB, which yielded 16,899,379 bytes
again in this review's unmodified default run.

These are credible size measurements for the specified configurations, not
proof that the method is new. Brotli is not an entropy lower bound. Beating
it does not itself establish a theoretical breakthrough. The earlier held-out
statistics also concern comparative sizes on selected samples, not algorithm
priority or novelty.

The most important missing family comparison is **PPMd/PPMII**, for example
the PPMd implementation documented by 7-Zip. No PPMd/PPMII/PAQ/cmix benchmark
record was found in the local CSV/JSON/source/document search; the current
scoreboard confirms the comparator set. This review did not invent or run
those additional benchmarks. A result against PPMd would improve the empirical
positioning; even a win would still require an identified new mechanism to
support an algorithmic-novelty claim.
A better benchmark cannot make an already published estimator novel: it would
demonstrate the quality of this implementation or combination.

Use: **"An experimental PPM-based text compressor with a custom native
implementation, parallel framing, and measured savings on selected prose."**

Avoid: "new compression paradigm," "first dictionary-free adaptive compressor,"
"new escape estimator," "unlimited context," "Shannon-limit breakthrough,"
"state-of-the-art text compressor," or "universally better than Brotli."

The copy-ready README and short pitch are in `CONTEXT_README.md`.

## Sources and access notes

1. **Cleary and Witten (1984),** *Data Compression Using Adaptive Coding and
   Partial String Matching*, IEEE Transactions on Communications 32(4),
   396-402. [DOI](https://doi.org/10.1109/TCOM.1984.1096090).
   The original PPM lineage is corroborated by the primary Howard and Teahan
   texts read in this review.
2. **Howard (1993),** *The Design and Analysis of Efficient Lossless Data
   Compression Systems*, Brown CS-93-28.
   [University record](https://cs.brown.edu/research/pubs/techreports/reports/CS-93-28.html);
   [full thesis](https://cs.brown.edu/research/pubs/techreports/reports/93/cs93-28.pdf).
   Read table 4.1 (printed p.84/PDF p.102), section 4.3 and section 4.3.2
   (printed p.86/PDF p.104). PDF extraction reported cross-reference-object
   warnings; the recovered formulas and explanatory prose agree with Teahan.
3. **Teahan,** *Probability estimation for PPM*,
   [full-text mirror](https://cotty.16x16.com/compress/peppm.htm).
   Read the bounded-context, escape-estimation, scaling and exclusion
   discussions. The HTML conversion loses some formula typography, but its
   half-count description and Howard reference corroborate the thesis.
4. **Witten, Neal and Cleary (1987),** *Arithmetic coding for data compression*.
   [ACM record](https://cacm.acm.org/research/arithmetic-coding-for-data-compression/).
   Bibliographic/abstract search evidence was available; direct page fetch
   returned HTTP 403. Howard's accessible thesis independently describes the
   finite-precision arithmetic framework.
5. **7-Zip documentation:** [7z format](https://www.7-zip.org/7z.html)
   explicitly identifies its PPMD method as Shkarin's PPMdH with small changes.
   This identifies a missing comparator, not evidence that CTX1 matches it.
6. **RFC 8878:** [independent frames and checksum framing](https://www.rfc-editor.org/rfc/rfc8878.html#section-3.1).
7. **pbzip2 manual:** [Debian-hosted upstream manual](https://manpages.debian.org/bookworm/pbzip2/pbzip2.1.en.html),
   description and file-sizes sections: independent pieces, multi-CPU operation,
   parallel decompression, and the size penalty from splitting.
8. **RFC 7932:** [Brotli format](https://www.rfc-editor.org/rfc/rfc7932.html),
   introduction and sections 7/8: LZ77/Huffman, context modeling and dictionary.

## Verification appendix: actual execution, unchanged defaults

The command below ran before the source trace. No options were overridden.
Its temporary output paths were checked before use and removed afterward.

```powershell
$exe='.\scaling-benchmark\bin\ctx1-scale.exe'; $inputFile='.\framed-benchmark\corpus\multilingual-complete.txt'; $archive='.\scaling-benchmark\tmp\novelty-default.bin'; $restored='.\scaling-benchmark\tmp\novelty-default.txt'; if ((Test-Path -LiteralPath $archive) -or (Test-Path -LiteralPath $restored)) { throw 'Probe outputs already exist' }; & $exe encode $inputFile $archive; if ($LASTEXITCODE) { throw 'encode failed' }; & $exe decode $archive $restored; if ($LASTEXITCODE) { throw 'decode failed' }; $originalHash=(Get-FileHash -LiteralPath $inputFile -Algorithm SHA256).Hash; $restoredHash=(Get-FileHash -LiteralPath $restored -Algorithm SHA256).Hash; if ($originalHash -ne $restoredHash) { throw 'Round-trip mismatch' }; Write-Output "input_bytes=$((Get-Item -LiteralPath $inputFile).Length)"; Write-Output "archive_bytes=$((Get-Item -LiteralPath $archive).Length)"; Write-Output "roundtrip_sha256=$restoredHash"; Remove-Item -LiteralPath $archive,$restored
```

Exact output:

```text
ctx1f: encode original=56077044 frames=428 workers=12 capacity_resets=0
ctx1f: decode original=56077044 frames=428 workers=12 capacity_resets=0
input_bytes=56077044
archive_bytes=16899379
roundtrip_sha256=4D5D4124660191520581A86122061F2A8B78B4F2552E2AD308E1BF29AEF30436
```

An earlier interface-only probe ran:

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'; & .\scaling-benchmark\bin\ctx1-scale.exe 2>&1; & .\scaling-benchmark\bin\ctx1-stream.exe 2>&1; Get-ChildItem -File -Filter '*README*' | Select-Object Name
```

Exact output:

```text
ctx1f: usage: ctx1f encode|decode [--threads 1..64] [--chunk-kib 1..4096] INPUT NEW_OUTPUT
ctx1s: usage: ctx1s encode|decode INPUT NEW_OUTPUT

Name
----
FRAMED_README.md
SCALING_README.md
```

### Live before/during/after probability observation

The following is the complete `novelty_probe.py` run. It logs the real
arithmetic encoder's interval arguments, without replacing its behavior or
setting model counts manually. All model settings remain at their defaults.

```python
"""Observe the frozen model's method-D interval without changing its settings."""
from context_v1 import ArithmeticEncoder, ContextModel, compress
from native_context import NativeContext


class TracedEncoder(ArithmeticEncoder):
    intervals = None

    def interval(self, start, end, total):
        if self.intervals is not None:
            self.intervals.append((start, end, total))
        super().interval(start, end, total)


prefix = b"the c|the c|the c|the d|the "
model, coder = ContextModel(), TracedEncoder()
for symbol in prefix:
    model.process(coder, symbol)
key = tuple(b"the ")
print(f"before_history={bytes(model.history)!r}")
print(f"before_counts={dict((chr(s), n) for s, n in model.tables[key][0].items())}")
coder.intervals = []
model.process(coder, ord("c"))
print(f"during_intervals={coder.intervals}")
print(f"after_counts={dict((chr(s), n) for s, n in model.tables[key][0].items())}")
print(f"after_history={bytes(model.history)!r}")
native = NativeContext(r"scaling-benchmark\bin\scaling-core.dll")
identical = native.compress(prefix + b"c") == compress(prefix + b"c")
assert identical
print(f"python_native_identical={identical}")
```

Command:

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'; python novelty_probe.py
```

Exact output:

```text
before_history=b'the '
before_counts={'c': 3, 'd': 1}
during_intervals=[(0, 5, 8)]
after_counts={'c': 4, 'd': 1}
after_history=b'he c'
python_native_identical=True
```

Before the event the context has counts 3 and 1. During encoding, `c` receives
the interval `[0,5)` out of a total of 8. Afterward its count becomes 4 and the
rolling context becomes `he c`. The next estimate for the original `the `
context would use counts 4 and 1, not a static pretrained table.

### Source-reading tooling transcript

These commands concern reading the academic source, not changing or
benchmarking the compressor. The isolated reader was installed only after
the existing-reader check failed:

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'; python -c "import pypdf; print('pypdf_available')"
```

```text
Traceback (most recent call last):
  File "<string>", line 1, in <module>
ModuleNotFoundError: No module named 'pypdf'
```

The original dissertation was then downloaded and extracted:

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'; python -m pip install --quiet --target .\novelty-research\python-libs pypdf; if ($LASTEXITCODE) { exit $LASTEXITCODE }; Invoke-WebRequest -Uri 'https://cs.brown.edu/research/pubs/techreports/reports/93/cs93-28.pdf' -OutFile .\novelty-research\howard-1993.pdf; @'
import sys
from pathlib import Path
sys.path.insert(0,str(Path(r'novelty-research\python-libs').resolve()))
from pypdf import PdfReader
reader=PdfReader(r'novelty-research\howard-1993.pdf')
pages=[page.extract_text() for page in reader.pages]
Path(r'novelty-research\howard-1993.txt').write_text('\n'.join(f'\nPDF_PAGE_{i+1}\n{p}' for i,p in enumerate(pages)),encoding='utf-8')
print('howard_pdf_pages='+str(len(pages)))
print('half_and_escape_pages='+str([i+1 for i,p in enumerate(pages) if 'half' in p.lower() and 'escape' in p.lower()]))
'@ | python -
```

Exact output, including parser diagnostics:

```text
[notice] A new release of pip is available: 25.0.1 -> 26.3
[notice] To update, run: python.exe -m pip install --upgrade pip
Ignoring wrong pointing object 2 0 (offset 0)
Ignoring wrong pointing object 95 0 (offset 0)
Ignoring wrong pointing object 97 0 (offset 0)
Ignoring wrong pointing object 322 0 (offset 0)
Ignoring wrong pointing object 324 0 (offset 0)
Ignoring wrong pointing object 533 0 (offset 0)
Ignoring wrong pointing object 535 0 (offset 0)
Ignoring wrong pointing object 559 0 (offset 0)
Ignoring wrong pointing object 592 0 (offset 0)
Ignoring wrong pointing object 621 0 (offset 0)
Ignoring wrong pointing object 675 0 (offset 0)
Ignoring wrong pointing object 680 0 (offset 0)
Ignoring wrong pointing object 682 0 (offset 0)
Ignoring wrong pointing object 705 0 (offset 0)
Ignoring wrong pointing object 772 0 (offset 0)
Ignoring wrong pointing object 812 0 (offset 0)
Ignoring wrong pointing object 817 0 (offset 0)
Ignoring wrong pointing object 822 0 (offset 0)
Ignoring wrong pointing object 824 0 (offset 0)
Ignoring wrong pointing object 930 0 (offset 0)
Ignoring wrong pointing object 994 0 (offset 0)
Ignoring wrong pointing object 999 0 (offset 0)
Ignoring wrong pointing object 1027 0 (offset 0)
Ignoring wrong pointing object 1039 0 (offset 0)
Ignoring wrong pointing object 1044 0 (offset 0)
Ignoring wrong pointing object 1049 0 (offset 0)
Ignoring wrong pointing object 1055 0 (offset 0)
Ignoring wrong pointing object 1135 0 (offset 0)
Ignoring wrong pointing object 1140 0 (offset 0)
Ignoring wrong pointing object 1160 0 (offset 0)
Ignoring wrong pointing object 1165 0 (offset 0)
Ignoring wrong pointing object 1170 0 (offset 0)
Ignoring wrong pointing object 1175 0 (offset 0)
Ignoring wrong pointing object 1180 0 (offset 0)
Ignoring wrong pointing object 1185 0 (offset 0)
Ignoring wrong pointing object 1190 0 (offset 0)
Ignoring wrong pointing object 1195 0 (offset 0)
Ignoring wrong pointing object 1200 0 (offset 0)
Ignoring wrong pointing object 1205 0 (offset 0)
Ignoring wrong pointing object 1210 0 (offset 0)
Ignoring wrong pointing object 1215 0 (offset 0)
Ignoring wrong pointing object 1220 0 (offset 0)
Ignoring wrong pointing object 1225 0 (offset 0)
Ignoring wrong pointing object 1234 0 (offset 0)
Ignoring wrong pointing object 1239 0 (offset 0)
Ignoring wrong pointing object 1252 0 (offset 0)
Ignoring wrong pointing object 1257 0 (offset 0)
Ignoring wrong pointing object 1262 0 (offset 0)
Ignoring wrong pointing object 1267 0 (offset 0)
Ignoring wrong pointing object 1272 0 (offset 0)
Ignoring wrong pointing object 1277 0 (offset 0)
Ignoring wrong pointing object 1282 0 (offset 0)
Ignoring wrong pointing object 1289 0 (offset 0)
Ignoring wrong pointing object 1294 0 (offset 0)
Ignoring wrong pointing object 1299 0 (offset 0)
Ignoring wrong pointing object 1309 0 (offset 0)
Ignoring wrong pointing object 1314 0 (offset 0)
Ignoring wrong pointing object 1319 0 (offset 0)
Ignoring wrong pointing object 1324 0 (offset 0)
Ignoring wrong pointing object 1329 0 (offset 0)
Ignoring wrong pointing object 1334 0 (offset 0)
Ignoring wrong pointing object 1339 0 (offset 0)
Ignoring wrong pointing object 1344 0 (offset 0)
Ignoring wrong pointing object 1349 0 (offset 0)
Ignoring wrong pointing object 1354 0 (offset 0)
Ignoring wrong pointing object 1359 0 (offset 0)
Ignoring wrong pointing object 1364 0 (offset 0)
Ignoring wrong pointing object 1374 0 (offset 0)
Ignoring wrong pointing object 1379 0 (offset 0)
Ignoring wrong pointing object 1384 0 (offset 0)
Ignoring wrong pointing object 1394 0 (offset 0)
Ignoring wrong pointing object 1399 0 (offset 0)
Ignoring wrong pointing object 1407 0 (offset 0)
Ignoring wrong pointing object 1412 0 (offset 0)
Ignoring wrong pointing object 1417 0 (offset 0)
Ignoring wrong pointing object 1422 0 (offset 0)
Ignoring wrong pointing object 1427 0 (offset 0)
Ignoring wrong pointing object 1432 0 (offset 0)
Ignoring wrong pointing object 1437 0 (offset 0)
Ignoring wrong pointing object 1448 0 (offset 0)
Ignoring wrong pointing object 1453 0 (offset 0)
Ignoring wrong pointing object 1458 0 (offset 0)
Ignoring wrong pointing object 1467 0 (offset 0)
Ignoring wrong pointing object 1472 0 (offset 0)
Ignoring wrong pointing object 1477 0 (offset 0)
Ignoring wrong pointing object 1482 0 (offset 0)
Ignoring wrong pointing object 1487 0 (offset 0)
Ignoring wrong pointing object 1492 0 (offset 0)
Ignoring wrong pointing object 1497 0 (offset 0)
Ignoring wrong pointing object 1502 0 (offset 0)
Ignoring wrong pointing object 1507 0 (offset 0)
Ignoring wrong pointing object 1512 0 (offset 0)
Ignoring wrong pointing object 1517 0 (offset 0)
Ignoring wrong pointing object 1522 0 (offset 0)
Ignoring wrong pointing object 1527 0 (offset 0)
Ignoring wrong pointing object 1532 0 (offset 0)
Ignoring wrong pointing object 1537 0 (offset 0)
Ignoring wrong pointing object 1542 0 (offset 0)
Ignoring wrong pointing object 1547 0 (offset 0)
Ignoring wrong pointing object 1552 0 (offset 0)
Ignoring wrong pointing object 1557 0 (offset 0)
Ignoring wrong pointing object 1562 0 (offset 0)
Ignoring wrong pointing object 1567 0 (offset 0)
Ignoring wrong pointing object 1572 0 (offset 0)
Ignoring wrong pointing object 1577 0 (offset 0)
Ignoring wrong pointing object 1582 0 (offset 0)
Ignoring wrong pointing object 1587 0 (offset 0)
Ignoring wrong pointing object 1592 0 (offset 0)
Ignoring wrong pointing object 1597 0 (offset 0)
Ignoring wrong pointing object 1602 0 (offset 0)
Ignoring wrong pointing object 1607 0 (offset 0)
Ignoring wrong pointing object 1612 0 (offset 0)
Ignoring wrong pointing object 1617 0 (offset 0)
Ignoring wrong pointing object 1622 0 (offset 0)
Ignoring wrong pointing object 1627 0 (offset 0)
Ignoring wrong pointing object 1632 0 (offset 0)
howard_pdf_pages=116
half_and_escape_pages=[]
```

The empty preliminary keyword intersection was not treated as absence of prior
art. A subsequent text search for `PPMD` located the section and table;
the recovered PDF text has slash/font artifacts and expresses the half-count
as a fraction rather than necessarily the word "half." The relevant passages
were read directly and corroborated with Teahan's independently accessible text.

### Frozen implementation check

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'; python -c "import json; from benchmark_scaling import ROOT, OUT; from benchmark_framed import sha; f=json.loads((OUT/'freeze.json').read_text()); assert all(sha(ROOT/n)==h for n,h in f['source_sha256'].items()); assert all(sha(OUT/'bin'/n)==h for n,h in f['binary_sha256'].items()); print('frozen_source_and_binary_hashes_match=True')"
```

```text
frozen_source_and_binary_hashes_match=True
```
