"""Согласованный фильтр и перебор целочисленных фаз для прямоугольной BPSK."""

import argparse
import json
from pathlib import Path

import numpy as np


def read_segment(path, start, count):
    if start < 0 or count < 1:
        raise ValueError("Начало должно быть >=0, длина >0")
    size = Path(path).stat().st_size
    if not size or size % 4:
        raise ValueError("Нужен непустой PCM: little-endian int16 I,Q (4 байта на отсчёт)")
    iq = np.memmap(path, dtype="<i2", mode="r").reshape(-1, 2)
    block = iq[start:start + count].astype(float)
    if not len(block):
        raise ValueError("Начало за пределами записи")
    return block[:, 0] + 1j * block[:, 1]


def estimate_cfo(x, fs):
    """В BPSK возведение в квадрат убирает знак символов, удваивая CFO.

    FFT с дополнением нулями и параболическая интерполяция пика.
    Однозначный диапазон этой оценки: -Fs/4 .. Fs/4.
    """
    nfft = 1 << (4 * len(x) - 1).bit_length()
    spectrum = np.abs(np.fft.fft(x * x * np.hanning(len(x)), nfft))
    peak = int(np.argmax(spectrum))
    a, b, c = np.log(np.maximum(spectrum[[(peak - 1) % nfft, peak, (peak + 1) % nfft]], 1e-30))
    denominator = a - 2 * b + c
    delta = 0.5 * (a - c) / denominator if abs(denominator) > 1e-15 else 0.0
    bin_number = (peak + delta + nfft / 2) % nfft - nfft / 2
    return float(bin_number * fs / (2 * nfft))


def analyze(raw, sps=10, fs=1e6, start=0, cfo=None):
    raw = np.asarray(raw, dtype=complex)
    if sps < 2 or fs <= 0 or not np.isfinite(fs) or len(raw) < 20 * sps:
        raise ValueError("Нужны SPS>=2, Fs>0 и участок минимум из 20 символов")
    if not np.all(np.isfinite(raw)):
        raise ValueError("Сигнал содержит NaN или бесконечности")
    # PRBS почти сбалансирована; вычитание среднего уменьшает постоянную помеху.
    centered = raw - raw.mean()
    if np.mean(abs(centered) ** 2) < 1e-20:
        raise ValueError("На выбранном участке нет изменения сигнала")
    offset = estimate_cfo(centered, fs) if cfo is None else float(cfo)
    if not np.isfinite(offset):
        raise ValueError("Сдвиг частоты должен быть конечным числом")
    corrected = centered * np.exp(-2j * np.pi * offset * np.arange(len(raw)) / fs)

    # h_rx[n] = conj(h_tx[L-1-n]); для прямоугольника это снова единицы.
    # Деление на SPS меняет масштаб, но не оптимальную фазу и не форму фильтра.
    filtered = np.convolve(corrected, np.ones(sps) / sps, mode="valid")
    # filtered[0] соответствует ВХОДНОМУ индексу start+SPS-1.
    first_index = start + sps - 1
    # Одинаковое число символов для всех фаз: исключаем перекос длины окна.
    symbol_count = (len(filtered) - sps + 1) // sps
    phases = [filtered[(phase - first_index) % sps::sps][:symbol_count]
              for phase in range(sps)]
    power = np.array([np.mean(abs(z) ** 2) for z in phases])
    best = int(np.argmax(power))

    # Общая фазовая поправка для всех панелей. Неопределённость 180° сохраняется.
    carrier_phase = 0.5 * np.angle(np.mean(phases[best] ** 2))
    rotation = np.exp(-1j * carrier_phase)
    return {
        "raw": raw, "corrected": corrected * rotation,
        "filtered": filtered * rotation,
        "phases": [z * rotation for z in phases],
        "power": power, "best_phase": best, "cfo_hz": offset,
        "carrier_phase_rad": float(carrier_phase), "first_index": first_index,
    }


def save_plots(result, sps, fs, output):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    output.mkdir(parents=True, exist_ok=True)
    scale = np.sqrt(result["power"].max())

    def constellation(ax, values, title, limit=None):
        values = values[::max(1, len(values) // 12000)] / scale
        ax.scatter(values.real, values.imag, s=3, alpha=0.35)
        ax.axhline(0, color="gray", lw=0.5)
        ax.axvline(0, color="gray", lw=0.5)
        ax.set(title=title, xlabel="I", ylabel="Q")
        ax.grid(alpha=0.3)
        ax.set_aspect("equal", adjustable="box")
        if limit:
            ax.set(xlim=(-limit, limit), ylim=(-limit, limit))

    fig, axes = plt.subplots(1, 3, figsize=(13, 4))
    for ax, key, title in zip(axes, ("raw", "corrected", "filtered"),
                              ("Исходный I/Q", "Поправка частоты и фазы", "После согласованного фильтра")):
        constellation(ax, result[key], title)
    fig.tight_layout()
    fig.savefig(output / "processing.png", dpi=140)
    plt.close(fig)

    columns = min(5, sps)
    rows = (sps + columns - 1) // columns
    fig, axes = plt.subplots(rows, columns, figsize=(3 * columns, 3 * rows), squeeze=False)
    limit = max(1.3, float(np.percentile(abs(result["filtered"]) / scale, 99.8)) * 1.1)
    for phase, ax in enumerate(axes.flat):
        if phase >= sps:
            ax.set_visible(False)
            continue
        constellation(ax, result["phases"][phase], f"Фаза {phase}", limit)
        if phase == result["best_phase"]:
            ax.set_title(f"Фаза {phase}: максимум энергии", color="darkgreen")
    fig.suptitle("Выбор одного отсчёта на символ; общие масштаб и фазовая поправка")
    fig.tight_layout()
    fig.savefig(output / "phases.png", dpi=140)
    plt.close(fig)

    fig, axes = plt.subplots(1, 2, figsize=(11, 4))
    eye = result["filtered"].real / scale
    for n in range(0, min(len(eye) - 2 * sps + 1, 200 * sps), sps):
        axes[0].plot(np.arange(2 * sps) / sps, eye[n:n + 2 * sps], color="royalblue", alpha=0.12)
    axes[0].set(title="Глазковая диаграмма после фильтра", xlabel="Время / Ts", ylabel="I")
    axes[1].plot(range(sps), result["power"] / result["power"].max(), "o-")
    axes[1].set(title="Средняя энергия символьных отсчётов", xlabel="Фаза: индекс PCM по модулю SPS",
                ylabel="Энергия / максимум", xticks=range(sps))
    for ax in axes:
        ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(output / "timing.png", dpi=140)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--start", type=int, default=0, help="Индекс комплексного отсчёта в PCM")
    parser.add_argument("--count", type=int, default=50000)
    parser.add_argument("--sps", type=int, default=10)
    parser.add_argument("--fs", type=float, default=1e6)
    parser.add_argument("--cfo", type=float, help="Задать частотный сдвиг вручную, Гц; 0 — не оценивать")
    parser.add_argument("--output", type=Path, default=Path("experiments/bpsk/output"))
    args = parser.parse_args()
    if args.count > 2_000_000:
        parser.error("Для сравнения фаз достаточно участка до 2 млн отсчётов")
    try:
        raw = read_segment(args.file, args.start, args.count)
        result = analyze(raw, args.sps, args.fs, args.start, args.cfo)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    save_plots(result, args.sps, args.fs, args.output)
    summary = {
        "file": str(args.file), "start": args.start, "samples": len(raw),
        "sps": args.sps, "fs_hz": args.fs, "cfo_hz": result["cfo_hz"],
        "carrier_phase_rad": result["carrier_phase_rad"],
        "best_phase": result["best_phase"],
        "phase_definition": "absolute complex PCM sample index modulo SPS, after causal FIR",
        "phase_power": result["power"].tolist(),
        "selection": "maximum mean symbol-sample energy; heuristic, not a timing PLL",
    }
    (args.output / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    np.savez(args.output / "symbols.npz", symbols=result["phases"][result["best_phase"]],
             phase=result["best_phase"], cfo_hz=result["cfo_hz"])
    print(f"CFO: {result['cfo_hz']:+.2f} Гц; рекомендуемая фаза: {result['best_phase']}")
    print(f"Фаза — индекс в исходном PCM по модулю {args.sps}, с учётом задержки FIR.")
    print(f"Графики и параметры: {args.output}")
    print("Выбор по энергии нужно проверить по созвездиям; декодирование битов ещё не выполняется.")


if __name__ == "__main__":
    main()
