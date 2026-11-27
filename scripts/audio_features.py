import argparse
import wave
from pathlib import Path

import numpy as np


FRAME_RATE = 25
SAMPLE_RATE = 8000
HOP = SAMPLE_RATE // FRAME_RATE
FRAME_SIZE = 1024
WINDOW = 8 * FRAME_RATE
STEP = 4 * FRAME_RATE


def read_features(path):
    with wave.open(str(path), "rb") as source:
        if (source.getframerate(), source.getnchannels(), source.getsampwidth()) != (SAMPLE_RATE, 1, 2):
            raise ValueError(f"需要 8000 Hz 单声道 PCM16 WAV：{path.name}")
        samples = np.frombuffer(source.readframes(source.getnframes()), dtype="<i2")
    edges = np.unique(np.geomspace(7, 450, 35).astype(int))
    if samples.size < FRAME_SIZE:
        return np.empty((0, len(edges) - 1))
    frames = np.lib.stride_tricks.sliding_window_view(samples, FRAME_SIZE)[::HOP]
    spectrum = np.abs(np.fft.rfft(frames * np.hanning(FRAME_SIZE), axis=1)) ** 2
    bands = np.add.reduceat(spectrum[:, :edges[-1]], edges[:-1], axis=1)
    log_bands = np.log1p(bands)
    radius = FRAME_RATE // 2
    padded = np.pad(log_bands, ((radius, radius), (0, 0)), mode="edge")
    totals = np.vstack((np.zeros((1, bands.shape[1])), padded.cumsum(axis=0)))
    local_mean = (totals[2 * radius + 1:] - totals[:-(2 * radius + 1)]) / (2 * radius + 1)
    features = log_bands - local_mean
    return features / np.maximum(np.linalg.norm(features, axis=1, keepdims=True), 1e-8)


def match(reference, query):
    if min(len(reference), len(query)) < WINDOW:
        return []
    fft_size = 1 << (len(reference) + WINDOW - 2).bit_length()
    ref_fft = np.fft.rfft(reference, n=fft_size, axis=0)
    last_start = len(query) - WINDOW
    starts = sorted(set(range(0, last_start + 1, STEP)) | {last_start})
    results = []
    for start in starts:
        segment = query[start:start + WINDOW]
        segment_fft = np.fft.rfft(segment, n=fft_size, axis=0)
        correlation = np.fft.irfft((ref_fft * segment_fft.conj()).sum(axis=1), n=fft_size)
        scores = correlation[:len(reference) - WINDOW + 1] / WINDOW
        best = int(np.argmax(scores))
        alternatives = np.r_[scores[:max(0, best - FRAME_RATE)], scores[best + FRAME_RATE + 1:]]
        runner_up = float(alternatives.max()) if alternatives.size else 0.0
        results.append((float(scores[best]), runner_up, start / FRAME_RATE, best / FRAME_RATE))
    return sorted(results, reverse=True)


def main():
    parser = argparse.ArgumentParser(description="用音频比对同一场演出的不同录制。时间单位为秒。")
    parser.add_argument("reference", type=Path)
    parser.add_argument("queries", nargs="+", type=Path)
    arguments = parser.parse_args()
    reference = read_features(arguments.reference)
    for path in arguments.queries:
        results = match(reference, read_features(path))
        print(f"\n{path.name}")
        if not results:
            print("可比较音频少于 8 秒。")
        for score, runner_up, query_start, ref_start in results[:6]:
            print(f"素材 {query_start:6.2f}  参考 {ref_start:6.2f}  偏移 {ref_start - query_start:+7.2f}  相似度 {score:.3f}  次佳 {runner_up:.3f}")


if __name__ == "__main__":
    main()
