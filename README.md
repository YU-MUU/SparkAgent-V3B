# V3B

[![ci](https://github.com/YU-MUU/SparkAgent-V3B/actions/workflows/ci.yml/badge.svg)](https://github.com/YU-MUU/SparkAgent-V3B/actions/workflows/ci.yml)

**Paper** [![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24703782.svg)](https://doi.org/10.5281/zenodo.24703782)
**Code** [![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24681278.svg)](https://doi.org/10.5281/zenodo.24681278)

> **Commercial use notice.** The code in this repository is licensed under the
> GNU Affero General Public License v3.0. Commercial use is permitted **if** you
> comply with the AGPL, including §13: users interacting with a modified
> version over a network must be able to obtain its complete source code.
> If you need to use this work in a closed-source product or service, a
> separate commercial licence is available from the copyright holder:
> **3657523131@qq.com**.

An index-only recognition architecture: raw data live in one store, judgments
are exact byte comparisons against that store, failed comparisons become
affirmative records of insufficient data, and the only numeric quantity is a
reward defined on two events.

```text
repository   https://github.com/YU-MUU/SparkAgent-V3B
contact      3657523131@qq.com
```

## Paper

*V3B: An Index-Only Recognition Architecture with Byte-Exact Matching and
Gap-Driven Reward* — [`paper/main.pdf`](paper/main.pdf) ·
LaTeX source in [`paper/`](paper/).

The paper is licensed under CC BY 4.0; the code is licensed under AGPL-3.0.
See [Licensing](#licensing) for what each covers.

## What is here

```text
Body/v3b.py            judgment core: zones, Ard, indexes, gaps, labels, reward
Body/field.py          vector-field unit encoder (16x12 frame -> 16 units x 12 bytes)
tests/test_v3b.py      62 unit tests
ingest.py              run the architecture on video files
bench_corpus.py        measure the corpus runs, writes results.json
synth_corpus.py        deterministic synthetic corpus, no external data needed
results.json           measured counts for a four-clip corpus
results_synthetic.json measured counts for the synthetic corpus
demo_v3b.py            short runtime report
V3B.md                 design notes (rules and rationale)
paper/                 paper source and PDF
```

## Run

```bash
python3 -m unittest discover -s tests     # 62 tests
python3 demo_v3b.py                       # runtime report
```

## Measure

```bash
# deterministic, needs no external data
python3 synth_corpus.py --out results_synthetic.json

# requires four local clips named clip-1.mp4 ... clip-4.mp4
python3 bench_corpus.py --videos clip-1.mp4 clip-2.mp4 clip-3.mp4 clip-4.mp4 \
                        --out results.json
```

See [`REPRODUCE.md`](REPRODUCE.md) for expected values.

## Rules at a glance

```text
matching    exact byte equality within a zone, never across zones
memory      matching adds an index; raw data never move
gap         an affirmative A-zone record that raw data are insufficient
reward      resolution +2, contradiction -1; affirming produces nothing
labels      an index is the genus of its data; label = hash(id | compressed sources)
methods     derived from objects carrying motion mappings;
            top similarity (|intersection|/|union|) plus set containment,
            ordered by incremental reward totals
```

## Licensing

| Part | Licence | What it means |
|---|---|---|
| Code (`Body/`, `*.py`, tests) | AGPL-3.0-or-later | Free use, including commercial, **if** you comply with the AGPL. Network use triggers the source-disclosure duty (§13). Closed-source use requires a commercial licence. |
| Paper (`paper/`) | CC BY 4.0 | Reuse and redistribution permitted with attribution. |

Copyright (C) 2026 Wenkun Gu <3657523131@qq.com>

The full AGPL text is in [`LICENSE`](LICENSE) and is reproduced unmodified.
The paper's licence is stated in [`paper/README.md`](paper/README.md).

### Why AGPL and not MIT

AGPL keeps the work open even when someone runs it as a network service. If a
company wants to embed the code in a product without publishing its own
source, the AGPL route is closed to them and a commercial licence is the way
in. That is the intended split: open for research and open products, paid for
closed ones.

## Citation

See [`CITATION.cff`](CITATION.cff). After the first Zenodo release the DOI
will be listed here and in the badge above.

## Scope

This repository contains the recognition layer and its evaluation on
pre-recorded video. There is no sensor driver, no actuator code, and no
physical-hardware evaluation in this repository.
