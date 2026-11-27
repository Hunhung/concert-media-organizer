import argparse
import json
import wave
from pathlib import Path

import numpy as np

from audio_features import FRAME_RATE, read_features


def read_audio(path):
    with wave.open(str(path), 'rb') as source:
        duration = source.getnframes() / source.getframerate()
    features = read_features(path).astype(np.float32)
    return duration, features


def best_offsets(query, reference, query_spectra):
    minimum = min(8 * FRAME_RATE, min(len(query), len(reference)) * 3 // 4)
    if minimum < 3 * FRAME_RATE:
        return []
    size = 1 << (len(query) + len(reference) - 2).bit_length()
    if size not in query_spectra:
        query_spectra[size] = np.fft.rfft(query[:, ::2], n=size, axis=0)
    ref_fft = np.fft.rfft(reference[:, ::2], n=size, axis=0)
    cross = np.fft.irfft(np.einsum('ij,ij->i', query_spectra[size], ref_fft.conj()), n=size)
    offsets = np.arange(minimum - len(reference), len(query) - minimum + 1)
    overlap = np.minimum(len(query), offsets + len(reference)) - np.maximum(0, offsets)
    scores = cross[offsets] / np.sqrt(overlap)
    results = []
    for _ in range(4):
        best = int(np.argmax(scores))
        if scores[best] <= 0:
            break
        results.append(int(offsets[best]))
        scores[max(0, best - FRAME_RATE):best + FRAME_RATE + 1] = 0
    return results


def verify_offset(query, reference, offset):
    start = max(offset, 0)
    end = min(len(query), offset + len(reference))
    duration = end - start
    window = min(8 * FRAME_RATE, duration)
    starts = sorted(set(range(0, duration - window + 1, 2 * FRAME_RATE)) | {duration - window})
    products = np.einsum('ij,ij->i', query[start:end], reference[start - offset:end - offset])
    sums = np.r_[0, np.cumsum(products)]
    values = [(float((sums[t + window] - sums[t]) / window), t) for t in starts]
    best = max(values)[0]
    threshold = max(0.18, min(0.30, best * 0.55))
    intervals = []
    for score, position in values:
        if score < threshold:
            continue
        if intervals and position <= intervals[-1][1]:
            intervals[-1][1] = position + window
        else:
            intervals.append([position, position + window])
    seconds = lambda ticks: round(ticks / FRAME_RATE, 2)
    return {
        'score': round(best, 4),
        'offset': seconds(offset),
        'ranges': [[seconds(start + left), seconds(start + right)] for left, right in intervals],
        'windows': sum(score >= threshold for score, _ in values),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('originals', type=Path)
    parser.add_argument('references', nargs='+', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if len({path.stem.casefold() for path in args.references}) != len(args.references):
        parser.error('参考片文件名主体必须唯一')
    references = {str(path): read_audio(path)[1] for path in args.references}
    with args.output.open('x', encoding='utf-8') as output:
        for path in sorted(args.originals.glob('*.wav')):
            duration, query = read_audio(path)
            spectra = {}
            matches = []
            for name, reference in references.items():
                if Path(name).resolve() == path.resolve():
                    continue
                offsets = best_offsets(query, reference, spectra)
                candidates = [verify_offset(query, reference, offset) for offset in offsets]
                candidates.sort(key=lambda item: (item['score'], item['windows']), reverse=True)
                if candidates and candidates[0]['score'] >= 0.16:
                    matches.append({'reference': Path(name).stem, 'candidates': candidates})
            print(path.stem, len(matches), flush=True)
            output.write(json.dumps({'name': path.stem, 'duration': duration, 'matches': matches}, ensure_ascii=False) + '\n')
            output.flush()


if __name__ == '__main__':
    main()
