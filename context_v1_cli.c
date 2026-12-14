/* Standalone CTX1 file adapter. The codec itself has no external dependencies. */
#ifndef _WIN32
#define _POSIX_C_SOURCE 200809L
#endif
#include <stdio.h>
#include <errno.h>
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
#include "context_v1_native.c"

int main(int argc, char **argv) {
    FILE *f;
    uint8_t *input = NULL, *output = NULL;
    long length;
    size_t capacity, written = 0;
    int status, decoding, descriptor;
    if (argc != 4 || (strcmp(argv[1], "compress") && strcmp(argv[1], "decompress"))) {
        fprintf(stderr, "usage: ctx1 compress|decompress INPUT NEW_OUTPUT\n");
        return 2;
    }
    decoding = !strcmp(argv[1], "decompress");
    f = fopen(argv[2], "rb");
    if (!f) { perror("input"); return 2; }
    if (fseek(f, 0, SEEK_END) || (length = ftell(f)) < 0 ||
        (size_t)length > (decoding ? ctx_compress_bound(CTX_LIMIT) : CTX_LIMIT) ||
        fseek(f, 0, SEEK_SET)) {
        fprintf(stderr, "invalid input size (CTX1 original limit: 1 MiB)\n");
        fclose(f); return 2;
    }
    input = (uint8_t *)malloc((size_t)length + 1);
    capacity = decoding ? CTX_LIMIT : ctx_compress_bound((size_t)length);
    output = (uint8_t *)malloc(capacity);
    if (!input || !output) {
        fprintf(stderr, "allocation failed\n");
        free(input); free(output); fclose(f); return 2;
    }
    if (fread(input, 1, (size_t)length, f) != (size_t)length) {
        fprintf(stderr, "input read failed\n");
        free(input); free(output); fclose(f); return 2;
    }
    if (fclose(f)) {
        perror("input close"); free(input); free(output); return 2;
    }
    status = decoding ?
        ctx_decompress_block(input, (size_t)length, output, capacity, &written) :
        ctx_compress_block(input, (size_t)length, output, capacity, &written);
    free(input);
    if (status) { fprintf(stderr, "%s\n", ctx_error_name(status)); free(output); return 1; }
    descriptor = OPEN(argv[3], OUTPUT_FLAGS, OUTPUT_MODE);
    if (descriptor < 0) { perror("new output"); free(output); return 2; }
    f = FDOPEN(descriptor, "wb");
    if (!f) {
        perror("output stream"); CLOSE(descriptor); remove(argv[3]); free(output); return 2;
    }
    status = fwrite(output, 1, written, f) != written;
    if (fclose(f)) status = 1;
    free(output);
    if (status) {
        fprintf(stderr, "output write failed\n"); remove(argv[3]); return 2;
    }
    fprintf(stderr, "%s: %ld -> %zu bytes\n", argv[1], length, written);
    return 0;
}
