#ifndef _WIN32
#define _POSIX_C_SOURCE 200809L
#endif
#include <stdio.h>
#include <inttypes.h>
#include <fcntl.h>
#include <sys/stat.h>
#ifdef _WIN32
#include <io.h>
#define OPEN _open
#define CLOSE _close
#define FDOPEN _fdopen
#define OUTPUT_FLAGS (_O_WRONLY | _O_CREAT | _O_EXCL | _O_BINARY)
#define OUTPUT_MODE (_S_IREAD | _S_IWRITE)
#else
#include <unistd.h>
#define OPEN open
#define CLOSE close
#define FDOPEN fdopen
#define OUTPUT_FLAGS (O_WRONLY | O_CREAT | O_EXCL)
#define OUTPUT_MODE (S_IRUSR | S_IWUSR)
#endif
#include "context_scaling_core.c"

#define IO_SIZE 65536u
#define STREAM_LIMIT (UINT64_MAX / 128u - 1u)

typedef struct {
    uint32_t table[256], value;
} CRC;

typedef struct {
    FILE *file;
    CRC crc;
    uint64_t bytes;
} Sink;

typedef struct {
    FILE *file;
    CRC crc;
    uint8_t buffer[IO_SIZE], tail[5];
    uint64_t base, loaded, remaining;
    size_t used, tail_count;
} Source;

static void crc_init(CRC *c) {
    unsigned i, j;
    c->value = UINT32_MAX;
    for (i = 0; i < 256; ++i) {
        uint32_t x = i;
        for (j = 0; j < 8; ++j)
            x = (x >> 1) ^ (UINT32_C(0xedb88320) & (0u - (x & 1u)));
        c->table[i] = x;
    }
}

static void crc_update(CRC *c, const uint8_t *data, size_t size) {
    size_t i;
    for (i = 0; i < size; ++i)
        c->value = c->table[(c->value ^ data[i]) & 255] ^ (c->value >> 8);
}

static int fail(const char *text) {
    fprintf(stderr, "ctx1s: %s\n", text);
    return 0;
}

static int write_all(FILE *f, const void *data, size_t size) {
    return fwrite(data, 1, size, f) == size ? 1 : fail("output write failed");
}

static int read_all(FILE *f, void *data, size_t size) {
    return fread(data, 1, size, f) == size ? 1 :
        fail(ferror(f) ? "input read failed" : "truncated stream");
}

static int flush_encoded(void *opaque, const uint8_t *data, size_t size) {
    Sink *s = (Sink *)opaque;
    if (!write_all(s->file, data, size)) return 0;
    crc_update(&s->crc, data, size);
    s->bytes += size;
    return 1;
}

static int load_source(Source *s, int *error) {
    size_t n, take, keep;
    if (!s->remaining) { *error = CTX_FORMAT; return 0; }
    n = s->remaining < IO_SIZE ? (size_t)s->remaining : IO_SIZE;
    if (fread(s->buffer, 1, n, s->file) != n) {
        *error = ferror(s->file) ? CTX_IO : CTX_FORMAT;
        return 0;
    }
    s->base = s->loaded;
    s->loaded += n;
    s->remaining -= n;
    s->used = n;
    crc_update(&s->crc, s->buffer, n);
    take = n < 5 ? n : 5;
    keep = s->tail_count < 5 - take ? s->tail_count : 5 - take;
    memmove(s->tail, s->tail + s->tail_count - keep, keep);
    memcpy(s->tail + keep, s->buffer + n - take, take);
    s->tail_count = keep + take;
    return 1;
}

static unsigned source_byte(void *opaque, uint64_t offset, int *error) {
    Source *s = (Source *)opaque;
    if (*error) return 0;
    if (offset < s->base || offset >= s->base + s->used) {
        if (offset != s->loaded || !load_source(s, error)) {
            if (!*error) *error = CTX_FORMAT;
            return 0;
        }
    }
    return s->buffer[(size_t)(offset - s->base)];
}

static int encode_stream(FILE *in, FILE *out, uint64_t *n,
                         uint64_t *bits, uint64_t *resets) {
    uint8_t raw[IO_SIZE], coded[IO_SIZE], header[64] = {0}, footer[32] = {0};
    Model model;
    Arithmetic a;
    CRC crc;
    Sink sink;
    int ok = 0;
    memset(&a, 0, sizeof(a));
    memset(&sink, 0, sizeof(sink));
    sink.file = out;
    crc_init(&sink.crc); crc_init(&crc);
    if (!write_all(out, header, sizeof(header))) return 0;
    if (!model_init(&model, CTX_LIMIT)) return fail("model allocation failed");
    a.high = UINT32_MAX;
    a.writer.dst = coded;
    a.writer.capacity = sizeof(coded);
    a.writer.flush = flush_encoded;
    a.writer.io = &sink;
    for (;;) {
        size_t i, got = fread(raw, 1, sizeof(raw), in);
        if (ferror(in)) { fail("input read failed"); goto done; }
        if (!got) break;
        if (got > STREAM_LIMIT - *n) { fail("stream counter limit exceeded"); goto done; }
        *n += got;
        crc_update(&crc, raw, got);
        for (i = 0; i < got; ++i) {
            unsigned symbol = raw[i];
            int status = process(&model, &a, &symbol, 0);
            if (status) { fail(ctx_error_name(status)); goto done; }
        }
    }
    ++a.pending;
    emit(&a, a.low >= QUARTER);
    write_run(&a.writer, 0, 32);
    if (a.writer.width)
        write_byte(&a.writer, a.writer.accumulator << (8 - a.writer.width));
    if (a.writer.error || !flush_encoded(&sink, coded, a.writer.used)) {
        fail("arithmetic payload write failed"); goto done;
    }
    *bits = a.writer.bits;
    *resets = model.resets;
    if (sink.bytes != (*bits + 7) / 8) { fail("payload size mismatch"); goto done; }
    memcpy(footer, "END3", 4); put32(footer + 4, 32);
    put64(footer + 8, *n); put64(footer + 16, sink.bytes);
    put32(footer + 24, sink.crc.value ^ UINT32_MAX);
    put32(footer + 28, crc32_bytes(footer, 28));
    if (!write_all(out, footer, sizeof(footer))) goto done;
    memcpy(header, "CTX1", 4); header[4] = 3; header[5] = 4; header[6] = 64;
    put64(header + 8, *n); put64(header + 16, *bits);
    put32(header + 24, crc.value ^ UINT32_MAX);
    put32(header + 60, crc32_bytes(header, 60));
    if (fseek(out, 0, SEEK_SET)) { fail("cannot backpatch stream header"); goto done; }
    if (!write_all(out, header, sizeof(header))) goto done;
    ok = 1;
done:
    model_free(&model);
    return ok;
}

static int decode_stream(FILE *in, FILE *out, uint64_t *n,
                         uint64_t *bits, uint64_t *resets) {
    uint8_t header[64], footer[32], raw[IO_SIZE], zero[32] = {0};
    Model model;
    Arithmetic a;
    Source source;
    CRC crc;
    uint64_t i, payload_bytes, tail = 0;
    size_t used = 0;
    unsigned padding;
    int ok = 0;
    if (!read_all(in, header, sizeof(header))) return 0;
    *n = get64(header + 8); *bits = get64(header + 16);
    if (memcmp(header, "CTX1\3\4\100\0", 8) || *n > STREAM_LIMIT ||
        *bits < 34 || *bits > *n * 128 + 64 || memcmp(header + 28, zero, 32) ||
        get32(header + 60) != crc32_bytes(header, 60))
        return fail("invalid stream header or size");
    payload_bytes = (*bits + 7) / 8;
    memset(&a, 0, sizeof(a));
    memset(&source, 0, sizeof(source));
    source.file = in;
    source.remaining = payload_bytes;
    crc_init(&source.crc); crc_init(&crc);
    if (!model_init(&model, CTX_LIMIT)) return fail("model allocation failed");
    a.high = UINT32_MAX;
    a.reader.bits = *bits;
    a.reader.byte_at = source_byte;
    a.reader.io = &source;
    a.code = read_bits(&a.reader, 32);
    for (i = 0; i < *n; ++i) {
        unsigned symbol = 0;
        int status = process(&model, &a, &symbol, 1);
        if (status) { fail(ctx_error_name(status)); goto done; }
        raw[used++] = (uint8_t)symbol;
        if (used == sizeof(raw)) {
            crc_update(&crc, raw, used);
            if (!write_all(out, raw, used)) goto done;
            used = 0;
        }
    }
    if (a.reader.error) { fail(ctx_error_name(a.reader.error)); goto done; }
    crc_update(&crc, raw, used);
    if (!write_all(out, raw, used)) goto done;
    while (source.remaining)
        if (!load_source(&source, &a.reader.error)) {
            fail(ctx_error_name(a.reader.error)); goto done;
        }
    if (source.tail_count != 5) { fail("missing guard bytes"); goto done; }
    for (used = 0; used < 5; ++used) tail = (tail << 8) | source.tail[used];
    padding = (unsigned)((8 - (*bits & 7)) & 7);
    if (tail & (((uint64_t)1 << (32 + padding)) - 1)) {
        fail("nonzero guard or padding bits"); goto done;
    }
    if (!read_all(in, footer, sizeof(footer))) goto done;
    if (memcmp(footer, "END3", 4) || get32(footer + 4) != 32 ||
        get64(footer + 8) != *n || get64(footer + 16) != payload_bytes ||
        get32(footer + 24) != (source.crc.value ^ UINT32_MAX) ||
        get32(footer + 28) != crc32_bytes(footer, 28) ||
        get32(header + 24) != (crc.value ^ UINT32_MAX)) {
        fail("footer, payload or original CRC mismatch"); goto done;
    }
    if (fgetc(in) != EOF || ferror(in)) { fail("trailing data or read failure"); goto done; }
    *resets = model.resets;
    ok = 1;
done:
    model_free(&model);
    return ok;
}

int main(int argc, char **argv) {
    FILE *in, *out;
    uint64_t n = 0, bits = 0, resets = 0;
    int decoding, fd, ok;
    if (argc != 4 || (strcmp(argv[1], "encode") && strcmp(argv[1], "decode"))) {
        fail("usage: ctx1s encode|decode INPUT NEW_OUTPUT");
        return 2;
    }
    decoding = !strcmp(argv[1], "decode");
    in = fopen(argv[2], "rb");
    if (!in) { perror("input"); return 2; }
    fd = OPEN(argv[3], OUTPUT_FLAGS, OUTPUT_MODE);
    if (fd < 0) { perror("new output"); fclose(in); return 2; }
    out = FDOPEN(fd, "wb");
    if (!out) {
        perror("output stream"); CLOSE(fd); fclose(in);
        if (remove(argv[3])) perror("remove partial output");
        return 2;
    }
    ok = decoding ? decode_stream(in, out, &n, &bits, &resets) :
                    encode_stream(in, out, &n, &bits, &resets);
    if (fclose(in)) { perror("input close"); ok = 0; }
    if (fclose(out)) { perror("output close"); ok = 0; }
    if (!ok) {
        if (remove(argv[3])) perror("remove partial output");
        return 1;
    }
    fprintf(stderr, "ctx1s: %s original=%" PRIu64 " bits=%" PRIu64
            " workers=1 capacity_resets=%" PRIu64 "\n",
            decoding ? "decode" : "encode", n, bits, resets);
    return 0;
}
