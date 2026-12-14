# Licensing and external material

`LICENSE` and `NOTICE` apply to this project's original source, documentation,
research records and original examples. They do not apply to third-party
works referenced by a URL, measured by a benchmark, or downloaded by a script.

## Material deliberately not redistributed

| Material | Provenance / acquisition |
|---|---|
| Canterbury corpus and additional source-code/log fixtures | `fetch_context_corpus.py`, `context-benchmark/manifest.json`, `benchmark_texts.py` |
| Project Gutenberg works and translations | `prose_protocol.json`, `fetch_prose_corpus.py`, `prose-benchmark/sources/*.json` |
| Complete-book corpus | `prepare_framed_corpus.py`, `framed-benchmark/corpus-members.json`, `framed-benchmark/sources/*.json` |
| RFC plaintext samples | `prose_protocol.json`, official RFC Editor URLs in the source metadata |
| Brotli, Zstd and XZ implementations/binaries | Acquire from their respective upstream projects |
| Zig/compiler and baseline build trees | Acquire separately; compiler distributions are not part of this source repository |

Full source texts and compressed/restored copies are omitted together: a
compressed copy has the same underlying redistribution concerns as its input.
Project Gutenberg availability does not establish worldwide public-domain
status. Some corpus samples are third-party source code or server-log records,
not prose owned by this project. The scripts do not grant redistribution
rights, and users must inspect upstream terms before downloading or sharing.

`publication-manifest.json` identifies the retained local artifacts by size and
SHA256 so independently acquired files can be compared exactly. Metadata files
inside `sources` are included; the downloaded text bodies are not.

The C99 Zstd comparison driver is original project code, but requires the
external Zstd library to build. It is not a replacement or relicensing of that
library. No compiler runtimes or prebuilt executable distributions are shipped.

## Academic lineage

- Cleary and Witten (1984), Prediction by Partial Matching:
  <https://doi.org/10.1109/TCOM.1984.1096090>.
- Howard (1993), method-D probability estimation, Table 4.1 and section 4.3.2:
  <https://cs.brown.edu/research/pubs/techreports/reports/CS-93-28.html>.
- Teahan, probability estimation and exclusion in PPM:
  <https://cotty.16x16.com/compress/peppm.htm>.
- Witten, Neal and Cleary (1987), arithmetic coding:
  <https://cacm.acm.org/research/arithmetic-coding-for-data-compression/>.

These are references to mathematical techniques, not assertions that this
repository imports their source code. The implemented estimator is established
prior art. PPM method D and Shkarin's modern PPMd are not interchangeable names.

## Publication transformations

Original project `.c` and `.py` files are copied byte-for-byte, including
historical intermediate versions. Personal machine path prefixes in textual
reports/logs/JSON records are replaced by `$WORKSPACE` or `$HOME`. Numerical
measurements are unchanged. Both pre-publication and published hashes are
recorded; a redacted file is not claimed to have its old digest.

The build helper, standalone publication tests, original examples, repository
documentation and CI workflow are new publication tooling, not part of the
frozen historical codec. No historical benchmark has been rerun and silently
substituted with results from that tooling.
