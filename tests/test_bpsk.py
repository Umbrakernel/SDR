"""Проверка DSP без SDR. Запуск: python3 -m unittest discover -s tests -v."""

import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "experiments/bpsk"
SPEC = importlib.util.spec_from_file_location("timing", SOURCE / "timing.py")
timing = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(timing)


class BpskTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.folder = Path(cls.temp.name)
        cls.program = cls.folder / "generate"
        subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2",
                        str(SOURCE / "generate.c"), str(SOURCE / "waveform.c"),
                        "-lm", "-o", str(cls.program)], check=True)
        cls.pcm = cls.folder / "tx.pcm"
        subprocess.run([str(cls.program), str(cls.pcm), "100"], check=True, capture_output=True)
        cls.tx = timing.read_segment(cls.pcm, 0, 127000)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_tx_rectangles_and_period(self):
        self.assertEqual(len(self.tx), 127000)
        np.testing.assert_array_equal(self.tx.imag, 0)
        symbols = self.tx[:1270:10].real
        self.assertEqual(np.count_nonzero(symbols > 0), 64)
        self.assertEqual(np.count_nonzero(symbols < 0), 63)
        self.assertEqual(set(symbols), {-1200, 1200})
        np.testing.assert_array_equal(self.tx[:1270].real, np.repeat(symbols, 10))
        np.testing.assert_array_equal(self.tx, np.tile(self.tx[:1270], 100))

    def test_no_overwrite_and_bad_periods(self):
        before = self.pcm.read_bytes()
        result = subprocess.run([str(self.program), str(self.pcm)], capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(before, self.pcm.read_bytes())
        result = subprocess.run([str(self.program), str(self.folder / "bad.pcm"), "0"], capture_output=True)
        self.assertNotEqual(result.returncode, 0)

    def test_symbol_continuity_across_usb_chunks(self):
        wrapper = self.folder / "chunks.c"
        wrapper.write_text('''#include "waveform.h"
#include <stdio.h>
int main(void) {
    int16_t frame[2 * BPSK_SAMPLES], out[2 * 2044];
    size_t position = 1265;
    bpsk_build(frame);
    bpsk_fill(out, 73, &position, frame);
    bpsk_fill(out + 2 * 73, 1920, &position, frame);
    bpsk_fill(out + 2 * 1993, 51, &position, frame);
    return fwrite(out, sizeof out, 1, stdout) == 1 ? 0 : 1;
}
''')
        program = self.folder / "chunks"
        subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-I", str(SOURCE),
                        str(wrapper), str(SOURCE / "waveform.c"), "-lm", "-o", str(program)], check=True)
        raw = subprocess.run([str(program)], check=True, capture_output=True).stdout
        iq = np.frombuffer(raw, dtype=np.int16).reshape(-1, 2)
        expected = self.tx[np.arange(1265, 1265 + 2044)]
        np.testing.assert_array_equal(iq[:, 0] + 1j * iq[:, 1], expected)

    def test_channel_timing_frequency_and_symbols(self):
        rng = np.random.default_rng(431)
        for delay, cfo, start in [(0, 0, 0), (3, 1370, 0), (7, -2745, 123)]:
            with self.subTest(delay=delay, cfo=cfo, start=start):
                x = np.concatenate((np.zeros(delay), self.tx))
                x *= np.exp(1j * (0.7 + 2 * np.pi * cfo * np.arange(len(x)) / 1e6))
                x += 60 * (rng.normal(size=len(x)) + 1j * rng.normal(size=len(x)))
                block = x[start:start + 50000]
                result = timing.analyze(block, start=start)
                phase = (delay + 9) % 10
                self.assertEqual(result["best_phase"], phase)
                self.assertLess(abs(result["cfo_hz"] - cfo), 1)
                offset = (phase - result["first_index"]) % 10
                indices = result["first_index"] + offset + np.arange(len(result["phases"][phase])) * 10
                expected = self.tx[(indices - delay) % len(self.tx)].real > 0
                received = result["phases"][phase].real > 0
                # Статическая оценка фазы BPSK допускает инверсию всех битов.
                errors = np.count_nonzero(received != expected)
                self.assertEqual(min(errors, len(expected) - errors), 0)

    def test_rectangular_matched_filter_by_hand(self):
        raw = self.tx[:4000]
        result = timing.analyze(raw, cfo=0)
        corrected = raw - raw.mean()
        # Первый выход valid-FIR — среднее первых 10 входных отсчётов.
        self.assertAlmostEqual(abs(result["filtered"][0]), abs(corrected[:10].mean()))
        # Для идеального прямоугольника максимум на последнем отсчёте символа.
        self.assertEqual(result["best_phase"], 9)

    def test_invalid_pcm_and_short_signal(self):
        path = self.folder / "broken.pcm"
        path.write_bytes(b"\x00\x01\x02")
        with self.assertRaises(ValueError):
            timing.read_segment(path, 0, 100)
        with self.assertRaises(ValueError):
            timing.read_segment(self.pcm, 1000000, 100)
        with self.assertRaises(ValueError):
            timing.analyze(np.zeros(1000))
        with self.assertRaises(ValueError):
            timing.analyze(self.tx[:50])

    def test_iq_plots_find_burst_and_write_files(self):
        spec = importlib.util.spec_from_file_location("plot_iq", SOURCE / "plot_iq.py")
        plot_iq = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(plot_iq)
        pause = np.zeros((5000, 2), dtype="<i2")
        burst = np.column_stack((self.tx.real, self.tx.imag))[:2540].astype("<i2")
        path = self.folder / "burst.pcm"
        path.write_bytes(np.concatenate((pause, burst, pause)).tobytes())
        iq = plot_iq.read_iq(path)
        start, has_gaps, files = plot_iq.save_plots(iq, 1e6, 10, self.folder / "iq_plots")
        self.assertTrue(has_gaps)
        self.assertLessEqual(abs(start - 5000), 10)
        self.assertEqual(len(files), 4)
        self.assertTrue(all(file.stat().st_size > 1000 for file in files))
        continuous = self.folder / "continuous.pcm"
        continuous.write_bytes(burst.tobytes())
        start, has_gaps, _ = plot_iq.save_plots(plot_iq.read_iq(continuous), 1e6, 10, self.folder / "iq_plots2")
        self.assertEqual((start, has_gaps), (0, False))


if __name__ == "__main__":
    unittest.main()
