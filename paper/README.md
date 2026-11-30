# Paper

*V3B: An Index-Only Recognition Architecture with Byte-Exact Matching and
Gap-Driven Reward*

```text
main.pdf        compiled paper (11 pages of content, 18 pages total)
main.tex        LaTeX source
refs.bib        bibliography
main.bbl        compiled bibliography (needed when main.tex is compiled alone)
figures/        architecture figure (vector PDF) and the script that draws it
```

## Build

```bash
pdflatex main && bibtex main && pdflatex main && pdflatex main
```

Requires only a standard TeX Live installation (`article`, `amsmath`,
`booktabs`, `graphicx`, `float`, `listings`, `hyperref`, `microtype`).
No TikZ is needed; the figure is a PDF produced by `figures/make_fig.py`.

## Licence

This paper is licensed under **Creative Commons Attribution 4.0
International** (CC BY 4.0): https://creativecommons.org/licenses/by/4.0/

Copyright (C) 2026 Wenkun Gu.
