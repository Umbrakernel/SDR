#ifndef BPSK_WAVEFORM_H
#define BPSK_WAVEFORM_H

#include <stddef.h>
#include <stdint.h>

#define BPSK_SPS 10
#define BPSK_BITS 127
#define BPSK_AMPLITUDE 1200
#define BPSK_SAMPLES (BPSK_BITS * BPSK_SPS)

/* Один период PRBS-7: биты -> BPSK -> вставка нулей -> FIR. */
void bpsk_build(int16_t iq[2 * BPSK_SAMPLES]);
/* position сохраняется между USB-буферами; границы символов не сбрасываются. */
void bpsk_fill(int16_t *dst, size_t count, size_t *position,
               const int16_t frame[2 * BPSK_SAMPLES]);

#endif
