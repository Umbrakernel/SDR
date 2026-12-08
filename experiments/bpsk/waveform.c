#include "waveform.h"

#include <complex.h>

void bpsk_build(int16_t iq[2 * BPSK_SAMPLES])
{
    /* Полином PRBS-7: x^7 + x^6 + 1, ненулевое начальное состояние. */
    unsigned state = 0x5d;
    double complex symbols[BPSK_BITS];
    for (size_t k = 0; k < BPSK_BITS; ++k) {
        unsigned bit = state & 1u;
        symbols[k] = (bit ? 1.0 : -1.0) + 0.0 * I;
        unsigned feedback = ((state >> 6) ^ (state >> 5)) & 1u;
        state = ((state << 1) | feedback) & 0x7fu;
    }

    /* Между соседними символами ровно SPS-1 нулей. */
    enum { UP_LENGTH = (BPSK_BITS - 1) * BPSK_SPS + 1 };
    double complex impulses[UP_LENGTH];
    for (size_t n = 0; n < UP_LENGTH; ++n) impulses[n] = 0.0;
    for (size_t k = 0; k < BPSK_BITS; ++k)
        impulses[k * BPSK_SPS] = symbols[k];

    /* Полная свёртка с h[n]=1, 0<=n<SPS. Её длина = BPSK_SAMPLES. */
    double pulse[BPSK_SPS];
    for (size_t k = 0; k < BPSK_SPS; ++k) pulse[k] = 1.0;
    for (size_t n = 0; n < BPSK_SAMPLES; ++n) {
        double complex sample = 0.0;
        for (size_t k = 0; k < BPSK_SPS; ++k) {
            if (n >= k && n - k < UP_LENGTH)
                sample += impulses[n - k] * pulse[k];
        }
        iq[2 * n] = (int16_t)(BPSK_AMPLITUDE * creal(sample));
        iq[2 * n + 1] = (int16_t)(BPSK_AMPLITUDE * cimag(sample));
    }
}

void bpsk_fill(int16_t *dst, size_t count, size_t *position,
               const int16_t frame[2 * BPSK_SAMPLES])
{
    for (size_t n = 0; n < count; ++n) {
        dst[2 * n] = frame[2 * *position];
        dst[2 * n + 1] = frame[2 * *position + 1];
        *position = (*position + 1) % BPSK_SAMPLES;
    }
}
