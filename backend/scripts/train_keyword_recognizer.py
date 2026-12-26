"""Train a local keyword baseline on Mini Speech Commands with speaker separation."""
import argparse
from collections import defaultdict
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
import wave
from zipfile import ZipFile

import numpy as np


LABELS = ("down", "go", "left", "no", "right", "stop", "up", "yes")
SAMPLE_RATE = 16_000
FRAME = 400
HOP = 160
FREQUENCY_BANDS = 20
TIME_BINS = 8


def audio_features(wav_bytes):
    with wave.open(BytesIO(wav_bytes)) as audio:
        if (audio.getnchannels(), audio.getsampwidth(), audio.getframerate()) != (1, 2, SAMPLE_RATE):
            raise ValueError("Expected mono 16-bit PCM at 16 kHz")
        samples = np.frombuffer(audio.readframes(audio.getnframes()), dtype="<i2").astype(np.float32) / 32768
    padded = np.zeros(SAMPLE_RATE, dtype=np.float32)
    samples = samples[:SAMPLE_RATE]
    padded[:len(samples)] = samples
    windows = np.lib.stride_tricks.sliding_window_view(padded, FRAME)[::HOP]
    rms = np.sqrt(np.mean(windows ** 2, axis=1))
    peak = rms.max()
    if peak < 1e-4:
        return np.zeros(FREQUENCY_BANDS * TIME_BINS)
    active = np.flatnonzero(rms > peak * 0.06)
    windows = windows[max(0, active[0] - 2):active[-1] + 3]
    power = np.abs(np.fft.rfft(windows * np.hanning(FRAME))) ** 2
    edges = np.geomspace(2, 199, FREQUENCY_BANDS + 1).round().astype(int)
    # Low-frequency edges can share a bin after rounding.
    log_power = np.column_stack([
        np.log(1e-7 + power[:, start:max(start + 1, end)].mean(axis=1))
        for start, end in zip(edges[:-1], edges[1:])
    ])
    log_power -= log_power.mean(axis=1, keepdims=True)
    steps = np.linspace(0, len(log_power) - 1, TIME_BINS * 3).round().astype(int)
    return log_power[steps].reshape(TIME_BINS, 3, FREQUENCY_BANDS).mean(axis=1).ravel()


def read_examples(path):
    pattern = re.compile(r"mini_speech_commands/([^/]+)/([^/]+)_nohash_\d+\.wav")
    splits = defaultdict(list)
    with ZipFile(path) as archive:
        for name in sorted(archive.namelist()):
            match = pattern.fullmatch(name)
            if not match or match[1] not in LABELS:
                continue
            # Every recording for the same upstream speaker hash stays together.
            bucket = int(hashlib.sha256(match[2].encode()).hexdigest()[:8], 16) % 10
            split = "train" if bucket < 8 else "test"
            splits[split].append((audio_features(archive.read(name)), LABELS.index(match[1]), match[2]))
    for split in ("train", "test"):
        if {label for _, label, _ in splits[split]} != set(range(len(LABELS))):
            raise ValueError(f"Expected all keywords in the {split} split")
    return splits["train"], splits["test"]


def run(path):
    training, test = read_examples(path)
    train_x = np.stack([features for features, _, _ in training])
    center = train_x.mean(axis=0)
    scale = train_x.std(axis=0).clip(min=0.001)
    train_x = (train_x - center) / scale
    train_y = np.eye(len(LABELS))[[label for _, label, _ in training]]
    covariance = train_x.T @ train_x
    weights = np.linalg.solve(covariance + 20 * np.eye(train_x.shape[1]), train_x.T @ (train_y - train_y.mean(axis=0)))
    correct = defaultdict(int)
    totals = defaultdict(int)
    for features, label, _ in test:
        predicted = int(np.argmax((features - center) / scale @ weights + train_y.mean(axis=0)))
        keyword = LABELS[label]
        totals[keyword] += 1
        correct[keyword] += predicted == label
    with path.open("rb") as data:
        digest = hashlib.file_digest(data, "sha256").hexdigest()
    return {
        "dataset": "Mini Speech Commands",
        "dataset_sha256": digest,
        "model": "log-band audio features and multiclass ridge regression",
        "labels": LABELS,
        "train_clips": len(training),
        "test_clips": len(test),
        "train_speakers": len({speaker for _, _, speaker in training}),
        "test_speakers": len({speaker for _, _, speaker in test}),
        "accuracy": round(sum(correct.values()) / len(test), 4),
        "recall_by_keyword": {keyword: round(correct[keyword] / totals[keyword], 4) for keyword in LABELS},
        "parameters": {"center": center.tolist(), "scale": scale.tolist(),
                       "weights": weights.tolist(), "bias": train_y.mean(axis=0).tolist()},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    model = run(args.dataset)
    if args.out:
        args.out.write_text(json.dumps(model, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in model.items() if key != "parameters"}, indent=2))
