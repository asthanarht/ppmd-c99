#ifndef _WIN32
#define _POSIX_C_SOURCE 200809L
#endif
#include <stdio.h>
#include <errno.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <inttypes.h>
#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <process.h>
#include <io.h>
#define OPEN _open
#define CLOSE _close
#define FDOPEN _fdopen
#define OUTPUT_FLAGS (_O_WRONLY | _O_CREAT | _O_EXCL | _O_BINARY)
#define OUTPUT_MODE (_S_IREAD | _S_IWRITE)
#else
#include <pthread.h>
#include <unistd.h>
#define OPEN open
#define CLOSE close
#define FDOPEN fdopen
#define OUTPUT_FLAGS (O_WRONLY | O_CREAT | O_EXCL)
#define OUTPUT_MODE (S_IRUSR | S_IWUSR)
#endif
#include "context_v1_native.c"

typedef struct {
    uint8_t *input, *output;
    size_t input_size, output_size, output_capacity;
    uint32_t plain_size, payload_crc;
    int decoding, status, busy, stop;
#ifdef _WIN32
    HANDLE thread, ready, done;
#else
    pthread_t thread;
    pthread_mutex_t mutex;
    pthread_cond_t condition;
    int ready, done;
#endif
} Worker;

typedef struct {
    Worker *workers;
    unsigned count;
} Pool;

static void fail(const char *message) {
    fprintf(stderr, "ctx1f: %s\n", message);
}

static void sync_fatal(void) {
    /* A failed OS synchronization primitive cannot safely release live buffers. */
    fail("thread synchronization failed; partial output may remain");
    exit(2);
}

static void work(Worker *w) {
    w->output_size = 0;
    if (w->decoding) {
        if (crc32_bytes(w->input, w->input_size) != w->payload_crc ||
            get64(w->input + 8) != w->plain_size ||
            get64(w->input + 16) != w->plain_size) {
            w->status = CTX_FORMAT;
            return;
        }
        w->status = ctx_decompress_block(w->input, w->input_size, w->output,
                                         w->output_capacity, &w->output_size);
        if (!w->status && w->output_size != w->plain_size)
            w->status = CTX_FORMAT;
    } else {
        w->status = ctx_compress_block(w->input, w->input_size, w->output,
                                       w->output_capacity, &w->output_size);
        if (!w->status)
            w->payload_crc = crc32_bytes(w->output, w->output_size);
    }
}

#ifdef _WIN32
static unsigned __stdcall worker_main(void *arg) {
    Worker *w = (Worker *)arg;
    for (;;) {
        if (WaitForSingleObject(w->ready, INFINITE) != WAIT_OBJECT_0) sync_fatal();
        if (w->stop) break;
        work(w);
        if (!SetEvent(w->done)) sync_fatal();
    }
    return 0;
}

static int worker_start(Worker *w) {
    uintptr_t thread;
    w->ready = CreateEventA(NULL, FALSE, FALSE, NULL);
    w->done = CreateEventA(NULL, FALSE, FALSE, NULL);
    if (!w->ready || !w->done) goto failed;
    thread = _beginthreadex(NULL, 0, worker_main, w, 0, NULL);
    if (!thread) goto failed;
    w->thread = (HANDLE)thread;
    return 1;
failed:
    if (w->ready) CloseHandle(w->ready);
    if (w->done) CloseHandle(w->done);
    return 0;
}

static void worker_submit(Worker *w) {
    w->busy = 1;
    if (!SetEvent(w->ready)) sync_fatal();
}

static void worker_wait(Worker *w) {
    if (w->busy) {
        if (WaitForSingleObject(w->done, INFINITE) != WAIT_OBJECT_0) sync_fatal();
        w->busy = 0;
    }
}

static void worker_stop(Worker *w) {
    worker_wait(w);
    w->stop = 1;
    if (!SetEvent(w->ready) ||
        WaitForSingleObject(w->thread, INFINITE) != WAIT_OBJECT_0) sync_fatal();
    CloseHandle(w->thread); CloseHandle(w->ready); CloseHandle(w->done);
}

static unsigned cpu_count(void) {
    SYSTEM_INFO info;
    GetSystemInfo(&info);
    return info.dwNumberOfProcessors ? info.dwNumberOfProcessors : 1;
}
#else
static void lock(Worker *w) {
    if (pthread_mutex_lock(&w->mutex)) sync_fatal();
}

static void unlock(Worker *w) {
    if (pthread_mutex_unlock(&w->mutex)) sync_fatal();
}

static void *worker_main(void *arg) {
    Worker *w = (Worker *)arg;
    lock(w);
    for (;;) {
        while (!w->ready && !w->stop)
            if (pthread_cond_wait(&w->condition, &w->mutex)) sync_fatal();
        if (w->stop) break;
        w->ready = 0;
        unlock(w);
        work(w);
        lock(w);
        w->done = 1;
        if (pthread_cond_signal(&w->condition)) sync_fatal();
    }
    unlock(w);
    return NULL;
}

static int worker_start(Worker *w) {
    if (pthread_mutex_init(&w->mutex, NULL)) return 0;
    if (pthread_cond_init(&w->condition, NULL)) {
        pthread_mutex_destroy(&w->mutex);
        return 0;
    }
    if (pthread_create(&w->thread, NULL, worker_main, w)) {
        pthread_cond_destroy(&w->condition);
        pthread_mutex_destroy(&w->mutex);
        return 0;
    }
    return 1;
}

static void worker_submit(Worker *w) {
    lock(w);
    w->busy = w->ready = 1;
    w->done = 0;
    if (pthread_cond_signal(&w->condition)) sync_fatal();
    unlock(w);
}

static void worker_wait(Worker *w) {
    if (w->busy) {
        lock(w);
        while (!w->done)
            if (pthread_cond_wait(&w->condition, &w->mutex)) sync_fatal();
        w->busy = 0;
        unlock(w);
    }
}

static void worker_stop(Worker *w) {
    worker_wait(w);
    lock(w);
    w->stop = 1;
    if (pthread_cond_signal(&w->condition)) sync_fatal();
    unlock(w);
    if (pthread_join(w->thread, NULL)) sync_fatal();
    pthread_cond_destroy(&w->condition);
    pthread_mutex_destroy(&w->mutex);
}

static unsigned cpu_count(void) {
    long count = sysconf(_SC_NPROCESSORS_ONLN);
    return count > 0 ? (unsigned)count : 1;
}
#endif

static void pool_free(Pool *p) {
    unsigned i;
    for (i = 0; i < p->count; ++i) {
        worker_stop(&p->workers[i]);
        free(p->workers[i].input);
        free(p->workers[i].output);
    }
    free(p->workers);
    p->workers = NULL;
    p->count = 0;
}

static int pool_init(Pool *p, unsigned threads, uint32_t chunk, int decoding) {
    unsigned i;
    size_t bound = ctx_compress_bound(chunk);
    p->workers = (Worker *)calloc(threads, sizeof(Worker));
    if (!p->workers) { fail("worker allocation failed"); return 0; }
    for (i = 0; i < threads; ++i) {
        Worker *w = &p->workers[i];
        w->decoding = decoding;
        w->output_capacity = decoding ? chunk : bound;
        w->input = (uint8_t *)malloc(decoding ? bound : chunk);
        w->output = (uint8_t *)malloc(w->output_capacity);
        if (!w->input || !w->output || !worker_start(w)) {
            fail("worker initialization failed");
            free(w->input); free(w->output);
            pool_free(p);
            return 0;
        }
        ++p->count;
    }
    return 1;
}

static int read_exact(FILE *f, void *data, size_t size) {
    if (fread(data, 1, size, f) != size) {
        fail(ferror(f) ? "input read failed" : "truncated stream");
        return 0;
    }
    return 1;
}

static int write_exact(FILE *f, const void *data, size_t size) {
    if (fwrite(data, 1, size, f) != size) {
        fail("output write failed");
        return 0;
    }
    return 1;
}

static int add_count(uint64_t *value, uint64_t amount) {
    if (amount > UINT64_MAX - *value) {
        fail("64-bit stream counter overflow");
        return 0;
    }
    *value += amount;
    return 1;
}

static int collect(Pool *p, FILE *out, uint64_t ordinal, uint64_t *payload_total) {
    Worker *w = &p->workers[ordinal % p->count];
    uint8_t h[32] = {0};
    worker_wait(w);
    if (w->status) { fail(ctx_error_name(w->status)); return 0; }
    if (!w->decoding) {
        memcpy(h, "FRM1", 4);
        put32(h + 4, (uint32_t)w->output_size);
        put32(h + 8, w->plain_size);
        put32(h + 12, w->payload_crc);
        put64(h + 16, ordinal);
        put32(h + 28, crc32_bytes(h, 28));
        if (!add_count(payload_total, w->output_size) ||
            !write_exact(out, h, sizeof(h))) return 0;
    }
    return write_exact(out, w->output, w->output_size);
}

static int encode(FILE *in, FILE *out, unsigned threads, uint32_t chunk,
                  uint64_t *original, uint64_t *frames) {
    Pool pool = {0};
    uint8_t h[40] = {0};
    uint64_t submitted = 0, collected = 0, payload = 0;
    int ok = 0;
    memcpy(h, "CTX1", 4); h[4] = 1; h[6] = 32;
    put32(h + 8, chunk); put32(h + 12, 32);
    put32(h + 28, crc32_bytes(h, 28));
    if (!write_exact(out, h, 32) || !pool_init(&pool, threads, chunk, 0)) return 0;
    for (;;) {
        Worker *w = &pool.workers[submitted % threads];
        size_t got;
        if (submitted - collected == threads) {
            if (!collect(&pool, out, collected, &payload)) goto done;
            ++collected;
        }
        got = fread(w->input, 1, chunk, in);
        if (ferror(in)) { fail("input read failed"); goto done; }
        if (!got) break;
        w->input_size = got;
        w->plain_size = (uint32_t)got;
        if (!add_count(original, got) || submitted == UINT64_MAX) goto done;
        worker_submit(w);
        ++submitted;
    }
    while (collected < submitted) {
        if (!collect(&pool, out, collected, &payload)) goto done;
        ++collected;
    }
    memset(h, 0, sizeof(h));
    memcpy(h, "END1", 4); put32(h + 4, 40);
    put64(h + 8, submitted); put64(h + 16, *original); put64(h + 24, payload);
    put32(h + 36, crc32_bytes(h, 36));
    if (!write_exact(out, h, sizeof(h))) goto done;
    *frames = submitted;
    ok = 1;
done:
    pool_free(&pool);
    return ok;
}

static int decode(FILE *in, FILE *out, unsigned threads,
                  uint64_t *original, uint64_t *frames) {
    Pool pool = {0};
    uint8_t h[40], zero[12] = {0};
    uint32_t chunk;
    uint64_t submitted = 0, collected = 0, payload = 0;
    int ok = 0, short_frame = 0;
    if (!read_exact(in, h, 32)) return 0;
    if (!memcmp(h, "CTX1\4", 5)) {
        fail("legacy CTX1 block: use the original ctx1 decoder");
        return 0;
    }
    chunk = get32(h + 8);
    if (memcmp(h, "CTX1\1\0\40\0", 8) || !chunk || chunk > CTX_LIMIT ||
        get32(h + 12) != 32 || memcmp(h + 16, zero, 12) ||
        get32(h + 28) != crc32_bytes(h, 28)) {
        fail("invalid framed stream header"); return 0;
    }
    if (!pool_init(&pool, threads, chunk, 1)) return 0;
    for (;;) {
        uint32_t compressed, plain;
        Worker *w;
        if (!read_exact(in, h, 4)) goto done;
        if (!memcmp(h, "END1", 4)) {
            if (!read_exact(in, h + 4, 36)) goto done;
            if (get32(h + 4) != 40 || get64(h + 8) != submitted ||
                get64(h + 16) != *original || get64(h + 24) != payload ||
                get32(h + 32) || get32(h + 36) != crc32_bytes(h, 36)) {
                fail("invalid end record"); goto done;
            }
            if (fgetc(in) != EOF || ferror(in)) {
                fail("trailing data or input read failure"); goto done;
            }
            break;
        }
        if (memcmp(h, "FRM1", 4) || !read_exact(in, h + 4, 28)) {
            fail("invalid frame tag/header"); goto done;
        }
        compressed = get32(h + 4); plain = get32(h + 8);
        if (get32(h + 28) != crc32_bytes(h, 28) || get32(h + 24) ||
            get64(h + 16) != submitted || short_frame ||
            !plain || plain > chunk || compressed < 37 ||
            compressed > ctx_compress_bound(plain)) {
            fail("invalid frame lengths, sequence, flags or CRC"); goto done;
        }
        if (submitted - collected == threads) {
            if (!collect(&pool, out, collected, &payload)) goto done;
            ++collected;
        }
        w = &pool.workers[submitted % threads];
        if (!read_exact(in, w->input, compressed)) goto done;
        w->input_size = compressed;
        w->plain_size = plain;
        w->payload_crc = get32(h + 12);
        if (!add_count(original, plain) || !add_count(&payload, compressed) ||
            submitted == UINT64_MAX) goto done;
        short_frame = plain < chunk;
        worker_submit(w);
        ++submitted;
    }
    while (collected < submitted) {
        if (!collect(&pool, out, collected, &payload)) goto done;
        ++collected;
    }
    *frames = submitted;
    ok = 1;
done:
    pool_free(&pool);
    return ok;
}

static int number(const char *s, unsigned limit, unsigned *out) {
    unsigned value = 0;
    if (!*s) return 0;
    while (*s) {
        unsigned digit = (unsigned char)*s++ - (unsigned)'0';
        if (digit > 9 || value > (limit - digit) / 10) return 0;
        value = value * 10 + digit;
    }
    if (!value || value > limit) return 0;
    *out = value;
    return 1;
}

int main(int argc, char **argv) {
    unsigned threads = cpu_count(), kib = 128, i = 2;
    uint64_t original = 0, frames = 0;
    FILE *in, *out;
    int decoding, descriptor, ok, chunk_set = 0;
    if (threads > 16) threads = 16;
    if (argc < 4) goto usage;
    decoding = !strcmp(argv[1], "decode") || !strcmp(argv[1], "decompress");
    if (!decoding && strcmp(argv[1], "encode") && strcmp(argv[1], "compress")) goto usage;
    while (i < (unsigned)argc && !strncmp(argv[i], "--", 2)) {
        if (i + 1 >= (unsigned)argc) goto usage;
        if (!strcmp(argv[i], "--threads")) {
            if (!number(argv[i + 1], 64, &threads)) goto usage;
        } else if (!strcmp(argv[i], "--chunk-kib")) {
            if (!number(argv[i + 1], 1024, &kib)) goto usage;
            chunk_set = 1;
        } else goto usage;
        i += 2;
    }
    if (i + 2 != (unsigned)argc || (decoding && chunk_set)) goto usage;
    in = fopen(argv[i], "rb");
    if (!in) { perror("input"); return 2; }
    descriptor = OPEN(argv[i + 1], OUTPUT_FLAGS, OUTPUT_MODE);
    if (descriptor < 0) { perror("new output"); fclose(in); return 2; }
    out = FDOPEN(descriptor, "wb");
    if (!out) {
        perror("output stream"); CLOSE(descriptor); fclose(in);
        if (remove(argv[i + 1])) perror("remove partial output");
        return 2;
    }
    ok = decoding ? decode(in, out, threads, &original, &frames) :
                    encode(in, out, threads, kib * 1024u, &original, &frames);
    if (fclose(in)) { perror("input close"); ok = 0; }
    if (fclose(out)) { perror("output close"); ok = 0; }
    if (!ok) {
        if (remove(argv[i + 1])) perror("remove partial output");
        return 1;
    }
    fprintf(stderr, "ctx1f: %s original=%" PRIu64 " frames=%" PRIu64 " workers=%u\n",
            decoding ? "decode" : "encode", original, frames, threads);
    return 0;
usage:
    fail("usage: ctx1f encode|decode [--threads 1..64] [--chunk-kib 1..1024] INPUT NEW_OUTPUT");
    return 2;
}
