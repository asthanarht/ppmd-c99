/* Benchmark-only native driver for the installed official ARM64 libzstd.
   Parameters match -19 --check, with explicit worker count. Not part of CTX1. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <io.h>
#include <fcntl.h>
#include <sys/stat.h>

static void *(*ZSTD_createCCtx)(void);
static size_t (*ZSTD_freeCCtx)(void *);
static size_t (*ZSTD_CCtx_setParameter)(void *, int, int);
static size_t (*ZSTD_compressBound)(size_t);
static size_t (*ZSTD_compress2)(void *, void *, size_t, const void *, size_t);
static size_t (*ZSTD_decompress)(void *, size_t, const void *, size_t);
static uint64_t (*ZSTD_getFrameContentSize)(const void *, size_t);
static unsigned (*ZSTD_isError)(size_t);
static const char *(*ZSTD_getErrorName)(size_t);
static const char *(*ZSTD_versionString)(void);

#define LOAD(name) do { \
    FARPROC pointer = GetProcAddress(library, #name); \
    if (!pointer || sizeof(pointer) != sizeof(name)) { \
        fprintf(stderr, "missing API: %s\n", #name); goto done; \
    } \
    memcpy(&name, &pointer, sizeof(name)); \
} while (0)

static int check(size_t status) {
    if (ZSTD_isError(status)) {
        fprintf(stderr, "zstd: %s\n", ZSTD_getErrorName(status));
        return 0;
    }
    return 1;
}

int main(int argc, char **argv) {
    HMODULE library = NULL;
    void *context = NULL;
    FILE *input = NULL, *output = NULL;
    uint8_t *source = NULL, *destination = NULL;
    int ok = 0, decoding, workers, fd, created = 0;
    int64_t length;
    uint64_t capacity;
    size_t written;
    if (argc != 6 || (strcmp(argv[2], "encode") && strcmp(argv[2], "decode"))) {
        fprintf(stderr, "usage: zstd-native LIBRARY encode|decode THREADS INPUT NEW_OUTPUT\n");
        return 2;
    }
    workers = atoi(argv[3]);
    if (workers < 1 || workers > 64) { fprintf(stderr, "invalid workers\n"); return 2; }
    decoding = !strcmp(argv[2], "decode");
    library = LoadLibraryA(argv[1]);
    if (!library) { fprintf(stderr, "cannot load libzstd\n"); goto done; }
    LOAD(ZSTD_createCCtx); LOAD(ZSTD_freeCCtx); LOAD(ZSTD_CCtx_setParameter);
    LOAD(ZSTD_compressBound); LOAD(ZSTD_compress2); LOAD(ZSTD_decompress);
    LOAD(ZSTD_getFrameContentSize); LOAD(ZSTD_isError); LOAD(ZSTD_getErrorName);
    LOAD(ZSTD_versionString);
    input = fopen(argv[4], "rb");
    if (!input) { perror("input"); goto done; }
    if (_fseeki64(input, 0, SEEK_END) || (length = _ftelli64(input)) < 0 ||
        (uint64_t)length > SIZE_MAX || _fseeki64(input, 0, SEEK_SET)) {
        fprintf(stderr, "invalid input size\n"); goto done;
    }
    source = (uint8_t *)malloc((size_t)length + ((size_t)length == 0));
    if (!source) { fprintf(stderr, "input allocation failed\n"); goto done; }
    if (fread(source, 1, (size_t)length, input) != (size_t)length) {
        fprintf(stderr, "input read failed\n"); goto done;
    }
    capacity = decoding ? ZSTD_getFrameContentSize(source, (size_t)length) :
                          ZSTD_compressBound((size_t)length);
    if (capacity >= UINT64_MAX - 1 || capacity > SIZE_MAX) {
        fprintf(stderr, "unsupported frame size\n"); goto done;
    }
    destination = (uint8_t *)malloc((size_t)capacity + (capacity == 0));
    if (!destination) { fprintf(stderr, "output allocation failed\n"); goto done; }
    if (decoding) {
        written = ZSTD_decompress(destination, (size_t)capacity, source, (size_t)length);
    } else {
        context = ZSTD_createCCtx();
        if (!context) { fprintf(stderr, "context allocation failed\n"); goto done; }
        if (!check(ZSTD_CCtx_setParameter(context, 100, 19)) ||
            !check(ZSTD_CCtx_setParameter(context, 201, 1)) ||
            !check(ZSTD_CCtx_setParameter(context, 400, workers == 1 ? 0 : workers))) goto done;
        written = ZSTD_compress2(context, destination, (size_t)capacity, source, (size_t)length);
    }
    if (!check(written) || (decoding && written != capacity)) goto done;
    fd = _open(argv[5], _O_WRONLY | _O_CREAT | _O_EXCL | _O_BINARY, _S_IREAD | _S_IWRITE);
    if (fd < 0) { perror("new output"); goto done; }
    created = 1;
    output = _fdopen(fd, "wb");
    if (!output) { perror("output stream"); _close(fd); goto done; }
    if (fwrite(destination, 1, written, output) != written) {
        fprintf(stderr, "write failed\n"); goto done;
    }
    ok = 1;
done:
    if (input && fclose(input)) { perror("input close"); ok = 0; }
    if (output && fclose(output)) { perror("output close"); ok = 0; }
    if (context && !check(ZSTD_freeCCtx(context))) ok = 0;
    free(source); free(destination);
    if (ok) fprintf(stderr, "zstd %s: %s workers=%d\n", ZSTD_versionString(),
                    decoding ? "decode" : "encode", decoding ? 1 : workers);
    if (library) FreeLibrary(library);
    if (!ok && created && remove(argv[5])) perror("remove partial output");
    return ok ? 0 : 1;
}
