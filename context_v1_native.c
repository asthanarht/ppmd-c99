/* Bit-exact frozen CTX1 implementation. C99 + the platform C runtime.
   Independent snapshot of the verified CTX2 native implementation: CTX1 magic
   and fixed 32768-count aging are the only codec-semantic differences.
   Buffers must not overlap. Functions return a status and set *written to zero
   on failure. No shared mutable state: separate calls are thread-safe. */
#include <stdint.h>
#include <stddef.h>
#include <stdlib.h>
#include <string.h>

#if defined(_WIN32)
#define CTX_API __declspec(dllexport)
#else
#define CTX_API
#endif

#define CTX_LIMIT 1048576u
#define TABLE_LIMIT 262144u
#define NONE UINT32_MAX
#define HALF UINT32_C(0x80000000)
#define QUARTER UINT32_C(0x40000000)

enum { CTX_OK, CTX_ARGUMENT, CTX_FORMAT, CTX_OUTPUT, CTX_MEMORY, CTX_CHECKSUM };

typedef struct {
    uint16_t count;
    uint8_t symbol, reserved;
} Entry;

typedef struct {
    uint32_t offset, index;
    uint16_t size, capacity, total, reserved;
} Context;

typedef struct {
    Context *contexts;
    Entry *entries;
    uint16_t *indices;
    uint64_t *keys;
    uint32_t *ids, *direct2;
    uint32_t direct1[256], root;
    uint32_t count, context_capacity, hash_mask;
    uint32_t entry_used, entry_capacity, index_used, index_capacity;
    uint32_t history, history_size;
    int error;
} Model;

typedef struct {
    uint8_t *dst;
    size_t capacity, used;
    uint32_t bits;
    unsigned accumulator, width;
    int error;
} Writer;

typedef struct {
    const uint8_t *src;
    uint32_t bits, position;
    int error;
} Reader;

typedef struct {
    uint32_t low, high, code, pending;
    Writer writer;
    Reader reader;
} Arithmetic;

static uint32_t get32(const uint8_t *p) {
    return (uint32_t)p[0] | (uint32_t)p[1] << 8 |
           (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
}

static uint64_t get64(const uint8_t *p) {
    return get32(p) | (uint64_t)get32(p + 4) << 32;
}

static void put32(uint8_t *p, uint32_t v) {
    p[0] = (uint8_t)v; p[1] = (uint8_t)(v >> 8);
    p[2] = (uint8_t)(v >> 16); p[3] = (uint8_t)(v >> 24);
}

static void put64(uint8_t *p, uint64_t v) {
    put32(p, (uint32_t)v); put32(p + 4, (uint32_t)(v >> 32));
}

static uint32_t crc32_bytes(const uint8_t *data, size_t size) {
    uint32_t table[256], crc = UINT32_MAX;
    unsigned i, j;
    for (i = 0; i < 256; ++i) {
        uint32_t x = i;
        for (j = 0; j < 8; ++j)
            x = (x >> 1) ^ (UINT32_C(0xedb88320) & (0u - (x & 1u)));
        table[i] = x;
    }
    for (i = 0; i < size; ++i)
        crc = table[(crc ^ data[i]) & 255] ^ (crc >> 8);
    return crc ^ UINT32_MAX;
}

static void write_byte(Writer *w, unsigned value) {
    if (w->used == w->capacity) {
        w->error = CTX_OUTPUT;
        return;
    }
    w->dst[w->used++] = (uint8_t)value;
}

static void write_bit(Writer *w, unsigned bit) {
    w->accumulator = (w->accumulator << 1) | bit;
    ++w->bits;
    if (++w->width == 8) {
        write_byte(w, w->accumulator);
        w->accumulator = w->width = 0;
    }
}

static void write_run(Writer *w, unsigned bit, uint32_t count) {
    while (count && w->width) {
        write_bit(w, bit);
        --count;
    }
    while (count >= 8) {
        write_byte(w, bit ? 255 : 0);
        w->bits += 8;
        count -= 8;
    }
    while (count--) write_bit(w, bit);
}

static unsigned read_bit(Reader *r) {
    uint32_t p = r->position;
    if (p == r->bits) {
        r->error = CTX_FORMAT;
        return 0;
    }
    r->position = p + 1;
    return (r->src[p >> 3] >> (7 - (p & 7))) & 1;
}

static uint32_t read_bits(Reader *r, unsigned count) {
    uint32_t value = 0;
    if (count > r->bits - r->position) {
        r->error = CTX_FORMAT;
        return 0;
    }
    while (count) {
        unsigned available = 8 - (r->position & 7);
        unsigned take = count < available ? count : available;
        value = (value << take) |
                ((r->src[r->position >> 3] >> (available - take)) & ((1u << take) - 1));
        r->position += take;
        count -= take;
    }
    return value;
}

static unsigned leading_zeroes(uint32_t x) {
#if defined(__GNUC__) || defined(__clang__)
    return x ? (unsigned)__builtin_clz(x) : 32;
#else
    unsigned n = 0;
    if (!x) return 32;
    while (!(x & HALF)) { x <<= 1; ++n; }
    return n;
#endif
}

static void emit(Arithmetic *a, unsigned bit) {
    write_bit(&a->writer, bit);
    write_run(&a->writer, bit ^ 1, a->pending);
    a->pending = 0;
}

static void encode_renormalize(Arithmetic *a) {
    for (;;) {
        if (a->high < HALF) {
            emit(a, 0);
        } else if (a->low >= HALF) {
            emit(a, 1);
            a->low -= HALF;
            a->high -= HALF;
        } else if (a->low >= QUARTER && a->high < 3u * QUARTER) {
            ++a->pending;
            a->low -= QUARTER;
            a->high -= QUARTER;
        } else break;
        a->low <<= 1;
        a->high = (a->high << 1) | 1;
    }
}

static void encode_interval(Arithmetic *a, uint32_t start,
                            uint32_t end, uint32_t total) {
    uint64_t width = (uint64_t)a->high - a->low + 1;
    a->high = (uint32_t)(a->low + width * end / total - 1);
    a->low += (uint32_t)(width * start / total);
    encode_renormalize(a);
}

static uint32_t decode_target(Arithmetic *a, uint32_t total) {
    return (uint32_t)((((uint64_t)a->code - a->low + 1) * total - 1) /
                      ((uint64_t)a->high - a->low + 1));
}

static void decode_renormalize(Arithmetic *a) {
    for (;;) {
        unsigned common = leading_zeroes(a->low ^ a->high);
        if (common) {
            uint32_t next = read_bits(&a->reader, common);
            if (common == 32) {
                a->low = 0; a->high = UINT32_MAX; a->code = next;
            } else {
                a->low <<= common;
                a->high = (a->high << common) | ((1u << common) - 1);
                a->code = (a->code << common) | next;
            }
            continue;
        }
        if (a->low >= QUARTER && a->high < 3u * QUARTER) {
            a->low -= QUARTER; a->high -= QUARTER; a->code -= QUARTER;
        } else break;
        a->low <<= 1;
        a->high = (a->high << 1) | 1;
        a->code = (a->code << 1) | read_bit(&a->reader);
    }
}

static void decode_interval(Arithmetic *a, uint32_t start,
                            uint32_t end, uint32_t total) {
    uint64_t width = (uint64_t)a->high - a->low + 1;
    a->high = (uint32_t)(a->low + width * end / total - 1);
    a->low += (uint32_t)(width * start / total);
    decode_renormalize(a);
}

static int reserve(void **buffer, uint32_t *capacity,
                   uint32_t needed, size_t element_size) {
    uint32_t next;
    void *p;
    if (needed <= *capacity) return 1;
    next = *capacity ? *capacity : 1024;
    while (next < needed) {
        if (next > UINT32_MAX / 2) return 0;
        next *= 2;
    }
    if ((size_t)next > SIZE_MAX / element_size) return 0;
    p = realloc(*buffer, (size_t)next * element_size);
    if (!p) return 0;
    *buffer = p;
    *capacity = next;
    return 1;
}

static void model_free(Model *m) {
    free(m->contexts); free(m->entries); free(m->indices);
    free(m->keys); free(m->ids); free(m->direct2);
}

static int model_init(Model *m, size_t n) {
    uint32_t max_hashed, slots = 8;
    memset(m, 0, sizeof(*m));
    m->context_capacity = (uint32_t)(n * 5 + 1);
    if (m->context_capacity > TABLE_LIMIT) m->context_capacity = TABLE_LIMIT;
    max_hashed = (uint32_t)(n * 2 + 1);
    if (max_hashed > TABLE_LIMIT) max_hashed = TABLE_LIMIT;
    while (slots < max_hashed * 2) slots *= 2;
    m->hash_mask = slots - 1;
    m->contexts = (Context *)calloc(m->context_capacity + 1, sizeof(Context));
    m->keys = (uint64_t *)calloc(slots, sizeof(uint64_t));
    m->ids = (uint32_t *)calloc(slots, sizeof(uint32_t));
    m->direct2 = (uint32_t *)calloc(65536, sizeof(uint32_t));
    if (!m->contexts || !m->keys || !m->ids || !m->direct2) {
        model_free(m);
        memset(m, 0, sizeof(*m));
        return 0;
    }
    return 1;
}

static void model_reset(Model *m) {
    memset(m->keys, 0, (size_t)(m->hash_mask + 1) * sizeof(uint64_t));
    memset(m->direct1, 0, sizeof(m->direct1));
    memset(m->direct2, 0, 65536 * sizeof(uint32_t));
    m->root = m->count = m->entry_used = m->index_used = 0;
    /* History survives reset, exactly as in the frozen Python model. */
}

static uint32_t context_id(Model *m, unsigned length) {
    uint32_t *slot, h;
    uint64_t key;
    if (!length) slot = &m->root;
    else if (length == 1) slot = &m->direct1[m->history & 255];
    else if (length == 2) slot = &m->direct2[m->history & 65535];
    else {
        key = ((uint64_t)1 << (length * 8)) |
              (m->history & (length == 4 ? UINT32_MAX : UINT32_C(0xffffff)));
        h = (uint32_t)((key * UINT64_C(0x9e3779b97f4a7c15)) >> 32) & m->hash_mask;
        while (m->keys[h] && m->keys[h] != key) h = (h + 1) & m->hash_mask;
        if (!m->keys[h]) {
            m->keys[h] = key;
            m->ids[h] = 0;
        }
        slot = &m->ids[h];
    }
    if (!*slot) {
        Context *c;
        if (m->count == m->context_capacity) {
            m->error = CTX_MEMORY;
            return 0;
        }
        *slot = ++m->count;
        c = &m->contexts[*slot];
        memset(c, 0, sizeof(*c));
        c->index = NONE;
    }
    return *slot;
}

static int append_symbol(Model *m, Context *c, unsigned symbol) {
    Entry *entries;
    unsigned i;
    if (c->size == c->capacity) {
        uint32_t capacity = c->capacity ? c->capacity * 2 : 1;
        uint32_t offset = m->entry_used;
        void *arena = m->entries;
        if (!reserve(&arena, &m->entry_capacity,
                     offset + capacity, sizeof(Entry))) return 0;
        m->entries = (Entry *)arena;
        if (c->size)
            memcpy(m->entries + offset, m->entries + c->offset, c->size * sizeof(Entry));
        c->offset = offset;
        c->capacity = (uint16_t)capacity;
        m->entry_used += capacity;
    }
    entries = m->entries + c->offset;
    entries[c->size].symbol = (uint8_t)symbol;
    entries[c->size].count = 1;
    entries[c->size].reserved = 0;
    ++c->size;
    if (c->index != NONE) {
        m->indices[c->index + symbol] = c->size;
    } else if (c->size == 17) {
        uint32_t offset = m->index_used;
        void *arena = m->indices;
        if (!reserve(&arena, &m->index_capacity,
                     offset + 256, sizeof(uint16_t))) return 0;
        m->indices = (uint16_t *)arena;
        memset(m->indices + offset, 0, 256 * sizeof(uint16_t));
        for (i = 0; i < c->size; ++i)
            m->indices[offset + entries[i].symbol] = (uint16_t)(i + 1);
        c->index = offset;
        m->index_used += 256;
    }
    return 1;
}

static int update_context(Model *m, Context *c, unsigned symbol, int known) {
    unsigned i, total;
    Entry *entries;
    int index = known;
    if (!c->size) {
        c->size = c->total = 1;
        c->reserved = (uint16_t)symbol;
        return 1;
    }
    if (c->size == 1) {
        if (c->reserved == symbol) {
            if (++c->total == 32768) c->total >>= 1;
            return 1;
        } else {
            void *arena = m->entries;
            uint32_t offset = m->entry_used;
            if (!reserve(&arena, &m->entry_capacity,
                         offset + 2, sizeof(Entry))) return 0;
            m->entries = (Entry *)arena;
            c->offset = offset;
            c->capacity = 2;
            m->entry_used += 2;
            entries = m->entries + offset;
            entries[0].count = c->total;
            entries[0].symbol = (uint8_t)c->reserved;
            entries[0].reserved = 0;
        }
    }
    entries = m->entries + c->offset;
    if (index < 0 && c->index != NONE)
        index = (int)m->indices[c->index + symbol] - 1;
    else if (index < 0) {
        for (i = 0; i < c->size; ++i)
            if (entries[i].symbol == symbol) { index = (int)i; break; }
    }
    if (index >= 0) {
        ++entries[index].count;
    } else if (!append_symbol(m, c, symbol)) return 0;
    ++c->total;
    if (c->total >= 32768u) {
        entries = m->entries + c->offset;
        total = 0;
        for (i = 0; i < c->size; ++i) {
            entries[i].count = (uint16_t)((entries[i].count + 1) >> 1);
            total += entries[i].count;
        }
        c->total = (uint16_t)total;
    }
    return 1;
}

static int excluded(const uint64_t *mask, unsigned s) {
    return (int)((mask[s >> 6] >> (s & 63)) & 1);
}

static int process(Model *m, Arithmetic *a, unsigned *symbol, int decoding) {
    uint32_t contexts[5], total, mass, start, target;
    uint64_t mask[4] = {0, 0, 0, 0};
    uint16_t weights[256], positions[256];
    uint8_t symbols[256];
    unsigned count = m->history_size + 1, k, i, used, excluded_count = 0;
    int found = 0, matched_context = -1, matched_position = -1;
    if (m->count + 5 > TABLE_LIMIT) model_reset(m);
    /* Empty newly created tables are prediction-equivalent to absent tables. */
    for (k = 0; k < count; ++k)
        contexts[k] = context_id(m, m->history_size - k);
    if (m->error) return m->error;
    for (k = 0; k < count; ++k) {
        Context *c = &m->contexts[contexts[k]];
        Entry *entries;
        if (!c->size) continue;
        /* Singleton contexts store their symbol/count inline, not in an arena. */
        if (c->size == 1) {
            unsigned s = c->reserved;
            uint32_t split;
            uint64_t width;
            int escape;
            if (excluded_count && excluded(mask, s)) continue;
            total = 2u * c->total;
            width = (uint64_t)a->high - a->low + 1;
            /* floor(width*(total-1)/total) = width-ceil(width/total). */
            split = a->high - (uint32_t)((width + total - 1) / total);
            escape = decoding ? a->code > split : *symbol != s;
            if (escape) a->low = split + 1;
            else a->high = split;
            if (decoding) decode_renormalize(a);
            else encode_renormalize(a);
            if (!escape) {
                *symbol = s;
                matched_context = (int)k; matched_position = 0;
                found = 1;
                break;
            }
            mask[s >> 6] |= (uint64_t)1 << (s & 63);
            ++excluded_count;
            continue;
        }
        entries = m->entries + c->offset;
        if (!excluded_count) {
            used = c->size;
            mass = 2u * c->total - used;
            total = 2u * c->total;
            target = decoding ? decode_target(a, total) : 0;
            start = 0;
            for (i = 0; i < used; ++i) {
                uint32_t weight = 2u * entries[i].count - 1;
                if (decoding ? target < start + weight : entries[i].symbol == *symbol) {
                    if (decoding) {
                        *symbol = entries[i].symbol;
                        decode_interval(a, start, start + weight, total);
                    } else encode_interval(a, start, start + weight, total);
                    matched_context = (int)k; matched_position = (int)i;
                    found = 1;
                    break;
                }
                start += weight;
            }
        } else {
            mass = used = 0;
            for (i = 0; i < c->size; ++i) {
                unsigned s = entries[i].symbol;
                if (!excluded(mask, s)) {
                    symbols[used] = (uint8_t)s;
                    positions[used] = (uint16_t)i;
                    weights[used] = (uint16_t)(2u * entries[i].count - 1);
                    mass += weights[used++];
                }
            }
            if (!used) continue;
            total = mass + used;
            target = decoding ? decode_target(a, total) : 0;
            start = 0;
            for (i = 0; i < used; ++i) {
                uint32_t weight = weights[i];
                if (decoding ? target < start + weight : symbols[i] == *symbol) {
                    if (decoding) {
                        *symbol = symbols[i];
                        decode_interval(a, start, start + weight, total);
                    } else encode_interval(a, start, start + weight, total);
                    matched_context = (int)k; matched_position = positions[i];
                    found = 1;
                    break;
                }
                start += weight;
            }
        }
        if (found) break;
        if (decoding) {
            if (target >= total) return CTX_FORMAT;
            decode_interval(a, mass, total, total);
        } else encode_interval(a, mass, total, total);
        for (i = 0; i < c->size; ++i) {
            unsigned s = entries[i].symbol;
            if (!excluded(mask, s)) {
                mask[s >> 6] |= (uint64_t)1 << (s & 63);
                ++excluded_count;
            }
        }
    }
    if (!found) {
        total = 256 - excluded_count;
        if (!total) return CTX_FORMAT;
        target = decoding ? decode_target(a, total) : 0;
        start = 0;
        for (i = 0; i < 256; ++i) {
            if (excluded(mask, i)) continue;
            if (decoding ? start == target : i == *symbol) break;
            ++start;
        }
        if (i == 256) return CTX_FORMAT;
        *symbol = i;
        if (decoding) decode_interval(a, start, start + 1, total);
        else encode_interval(a, start, start + 1, total);
    }
    if (a->reader.error) return a->reader.error;
    if (a->writer.error) return a->writer.error;
    for (k = 0; k < count; ++k)
        if (!update_context(m, &m->contexts[contexts[k]], *symbol,
                            (int)k == matched_context ? matched_position : -1))
            return CTX_MEMORY;
    m->history = (m->history << 8) | *symbol;
    if (m->history_size < 4) ++m->history_size;
    return CTX_OK;
}

CTX_API size_t ctx_compress_bound(size_t size) {
    return size <= CTX_LIMIT ? size * 12 + 64 : 0;
}

CTX_API const char *ctx_error_name(int code) {
    switch (code) {
    case CTX_OK: return "OK";
    case CTX_ARGUMENT: return "invalid argument or input exceeds 1 MiB";
    case CTX_FORMAT: return "malformed or truncated CTX1 stream";
    case CTX_OUTPUT: return "output buffer too small";
    case CTX_MEMORY: return "model allocation failed";
    case CTX_CHECKSUM: return "CRC32 mismatch";
    default: return "unknown error";
    }
}

CTX_API int ctx_compress_block(const uint8_t *src, size_t size,
                               uint8_t *dst, size_t capacity, size_t *written) {
    Model model;
    Arithmetic a;
    size_t i;
    int status = CTX_OK;
    if (!written) return CTX_ARGUMENT;
    *written = 0;
    if ((!src && size) || !dst || size > CTX_LIMIT) return CTX_ARGUMENT;
    if (capacity < 32) return CTX_OUTPUT;
    memset(&a, 0, sizeof(a));
    a.high = UINT32_MAX;
    a.writer.dst = dst + 32;
    a.writer.capacity = capacity - 32;
    if (!model_init(&model, size)) return CTX_MEMORY;
    for (i = 0; i < size; ++i) {
        unsigned symbol = src[i];
        status = process(&model, &a, &symbol, 0);
        if (status) break;
    }
    model_free(&model);
    if (status) return status;
    ++a.pending;
    emit(&a, a.low >= QUARTER);
    write_run(&a.writer, 0, 32);
    if (a.writer.width)
        write_byte(&a.writer, a.writer.accumulator << (8 - a.writer.width));
    if (a.writer.error) return a.writer.error;
    memcpy(dst, "CTX1\4\0\0\0", 8);
    put64(dst + 8, size);
    put64(dst + 16, size);
    put32(dst + 24, a.writer.bits);
    put32(dst + 28, crc32_bytes(src, size));
    *written = 32 + a.writer.used;
    return CTX_OK;
}

CTX_API int ctx_decompress_block(const uint8_t *src, size_t size,
                                 uint8_t *dst, size_t capacity, size_t *written) {
    Model model;
    Arithmetic a;
    Reader guard;
    uint64_t n;
    uint32_t bits, crc;
    size_t i, payload;
    int status = CTX_OK;
    if (!written) return CTX_ARGUMENT;
    *written = 0;
    if (!src || size < 32) return CTX_FORMAT;
    if (memcmp(src, "CTX1\4\0\0\0", 8)) return CTX_FORMAT;
    n = get64(src + 8);
    bits = get32(src + 24);
    crc = get32(src + 28);
    if (n > CTX_LIMIT || get64(src + 16) != n || bits < 34) return CTX_FORMAT;
    if (capacity < n) return CTX_OUTPUT;
    if (!dst && n) return CTX_ARGUMENT;
    payload = (size_t)(((uint64_t)bits + 7) >> 3);
    if (size - 32 != payload) return CTX_FORMAT;
    if ((bits & 7) && (src[size - 1] & ((1u << (8 - (bits & 7))) - 1)))
        return CTX_FORMAT;
    guard.src = src + 32; guard.bits = bits; guard.position = bits - 32; guard.error = 0;
    if (read_bits(&guard, 32)) return CTX_FORMAT;
    memset(&a, 0, sizeof(a));
    a.high = UINT32_MAX;
    a.reader.src = src + 32;
    a.reader.bits = bits;
    a.code = read_bits(&a.reader, 32);
    if (!model_init(&model, (size_t)n)) return CTX_MEMORY;
    for (i = 0; i < n; ++i) {
        unsigned symbol = 0;
        status = process(&model, &a, &symbol, 1);
        if (status) break;
        dst[i] = (uint8_t)symbol;
    }
    model_free(&model);
    if (status) return status;
    if (crc32_bytes(dst, (size_t)n) != crc) return CTX_CHECKSUM;
    *written = (size_t)n;
    return CTX_OK;
}
