#include "waveform.h"

#include <errno.h>
#include <stdio.h>
#include <stdlib.h>

int main(int argc, char **argv)
{
    if (argc < 2 || argc > 3) {
        fprintf(stderr, "Usage: %s NEW_FILE.pcm [periods=100]\n", argv[0]);
        return 1;
    }
    char *end = NULL;
    errno = 0;
    long periods = argc == 3 ? strtol(argv[2], &end, 10) : 100;
    if (errno || (argc == 3 && (!*argv[2] || *end)) || periods < 1 || periods > 100000) {
        fprintf(stderr, "periods must be in 1..100000\n");
        return 1;
    }
    FILE *file = fopen(argv[1], "wbx");
    if (!file) { perror(argv[1]); return 1; }
    int16_t frame[2 * BPSK_SAMPLES];
    unsigned char bytes[4 * BPSK_SAMPLES];
    bpsk_build(frame);
    /* Файл всегда little-endian int16 I,Q, независимо от CPU. */
    for (size_t n = 0; n < 2 * BPSK_SAMPLES; ++n) {
        uint16_t word = (uint16_t)frame[n];
        bytes[2 * n] = (unsigned char)word;
        bytes[2 * n + 1] = (unsigned char)(word >> 8);
    }
    int result = 0;
    for (long k = 0; k < periods; ++k) {
        if (fwrite(bytes, 1, sizeof bytes, file) != sizeof bytes) {
            perror(argv[1]); result = 1; break;
        }
    }
    if (fclose(file)) { perror(argv[1]); result = 1; }
    if (!result) printf("%ld periods, %ld complex samples, SPS=%d\n",
                        periods, periods * BPSK_SAMPLES, BPSK_SPS);
    return result;
}
