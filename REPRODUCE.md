# Reproducing the measurements

Every number in `results.json` and `results_synthetic.json` comes from the two
scripts below.

## Environment

```text
Python    3.12.3
ffmpeg    6.1.1
OS        Linux aarch64 (8 cores)
```

No third-party Python packages are used.

## Data

Two corpora are reported.

**Video corpus (not redistributed).** Four short clips, 76.6 s in total
(H.264 video, AAC audio, 30 fps, sampled at 5 fps). The clips are not
licensed for redistribution, so neither the files nor their identities are
part of this release; only aggregate counts appear in `results.json`, with
clips renamed `clip-1.mp4` ... `clip-4.mp4`. This part cannot be reproduced
end to end without the original files.

**Synthetic corpus (fully reproducible).**

```bash
python3 synth_corpus.py --out results_synthetic.json
```

Generates 383 frames from a seeded generator, runs the same pipeline, and
writes every count plus a store digest. Expected:

```text
frames 383, units 6128, matched 5335 (87.1%), gaps 793
Ard 9007, indexes 7590, digest b43f6ff2...
```

## Video corpus run

```bash
python3 bench_corpus.py \
    --videos clip-1.mp4 clip-2.mp4 clip-3.mp4 clip-4.mp4 \
    --out results.json
```

Takes about two minutes and produces:

- `runs{cells=4}`, `runs{cells=16}`, `runs{cells=64}`
- `reward_ablation`
- `determinism`
- `encoder`

## Expected values (cells = 16)

```text
frames            383
units             6128
matched           4055
gaps              2073
match rate        0.6617
judging time      3.3-5.3 s   (machine-load dependent)
total time        12.1-15.3 s (machine-load dependent)
Ard records       12467
indexes           8940
determinism       identical SHA-256 across two runs
```

Timing is the only quantity that changes between runs; all counts and the
store digest are stable.

## Unit encoder cross-check

```bash
python3 -c "
from Body.field import encode_frame
f = bytes((x*13 + y*29 + 7) & 0xFF for y in range(12) for x in range(16))
b = b''.join(encode_frame(f, 16, 12, cells=16, bins=4))
h = 2166136261
for c in b: h = ((h ^ c) * 16777619) & 0xFFFFFFFF
print(len(b), h)
"
```

Expected: `192 2022565600`.

## Tests

```bash
python3 -m unittest discover -s tests
```

Expected: 62 tests, OK.
