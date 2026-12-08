"""Искусственный канал для проверки обработки без Pluto; это НЕ запись эфира."""

import argparse

import numpy as np

from timing import read_segment


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input")
    parser.add_argument("output")
    args = parser.parse_args()
    try:
        tx = read_segment(args.input, 0, 100000)
        delay, cfo, phase, fs = 3, 1370.0, 0.7, 1e6
        rx = np.concatenate((np.zeros(delay), tx))
        rx *= np.exp(1j * (phase + 2 * np.pi * cfo * np.arange(len(rx)) / fs))
        rng = np.random.default_rng(431)
        rx += 60 * (rng.normal(size=len(rx)) + 1j * rng.normal(size=len(rx)))
        iq = np.column_stack((rx.real, rx.imag))
        iq = np.clip(np.rint(iq), -32768, 32767).astype("<i2")
        with open(args.output, "xb") as file:
            file.write(iq.tobytes())
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print("СИНТЕТИЧЕСКИЙ канал: задержка 3 отсчёта, CFO +1370 Гц, AWGN.")
    print("При SPS=10 ожидаемая фаза после фильтра: (3+9)%10 = 2.")


if __name__ == "__main__":
    main()
