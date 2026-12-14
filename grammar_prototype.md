# GCX1: a measured grammar/context prototype

## Result, not a breakthrough claim

The requested archive-size target was reached. With 16 grammar rules and context order 4, `alice29.txt` produced an actual **43,330-byte `.bin`**, versus **46,487 bytes** for `brotli -q 11` and **49,215 bytes** for `zstd -19`. That is 6.79% smaller than Brotli.

**The grammar did not cause the win.** The same context coder with grammar induction disabled produced **42,655 bytes**. On the held-out text the same ordering persisted. The evidence supports a context-modeling ratio win over these two fast-decode compressor families, not a novel grammar breakthrough or a win over text-compression specialists. Decoding takes seconds in this Python implementation, not milliseconds comparable to native Zstd.

## Run immediately

Python 3.11+; no packages, external dictionary, compression library, or executable is needed by `grammar_context.py`.

```powershell
python .\grammar_context.py .\alice29.txt --output .\alice.bin --rules 16 --order 4
python .\grammar_context.py .\another-book.txt --output .\another.bin --rules 16 --order 4
```

The script writes the archive, reads that file back, decodes it three times, asserts byte equality after each decode, writes `ARCHIVE.bin.restored`, and reports the median decode time and `Path.stat().st_size`. Output paths must be new. Decoding includes header/grammar parsing, model reconstruction, expansion, and CRC checking, but excludes disk I/O. Inputs are limited to **1 MiB** in this research format; it rejects larger inputs rather than silently truncating them.

The final standalone Alice run printed:

```text
input_bytes=152089 rules=16 tokens=119250
header_bytes=32 grammar_bits=286 grammar_bytes=36 coded_bits=346092 coded_bytes=43262
bin_bytes=43330 encode_ms=3142.295 decode_ms=2486.951 repeats=3 roundtrip=OK
archive=grammar-benchmark\alice-final.bin
restored=grammar-benchmark\alice-final.bin.restored
```

Elapsed times vary with machine load. This run used CPython 3.12.10 on Windows ARM64.

There is **no raw-storage mode at all**, including for random noise. Such inputs may expand. `--rules 0` is an ablation that still entropy-codes every input byte; it is not raw fallback.

## Induced grammar and exact overhead

Terminals are byte IDs 0–255. At induction step `i`, count adjacent token pairs, choose the most frequent pair (lexicographically smallest on ties), and replace its nonoverlapping occurrences left-to-right with token `256+i`. Stop at the requested rule limit or if the selected pair has fewer than three actual replacements. This is a bounded, offline Re-Pair-style variant: overlapping occurrence counts rank the candidates, but actual replacement counts decide eligibility. It does not claim optimal grammar induction.

Each rule is exactly a binary production `(left, right)`, with both IDs strictly below `256+i`. The decoder receives the rules; it never searches for pairs. Using backward-only references also makes the grammar acyclic.

For rule `i` starting at zero, each child fits in:

$$
w_i=\lceil \log_2(256+i)\rceil.
$$

Consequently, a dictionary with `R` rules consumes **exactly**:

$$
G(R)=2\sum_{i=0}^{R-1}w_i
\quad\text{bits},\qquad
D(R)=\lceil G(R)/8\rceil
\quad\text{bytes}.
$$

There are no rule delimiters or extra per-rule IDs: the rule number defines its ID and field width. With 16 rules, rule zero uses two 8-bit children, and the next 15 each use two 9-bit children:

$$
G(16)=16+15(18)=286\text{ bits};\qquad D(16)=36\text{ bytes}.
$$

Let `C` be the stored arithmetic bit count, including termination and its 32 zero guard bits. The entire archive length is exactly:

$$
32+\lceil G(R)/8\rceil+\lceil C/8\rceil.
$$

On Alice this is **32 + 36 + 43,262 = 43,330 bytes**. This charges both padding regions, the CRC, input length, token count, rule count, and model order. The dictionary is small; however, changing the token alphabet can make prediction worse. A small dictionary is not proof of an incremental grammar gain.

For an actual grammar improvement over the context-only control, its coded-byte reduction must exceed `D(R)`; the common header cancels. Here the grammar's coded stream was **639 bytes larger**, and its dictionary added another **36 bytes**, for a total **675-byte loss**. Do not describe that as “the grammar beat Brotli.”

## Context coding: no hidden probability table

The transformed token alphabet is `0..255+R`. An integer-only adaptive context coder uses histories up to the configured order `H`, with PPM-D-style escape probabilities and full symbol exclusion. It starts with empty tables; all decoder updates are driven exclusively by already-decoded tokens. No file-trained probabilities are supplied out of band.

For each token:

1. Before coding it, clear all probability tables if the number of tables plus `H+1` would exceed 262,144. Keep the token history.
2. Visit suffix histories from longest available through order zero. An unobserved table or a table with no unexcluded symbols incurs no coding event.
3. For each eligible symbol with raw occurrence count `c`, assign integer mass `2c-1`. Assign the escape an integer mass equal to the number of eligible distinct symbols. Arrange symbols in first-observation order within that table, with escape last.
4. If the symbol is absent, encode escape and exclude all symbols in that table before backing off. If every context escapes, use a uniform distribution over remaining alphabet IDs in ascending numeric order.
5. After coding/decoding the token, increment its raw count in **every available suffix context**, not just the successful context. When a table's raw-count total reaches 32,768, replace each count by `(c+1)//2`, retaining insertion order. Append the token to the bounded history.

The arithmetic coder has an inclusive 32-bit `[low, high]` interval and uses exact integer divisions. For cumulative frequencies `[a,b)` out of `t`, it narrows an old interval of width `w` to `[low + floor(w*a/t), low + floor(w*b/t)-1]`, then performs the half/quarter-interval renormalization implemented in the script. Its final underflow resolution is followed by 32 zero guard bits, which are included in `C`. There is no floating point on the compression or decompression path; floats appear only in timing.

## Exact GCX1 layout

All multibyte header integers are little-endian. Grammar and arithmetic bit streams are MSB-first within each byte, with low-order zero padding at their byte boundaries.

| Offset | Length | Field |
|---|---:|---|
| 0 | 4 | ASCII `GCX1` |
| 4 | 1 | Context order, 0–6 |
| 5 | 1 | Reserved flags, must be zero |
| 6 | 2 | Rule count `R`, 0–1,024 |
| 8 | 8 | Original byte count, at most 1,048,576 |
| 16 | 8 | Top-level token count |
| 24 | 4 | Arithmetic bit count `C`, including termination/guard |
| 28 | 4 | IEEE CRC32 of the original bytes (`binascii.crc32`) |
| 32 | `ceil(G(R)/8)` | Binary rule children, in induction order |
| next | `ceil(C/8)` | Arithmetic-coded top-level tokens |
| end | 0 | Exact physical EOF; additional bytes are rejected |

The token count terminates arithmetic decoding, so no extra end-of-sequence token is necessary. A decoded nonterminal expands with an explicit stack: push right, then left. Every reachable leaf is an original byte. Nothing is normalized or converted through Unicode text.

The decoder checks limits, child references, padding, guard bits, exact file size, expanded output length, and CRC. CRC32 detects accidental corruption; it is **not authentication**. Integer-only definitions make the format portable, but native cross-architecture implementations have not been independently built. For a native port, use wide enough intermediates for arithmetic-coder products.

## Complexity and honest limitations

Let `N` be input/output byte count, `R` rule count, `T` remaining tokens, `A=256+R`, and `H` context order.

* The deliberately simple pair-counter induction takes expected `O(RN)` time and `O(N+R)` space.
* Context encode/decode costs at most `O(T(H+1)(A+H))` time for this scanning implementation. Grammar expansion is `O(N)` in addition, because the binary expansion trees have at most twice as many visited nodes as emitted leaves.
* There are at most 262,144 probability tables. Sparse symbol records number at most `min((H+1)T, 262144*A)`; Python objects add substantial overhead. The output and induction token arrays also occupy memory. No low-RAM claim is made.
* With the format's fixed bounds, decoding is linear in file length; that is **not** equivalent to “blazingly fast.” It performs adaptive model work for every token.

The 16-rule bound keeps dictionary transmission tiny, but this experiment does not solve general minimum-description-length grammar selection. The correct conclusion from the ablation is that this particular grammar stage should not be credited with a compression gain.

## Evaluation protocol and scoreboard

Only *As You Like It* (`asyoulik.txt`) selected settings. The preregistered grid was rule caps `{16,64,128}` crossed with context orders `{4,5}`. The smallest complete grammar archive selected **16 / 4**. A zero-rule control was measured but was not eligible to replace the requested grammar experiment.

`frozen.json` records those settings and the codec's SHA256 **before** the new model was evaluated on *Paradise Lost* (`plrabn12.txt`). Alice was already exposed before this protocol, so it remains diagnostic, not held-out. Grammar induction on each evaluation file is legitimate per-file adaptation: every induced rule is charged inside that archive.

| Role | File | Original bytes | GCX1 grammar | Context-only control | Brotli q11 | Zstd -19 | GCX1 decode, median ms |
|---|---|---:|---:|---:|---:|---:|---:|
| Development | `asyoulik.txt` | 125,179 | 40,317 | **39,053** | 42,713 | 45,141 | 2,957.348 |
| Held-out | `plrabn12.txt` | 481,861 | 143,087 | **139,726** | 163,267 | 167,442 | 4,908.266 |
| Diagnostic | `alice29.txt` | 152,089 | 43,330 | **42,655** | 46,487 | 49,215 | 2,595.157 |

Timings are medians of three in-memory decodes, not a comparison with native-baseline speed. The standalone Alice timing above is a separate run. The held-out ratio gain over Brotli is **12.36%**, but removing grammar improves the held-out archive by a further **3,361 bytes**.

All final baseline sizes come from CLI files: Brotli 1.2.1 `-q 11 -c INPUT`, and official Zstd 1.5.7 `-19 -q -c INPUT`. Both baselines were decoded and compared to their input. The missing Zstd executable was downloaded as the official portable Windows release, without a system-wide installation. Preliminary native-library/standard-input checks are preserved separately in `baselines-library-check`; they are not the authoritative scoreboard. In particular, the regular-file Brotli development baseline is one byte larger than its preliminary standard-input version.

`grammar-benchmark\baselines` retains all six final baseline files and source/version/hash manifests. `scoreboard.csv` is generated by verifying hashes and calling `stat()` on the actual archives, not by using predicted entropy or payload-only sizes.

### Reproduce the full protocol

With the three source files in a fresh `grammar-benchmark` directory, and `brotli` and `zstd` on PATH (or the latter at `grammar-benchmark\tools\zstd.exe`):

```powershell
python .\benchmark_texts.py dev --root .\grammar-benchmark
python .\benchmark_texts.py test --root .\grammar-benchmark
python .\benchmark_texts.py scoreboard --root .\grammar-benchmark
python -m unittest -v test_grammar_context
```

Development refuses to overwrite an existing freeze. Evaluation rejects changes to the frozen codec or development data. Use a fresh directory for an independent timing rerun rather than rewriting the recorded run. Tests cover exact serialization accounting, empty/repeated/noisy/binary/Unicode-byte inputs, context rescaling/reset, malformed headers, forward references, guard and checksum errors, and CLI overwrite protection.

Sources: [Canterbury Corpus](https://corpus.canterbury.ac.nz/descriptions/) and its byte-identical [Snappy test-data mirror](https://github.com/google/snappy/tree/main/testdata). The fetched Git blob IDs and input SHA256 hashes are:

| File | Git blob | SHA256 |
|---|---|---|
| `alice29.txt` | `703365523b944b721362a0fdf7a8255b313e9dd6` | `7467306ee0feed4971260f3c87421154a05be571d944e9cb021a5713700c38f0` |
| `asyoulik.txt` | `88dc7b60fe2afeeedd1ba1bb5d4229b17b29b041` | `eaa3526fe53859f34ecdf255712f9ecf0b2c903451d4755b2edaa2e2599cb0fc` |
| `plrabn12.txt` | `34088b82cd029bcd3b6b0d1adc956f95734699a9` | `07e2e0b461af78c7c647cb53dab39de560198e16f799b4516eccf0fbd69f764c` |

**Bottom line:** a genuine on-disk ratio win against the requested baselines, including one frozen held-out evaluation; no raw fallback; no uncounted dictionary; no evidence of a new grammar-compression breakthrough.
