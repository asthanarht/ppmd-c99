/* Small cross-architecture/sanitizer driver; not used for speed measurements. */
#include <stdio.h>
#include "context_native.c"

int main(int argc, char **argv) {
    FILE *f;
    long length;
    uint8_t *input, *output;
    size_t capacity, written = 0;
    int status, decoding;
    if (argc != 4 || (strcmp(argv[1], "e") && strcmp(argv[1], "d"))) {
        fprintf(stderr, "usage: native_smoke e|d input output\n");
        return 2;
    }
    decoding = argv[1][0] == 'd';
    f = fopen(argv[2], "rb");
    if (!f) { perror("input"); return 2; }
    if (fseek(f, 0, SEEK_END) || (length = ftell(f)) < 0 ||
        (size_t)length > CTX_LIMIT * 12u + 64u || fseek(f, 0, SEEK_SET)) {
        fprintf(stderr, "invalid input size\n"); fclose(f); return 2;
    }
    input = (uint8_t *)malloc((size_t)length + 1);
    capacity = decoding ? CTX_LIMIT : ctx_compress_bound((size_t)length);
    output = (uint8_t *)malloc(capacity ? capacity : 1);
    if (!input || !output || !capacity) {
        fprintf(stderr, "allocation/size failure\n");
        free(input); free(output); fclose(f); return 2;
    }
    if (fread(input, 1, (size_t)length, f) != (size_t)length) {
        fprintf(stderr, "input read failure\n");
        free(input); free(output); fclose(f); return 2;
    }
    fclose(f);
    status = decoding ?
        ctx_decompress_block(input, (size_t)length, output, capacity, &written) :
        ctx_compress_block(input, (size_t)length, output, capacity, &written);
    free(input);
    if (status) { fprintf(stderr, "%s\n", ctx_error_name(status)); free(output); return 1; }
    f = fopen(argv[3], "rb");
    if (f) {
        fclose(f); free(output);
        fprintf(stderr, "output already exists\n"); return 2;
    }
    f = fopen(argv[3], "wb");
    if (!f) { perror("output"); free(output); return 2; }
    status = fwrite(output, 1, written, f) != written;
    if (fclose(f)) status = 1;
    free(output);
    if (status) { fprintf(stderr, "output write failure\n"); return 2; }
    return 0;
}
