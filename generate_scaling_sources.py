"""Reproducible, checked boundary/I/O adaptations of the two frozen C sources."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).parent
OUT = ROOT / "scaling-benchmark"


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"source anchor not unique: {old[:100]!r}")
    return text.replace(old, new, 1)


def function(text, name):
    marker = text.index(name + "(")
    begin = text.index("{", marker)
    depth = 1
    end = begin + 1
    while depth:
        depth += (text[end] == "{") - (text[end] == "}")
        end += 1
    return text[begin:end]


def main():
    original = (ROOT / "context_v1_native.c").read_bytes()
    framed = (ROOT / "context_v1_framed.c").read_bytes()
    assert hashlib.sha256(original).hexdigest() == "6bd6b371050910e3a8b03f0471ce54c1055d3702be963a8ecd673744aadf4059"
    assert hashlib.sha256(framed).hexdigest() == "9c1b59d3364fc178cded6444235b5f502d22f8a6aba5b9362df2813e74665764"
    frozen = original.decode().replace("\r\n", "\n")
    core = frozen
    core = replace_once(core, "#define CTX_LIMIT 1048576u", "#define CTX_LIMIT 4194304u")
    core = replace_once(core, "CTX_MEMORY, CTX_CHECKSUM };", "CTX_MEMORY, CTX_CHECKSUM, CTX_IO };")
    core = replace_once(core, "    int error;\n} Model;", "    uint64_t resets;\n    int error;\n} Model;")
    core = replace_once(core, "    uint32_t bits;\n    unsigned accumulator, width;",
                        "    uint64_t bits;\n    int (*flush)(void *, const uint8_t *, size_t);\n    void *io;\n    unsigned accumulator, width;")
    core = replace_once(core, "    uint32_t bits, position;",
                        "    uint64_t bits, position;\n    unsigned (*byte_at)(void *, uint64_t, int *);\n    void *io;")
    core = replace_once(core, "    uint32_t low, high, code, pending;",
                        "    uint32_t low, high, code;\n    uint64_t pending;")
    core = replace_once(core, "        w->error = CTX_OUTPUT;\n        return;",
                        "        if (!w->flush || !w->flush(w->io, w->dst, w->used)) {\n"
                        "            w->error = w->flush ? CTX_IO : CTX_OUTPUT;\n"
                        "            return;\n        }\n        w->used = 0;")
    core = replace_once(core, "static void write_run(Writer *w, unsigned bit, uint32_t count)",
                        "static void write_run(Writer *w, unsigned bit, uint64_t count)")
    core = replace_once(core, "static unsigned read_bit(Reader *r) {\n    uint32_t p",
                        "static unsigned reader_byte(Reader *r, uint64_t byte) {\n"
                        "    return r->byte_at ? r->byte_at(r->io, byte, &r->error) :\n"
                        "                        r->src[(size_t)byte];\n}\n\n"
                        "static unsigned read_bit(Reader *r) {\n    uint64_t p")
    core = replace_once(core, "r->src[p >> 3]", "reader_byte(r, p >> 3)")
    core = replace_once(core, "r->src[r->position >> 3]", "reader_byte(r, r->position >> 3)")
    core = replace_once(core, "static void model_reset(Model *m) {",
                        "static void model_reset(Model *m) {\n    ++m->resets;")
    core = core.replace("input exceeds 1 MiB", "input exceeds 4 MiB")
    core = replace_once(core, '    case CTX_CHECKSUM: return "CRC32 mismatch";',
                        '    case CTX_CHECKSUM: return "CRC32 mismatch";\n'
                        '    case CTX_IO: return "stream I/O error";')
    core = replace_once(core, "    Reader guard;", "    Reader guard = {0};")
    core = replace_once(core, "put32(dst + 24, a.writer.bits);",
                        "put32(dst + 24, (uint32_t)a.writer.bits);")
    for mode in ("compress", "decompress"):
        start = core.index(f"CTX_API int ctx_{mode}_block(")
        begin = core.index("{", start)
        old_body = function(core, f"ctx_{mode}_block")
        signature = core[start:begin].replace(f"ctx_{mode}_block(", f"ctx_{mode}_block_stats(")
        signature = signature.replace("size_t *written)", "size_t *written, uint64_t *resets)")
        new_body = replace_once(old_body, "    *written = 0;",
                                "    *written = 0;\n    if (resets) *resets = 0;")
        new_body = replace_once(new_body, "    model_free(&model);",
                                "    if (resets) *resets = model.resets;\n    model_free(&model);")
        core = core[:start] + signature + new_body + core[begin + len(old_body):]
    core += """

CTX_API int ctx_compress_block(const uint8_t *src, size_t size,
                               uint8_t *dst, size_t capacity, size_t *written) {
    return ctx_compress_block_stats(src, size, dst, capacity, written, NULL);
}

CTX_API int ctx_decompress_block(const uint8_t *src, size_t size,
                                 uint8_t *dst, size_t capacity, size_t *written) {
    return ctx_decompress_block_stats(src, size, dst, capacity, written, NULL);
}
"""
    untouched = ("model_init", "context_id", "append_symbol", "update_context", "excluded",
                 "process", "emit", "encode_renormalize", "encode_interval",
                 "decode_target", "decode_renormalize", "decode_interval")
    hashes = {}
    for name in untouched:
        before, after = function(frozen, name), function(core, name)
        assert before == after, name
        hashes[name] = hashlib.sha256(before.encode()).hexdigest()
    old_reset = function(frozen, "model_reset")
    assert function(core, "model_reset").replace("\n    ++m->resets;", "", 1) == old_reset
    core = "/* GENERATED by generate_scaling_sources.py; do not hand-edit. */\n" + core
    cli = framed.decode().replace("\r\n", "\n")
    cli = replace_once(cli, '#include "context_v1_native.c"', '#include "context_scaling_core.c"')
    cli = replace_once(cli, "    int decoding, status, busy, stop;",
                       "    uint64_t model_resets;\n    int decoding, status, busy, stop;")
    cli = replace_once(cli, "    unsigned count;\n} Pool;",
                       "    unsigned count;\n    uint64_t resets;\n} Pool;")
    cli = cli.replace("ctx_decompress_block(w->", "ctx_decompress_block_stats(w->")
    cli = cli.replace("ctx_compress_block(w->", "ctx_compress_block_stats(w->")
    assert cli.count("w->output_capacity, &w->output_size);") == 2
    cli = cli.replace("w->output_capacity, &w->output_size);",
                      "w->output_capacity, &w->output_size, &w->model_resets);")
    cli = replace_once(cli, "    if (w->status) { fail(ctx_error_name(w->status)); return 0; }",
                       "    if (w->status) { fail(ctx_error_name(w->status)); return 0; }\n"
                       "    if (!add_count(&p->resets, w->model_resets)) return 0;")
    assert cli.count("uint64_t *original, uint64_t *frames)") == 2
    cli = cli.replace("uint64_t *original, uint64_t *frames)",
                      "uint64_t *original, uint64_t *frames, uint64_t *resets)")
    assert cli.count("    *frames = submitted;") == 2
    cli = cli.replace("    *frames = submitted;", "    *frames = submitted;\n    *resets = pool.resets;")
    cli = cli.replace('h[4] = 1;', 'h[4] = 2;')
    cli = cli.replace(r'"CTX1\1\0\40\0"', r'"CTX1\2\0\40\0"')
    cli = cli.replace("uint64_t original = 0, frames = 0;",
                      "uint64_t original = 0, frames = 0, resets = 0;")
    cli = cli.replace('number(argv[i + 1], 1024, &kib)', 'number(argv[i + 1], 4096, &kib)')
    cli = cli.replace('&original, &frames)', '&original, &frames, &resets)')
    cli = cli.replace(' " workers=%u\\n",', ' " workers=%u capacity_resets=%" PRIu64 "\\n",')
    cli = cli.replace('original, frames, threads);', 'original, frames, threads, resets);')
    cli = cli.replace('--chunk-kib 1..1024', '--chunk-kib 1..4096')
    cli = "/* GENERATED by generate_scaling_sources.py; framing version 2. */\n" + cli
    (ROOT / "context_scaling_core.c").write_text(core, encoding="utf-8", newline="\n")
    (ROOT / "context_scaling_framed.c").write_text(cli, encoding="utf-8", newline="\n")
    OUT.mkdir(exist_ok=True)
    (OUT / "math-invariance.json").write_text(json.dumps({
        "frozen_core_sha256": hashlib.sha256(original).hexdigest(),
        "frozen_framed_sha256": hashlib.sha256(framed).hexdigest(),
        "unchanged_function_bodies": hashes,
        "normalization": "CRLF converted to LF before comparing function bodies",
        "model_reset": "only a diagnostic counter added; clearing policy and history retention unchanged",
        "other_changes": "4 MiB block guard; 64-bit bit/pending counters; optional bounded byte I/O callbacks; stats output; zero-initialized guard reader; framing version 2"
    }, indent=2) + "\n")


if __name__ == "__main__":
    main()
