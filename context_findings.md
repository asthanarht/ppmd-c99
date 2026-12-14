# v1-context generalization and a falsified v2 refinement

## Decision

**Keep `v1-context` as the official baseline. Do not promote `v2-context`.**

The context-only architecture is now a separate, frozen implementation with no grammar induction, grammar decoder, or raw-storage mode. Its probability bitstreams match the previous zero-rule, order-4 control exactly; only the four-byte format magic changed.

The full experiment contains **17 files / 2,786,566 input bytes**. v1 beats Brotli on all five prose files but loses on all twelve non-prose files. Its pooled archive size is 7.44% smaller than Brotli, but that aggregate is dominated by the large prose files. It is not evidence that v1 is a generally better text compressor.

The one-change v2 improves four of six fresh holdouts, including both server-log samples, but its **preregistered pooled held-out endpoint fails**: **259,900 bytes versus v1's 257,278**, a **2,622-byte / 1.02% regression**. The requested proof that v2 is better was not obtained. Reporting that failure, rather than retuning on the holdout, is the scientifically valid result.

## 1. Protocol and frozen v1

All eight text/source/markup members of the official Canterbury Corpus were included: `alice29.txt`, `asyoulik.txt`, `cp.html`, `fields.c`, `grammar.lsp`, `lcet10.txt`, `plrabn12.txt`, and `xargs.1`. The three binary members (`kennedy.xls`, `ptt5`, `sum`) are explicitly out of the requested text-suite scope.

The development set also includes CPython's JSON decoder, Maven's POM XML, and the same first 1,024 NGINX JSON log lines used previously. Six additional sources were assigned to the held-out set before any model scoring: a different Python source file, a C file, a different XML project, Apache logs, HDFS logs, and the complete downloaded *Pride and Prejudice* text including its Gutenberg headers. The two log files are the public Loghub 2,000-line samples.

**Paradise Lost is not fresh holdout evidence in this iteration.** Its results were already known and it is now included in the development/generalization suite. The six new files were not used to select or change v2's rule.

`context-benchmark\manifest.json` preserves every input hash, source URL or immutable Git blob, selection rule, and split. The official Canterbury archive was verified against SHA256 `f140e8a5b73d3f53198555a63bfb827889394a42f20825df33c810c3d5e3f8fb`.

The frozen v1 parameters are:

| Property | Frozen value |
|---|---|
| Alphabet / histories | Bytes 0–255; context lengths 4, 3, 2, 1, 0 |
| Probability estimator | PPM-D-style masses: seen symbol `2*c-1`; escape equals eligible distinct-symbol count; full exclusion |
| Counter updates | Every suffix table updated after each symbol; halve counts with ceiling at total 32,768 |
| State bound | 262,144 context tables; deterministic whole-model reset at the existing boundary |
| Coder | Exact integer 32-bit arithmetic intervals; counted termination plus 32 zero guard bits |
| Limits | At most 1 MiB per archive; reject larger input rather than truncating it |
| Archive | `CTX1` magic; 32-byte header including source length, bit count, and CRC32; counted coded stream |
| Adaptation | Entirely reconstructed by the decoder; no uncounted per-file model |
| Grammar / raw fallback | Neither exists |

`v1-freeze.json` records the source hash and manifest hash before this benchmark. The codec SHA256 is `3c08d6630fae3c27e1d1f61aec48c1f4e28329bf0a29a4f4a1d9d2609a58b9ca`.

### Baseline accounting

Each input is compressed independently, without a shared cross-file dictionary or learned state. The reference archives are retained under `context-benchmark\baselines`, together with hashes and versions:

* **Brotli 1.2.1:** actual CLI `brotli -q 11 -c INPUT`.
* **Zstd 1.5.7:** actual CLI `zstd -19 -q -c INPUT`, with the CLI's normal framing/checksum.
* **XZ/LZMA2:** Python's native liblzma binding, `FORMAT_XZ`, `preset=9`, `CHECK_CRC64`. These are actual `.xz` streams, not raw LZMA payloads or LZMA1 streams. An XZ executable was not required.

All reference and candidate archives were decoded and compared byte-for-byte to their input. The CSV regenerates sizes using `stat()` after checking file hashes. Every header, checksum, guard bit, and padding byte is included. Timing never substitutes for size, and entropy calculations below never substitute for archive sizes.

## 2. Complete on-disk scoreboard

All sizes are bytes. **D** means development/generalization; **H** means newly held out for v2. Smaller is better. Baselines and input files are unchanged between v1 and v2.

| Split | File | Input | v1-context | v2-context | Brotli q11 | Zstd -19 | XZ -9 |
|---|---|---:|---:|---:|---:|---:|---:|
| D | alice29.txt | 152,089 | 42,655 | 42,796 | 46,487 | 49,215 | 48,492 |
| D | asyoulik.txt | 125,179 | 39,053 | 39,234 | 42,713 | 45,141 | 44,536 |
| D | cp.html | 24,603 | 7,771 | 7,704 | 6,895 | 7,717 | 7,644 |
| D | fields.c | 11,150 | 3,086 | 3,041 | 2,717 | 3,019 | 3,028 |
| D | grammar.lsp | 3,721 | 1,279 | 1,234 | 1,125 | 1,215 | 1,292 |
| D | lcet10.txt | 426,754 | 107,139 | 107,686 | 113,416 | 121,340 | 119,500 |
| D | plrabn12.txt | 481,861 | 139,726 | 142,481 | 163,267 | 167,442 | 165,412 |
| D | xargs.1 | 4,227 | 1,694 | 1,680 | 1,464 | 1,728 | 1,812 |
| D | python-json-decoder.py | 12,525 | 3,630 | 3,643 | 3,098 | 3,470 | 3,536 |
| D | maven-pom.xml | 28,489 | 5,376 | 5,379 | 4,207 | 4,811 | 4,848 |
| D | nginx-1024.jsonl | 238,963 | 9,693 | 9,703 | 6,339 | 6,467 | 7,688 |
| H | python-html-parser.py | 17,054 | 4,400 | 4,503 | 3,848 | 4,320 | 4,332 |
| H | zstd-entropy-common.c | 13,308 | 3,607 | 3,602 | 3,023 | 3,458 | 3,496 |
| H | petclinic-pom.xml | 15,170 | 3,068 | 2,980 | 2,410 | 2,703 | 2,764 |
| H | apache-2k.log | 171,239 | 9,642 | 8,310 | 6,705 | 7,165 | 7,236 |
| H | hdfs-2k.log | 287,848 | 47,310 | 46,693 | 41,027 | 42,811 | 42,768 |
| H | pride-and-prejudice.txt | 772,386 | 189,251 | 193,812 | 219,371 | 226,032 | 223,512 |
| **All** | **17 independent archives** | **2,786,566** | **618,380** | **624,481** | **668,112** | **698,054** | **691,896** |

v1's file-level wins are **5/17 against Brotli**, **6/17 against Zstd**, and **7/17 against XZ**. The pooled v1 savings are 7.44%, 11.41%, and 10.63%, respectively. Neither the file win count nor the pooled size alone represents all use cases.

## 3. Failure diagnosis

### Worst cases, defined explicitly

* **Worst relative to Brotli:** NGINX JSON logs, v1 **52.91% larger**.
* **Worst relative to Zstd:** the same NGINX sample, v1 **49.88% larger**.
* **Worst relative to XZ across the completed suite:** Apache logs, v1 **33.25% larger**. This was discovered on the held-out evaluation and was not used for refinement.
* All three server-log inputs lose to every baseline. Source and markup also lose consistently to Brotli.

The clearest development failure is not dictionary overhead: v1 has no per-file grammar. Its fixed 32-byte header cannot explain a 3,354-byte gap to Brotli on NGINX. There were **zero model-capacity resets**, so that cold-start explanation is ruled out for this file.

### Mechanism A: field identity is lost by short suffixes

In the NGINX sample the four-byte suffix `b'": "'` occurs **6,144 times**, before values from multiple different JSON fields. The suffix `b' "re'` occurs **5,120 times**, before several different field names. These are repeated structures, but the useful distinguishing bytes lie farther back.

If `S` is the four-byte suffix and `F` is field identity available in the earlier prefix, the ideal predictive opportunity is:

$$
H(X\mid S)-H(X\mid S,F)=I(X;F\mid S).
$$

Pooling these field distributions dilutes their predictions. The empirical, stationary order-4 conditional entropy on this development sample is **63,024.70 bits**, versus **26,997.34 bits** with eight-byte histories, excluding the initial history positions. These are diagnostics, **not achievable archive sizes**: they exclude finite-sample estimation, model cost, and arithmetic framing. Nor is the stationary order-4 figure a lower bound on every adaptive order-4 algorithm, since counts can carry temporal information.

The model's actual probability assignments sum to **77,249.78 ideal bits**; the complete measured archive is **9,693 bytes**. The remaining prediction debt includes warm-up, escape probabilities, and temporal estimation. General-purpose dictionary codecs can additionally exploit long repeated substrings that this byte-local model does not directly represent.

### Mechanism B: temporal adaptation lag

For the four-byte history `b'15:1'`, the observed next bytes occur in seven long runs:

```text
0 × 123, 1 × 118, 2 × 115, 3 × 128, 4 × 123, 5 × 130, 6 × 51
```

There are **788 observations**, far below v1's 32,768-count rescaling threshold, so this table never forgets obsolete timestamp phases. After a phase change, mass remains assigned to earlier digits. This is a concrete non-stationary pattern, not a speculation based solely on file type.

v2 targets this adaptation component. It does **not** solve the missing-field-identity problem.

## 4. The single v2 change

Everything except count aging remains identical: history lengths, context membership, escape formula, coder, state cap, and 32-byte archive cost. The version magic is `CTX2`.

After incrementing a table with `d` distinct symbols, use:

$$
T(d)=
\begin{cases}
32768,&d=1,\\
\max(64,4d),&d>1.
\end{cases}
$$

At total count at least `T(d)`, replace each count `c` with `(c+1)//2`. Deterministic contexts keep v1's original aging policy, so repetitive fixed strings do not deliberately lose their accumulated confidence.

The constants and primary endpoint were recorded before any v2 measurements in `v2-freeze.json`. There was no parameter sweep, no grammar, and no subsequent adjustment after unfavorable development or held-out results. The v2 source SHA256 is `8b8190861a3133c0376b8d0630a18e1a274936457d10be7105af7b5f59df0bcf`.

### State capacity and complexity

Both versions insert exactly the same context keys and symbol records in the same order. Rescaling keeps every count positive; it does not add or delete entries. Their deterministic capacity resets therefore happen on the same input positions. v2 introduces no per-context field or history.

On the NGINX file both finish with **2,669 tables and 4,372 symbol records**. The measured reachable Python model-object graph was **1,066,751 bytes for v1** and **1,050,735 for v2**, counted once per reachable object. This is an EOF object-graph measurement, not peak process RSS. No claim of identical total process-memory usage is made.

Both retain the same bounded order-4, alphabet-256 scanning decoder complexity. Aging is amortized linear: for an ambiguous table at its normal rescaling threshold `T >= 4d`, halving reduces its total to at most `(T+d)/2`, leaving at least `(T-d)/2 >= 1.5d` increments before another threshold crossing if `d` stays fixed. A transition from deterministic to ambiguous can cause a bounded sequence of additional halvings. More frequent rescaling is nevertheless extra constant-factor work; it is not free speed.

## 5. What the refinement actually did

For `b'15:1'`, v2 reduces the sum of assigned log-loss from **2,235.71 to 717.02 bits**, saving **1,518.70 bits**. That is direct evidence that faster forgetting addresses the diagnosed timestamp lag.

But the stable mixed-field context `b'": "'` gets worse: **16,510.80 to 18,384.74 bits**, a **1,873.94-bit loss**. These measurements include all coding events for bytes following the stated history and are separate from archive scores.

For a table with total count `N` and `d` eligible symbols, the escape probability is `d/(2N)`. Halving counts without removing symbols increases escape mass and reduces effective sample size. That helps after a distribution shift but hurts stable mixtures. The main cross-field ambiguity remains, and increased uncertainty can outweigh the adaptation gain. This explains why the development NGINX archive ends up **10 bytes larger**, despite substantially better prediction of changing timestamp digits.

### Frozen held-out outcome

| Held-out file | v2 minus v1 bytes | Result |
|---|---:|---|
| Python HTML parser | +103 | Regression |
| Zstd C source | -5 | Small improvement |
| Petclinic XML | -88 | Improvement |
| Apache logs | -1,332 | Improvement |
| HDFS logs | -617 | Improvement |
| Pride and Prejudice | +4,561 | Regression |
| **Pooled primary endpoint** | **+2,622** | **Fail: v2 is 1.02% larger** |

The log improvements are real finite-file observations, but they do not justify promoting the candidate. v2 also regresses every prose file in the combined suite, including the freshly held-out novel.

### Decode cost

To reduce phase-order effects, representative decodes were repeated in randomized paired order, three pairs after one warm-up per version, on CPython 3.12.10 / Windows ARM64. Disk I/O was excluded; CRC checking and model construction were included.

| File | v1 median ms | v2 median ms | Observed overhead |
|---|---:|---:|---:|
| NGINX | 2,188.742 | 2,287.906 | +4.53% |
| Apache | 1,578.538 | 1,757.337 | +11.33% |
| Pride and Prejudice | 12,446.221 | 12,880.166 | +3.49% |

This shared-host Python timing is noisy and does not establish a precise population slowdown. It does show no observed speed benefit in these paired measurements. Preserving asymptotic complexity should not be misrepresented as preserving throughput.

## 6. What is and is not statistically conclusive

The **on-disk byte counts for these exact inputs are conclusive and reproducible**; rerunning compression does not create independent samples of language.

The wider claim is not statistically conclusive. There are only six newly held-out files, deliberately chosen rather than randomly sampled from a defined population. Related source files and log systems are not automatically independent observations. The file, not each byte or log line, is the relevant resampling unit here.

For transparency:

* v2 wins **4/6** held-out files, but loses the prespecified pooled-size endpoint.
* A two-sided paired sign test gives **p = 0.6875** under its independence/equal-sign-probability assumptions. This is descriptive here, not a basis for a universal claim.
* A paired file-level bootstrap (20,000 draws, seed 603) gives a central 95% resampling range for the pooled v2/v1 size ratio of **0.91797–1.02338**. That is a sensitivity interval of **-8.20% to +2.34%**, crossing no change. It is not a justified confidence statement about all text.
* Byte-weighted totals favor v1 versus the external baselines mainly because large prose files dominate the bytes. File-level and family-level losses must remain visible.

**Conclusion:** retain v1 as a reproducible context-only research baseline, not a general state-of-the-art replacement. Retain v2 as a documented failed promotion candidate. Claiming that this experiment proved v2 universally better would contradict its primary measurement.

## Reproduce and inspect

The codecs require Python 3.11+ and its standard library. v2 imports the frozen v1 implementation for the unchanged coder and framing.

```powershell
python .\context_v1.py .\your-text.txt --output .\your-text.v1.bin
python .\context_v2.py .\your-text.txt --output .\your-text.v2.bin
python -m unittest -v test_context_codecs
```

Each codec writes an actual archive, rereads it, performs byte-equality assertions, prints its disk size and median decode time, and writes a `.restored` file. Output paths must be new.

For the recorded experiment, the persistent local directories are:

* `context-benchmark\corpus`: exact inputs.
* `context-benchmark\archives`: 34 actual v1/v2 archives.
* `context-benchmark\baselines`: 51 native reference archives plus manifests.
* `context-benchmark\results`: per-file sizes, hashes, versions, and timing samples.
* `context-benchmark\scoreboard-final.csv`: all 17 paired results.
* `context-benchmark\analysis.json`: aggregate endpoints, diagnostics, and uncertainty.
* `context-benchmark\paired-timing.json`: paired timing order and individual observations.

The downloadable reproducibility bundle contains the authored programs and this report at its root, with manifests, freezes, scoreboards, and measurement records under `recorded`. It does not redistribute third-party source texts, reference executables, or their compressed payloads. Those input and archive files remain in the local directories above.

To rebuild in a fresh directory, `fetch_context_corpus.py` retrieves the declared sources using `curl.exe` and `gh`; verify them against the supplied manifest. Some Git blobs remain immutable, but the Gutenberg URL can change, so its digest must be compared before claiming replication. Put Brotli and Zstd on PATH, or Zstd at `context-benchmark\tools\zstd.exe`.

In a fresh extraction, obtain the corpus, compare its manifest to the recorded one, install the matching v2 freeze, and run the fixed experiment:

```powershell
python .\fetch_context_corpus.py
if ((Get-FileHash .\context-benchmark\manifest.json).Hash -ne (Get-FileHash .\recorded\manifest.json).Hash) {
    throw "Corpus changed; this is not an exact replication."
}
python .\benchmark_contexts.py freeze-v1
Copy-Item .\recorded\v2-freeze.json .\context-benchmark\v2-freeze.json
python .\benchmark_contexts.py run --version v1 --split development
python .\benchmark_contexts.py run --version v2 --split development
python .\benchmark_contexts.py run --version v1 --split held-out
python .\benchmark_contexts.py run --version v2 --split held-out
python .\benchmark_contexts.py scoreboard
python .\audit_context_results.py
python .\time_contexts.py
```

The harness refuses changed frozen codec hashes, changed split manifests, or overwriting differing artifacts. Existing recorded results are verified rather than silently replaced. `diagnose_context.py` intentionally reads only the designated development log. No code change or parameter adjustment is authorized by the benchmark results themselves.
