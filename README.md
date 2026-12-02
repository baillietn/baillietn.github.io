# baillietn.github.io

Personal portfolio and CV website for Nicolas Bailliet — Data Scientist · ML & LLMs.

## Project Structure

```
.
├── index.html, style.css                   # Portfolio page (hand-written)
├── cv/
│   ├── index.html                          # CV page, GENERATED: do not edit by hand
│   ├── style.css                           # CV page styles
│   ├── fonts/                              # CMU Serif for the Classic CV (SIL OFL)
│   ├── cv-nicolas-bailliet.pdf             # GENERATED: designed CV, A4
│   ├── cv-nicolas-bailliet-classic-a4.pdf  # GENERATED: Classic CV, A4
│   └── cv-nicolas-bailliet-classic-letter.pdf  # GENERATED: Classic CV, US Letter
├── figures/                                # Images
├── _cv/                                    # CV source and generator
│   ├── design.yml                          # Content of the Design CV
│   ├── classic.yml                         # Content of the Classic CV (A4 and US Letter)
│   ├── templates/                          # HTML templates (Jinja2)
│   ├── generate.py                         # Generator
│   └── local/                              # Git-ignored: intermediate files
└── generate-cv.sh                          # Regenerates everything
```

## Editing the CV

Edit the file of the CV you want to change, then run `./generate-cv.sh` and commit the
generated files. The first run creates a Python environment in `.venv/` and downloads Chromium.

Each layout has its own file, which holds exactly what that CV shows, and every version fits
on one page:

| Source | Output | Layout |
|---|---|---|
| `_cv/design.yml` | `cv/index.html`, `cv/cv-nicolas-bailliet.pdf` | designed, with photo, A4 |
| `_cv/classic.yml` | `cv/cv-nicolas-bailliet-classic-a4.pdf` | Classic: sober, one column, LaTeX style, A4 |
| `_cv/classic.yml` | `cv/cv-nicolas-bailliet-classic-letter.pdf` | the same Classic text, US Letter |

Write the Classic text for the A4 page, which must fit as is. The US Letter page is shorter:
the generator scales the same text down there, by 1 % steps, until it fits (90 % at most),
and prints the scale it used.

The CV page shows the Design version by default, and the Classic one in A4 or US Letter
with the switches at the top. The URL follows the choice, so a link can open one version
directly: `cv/?style=classic&paper=letter`.

Adding an item to a list (a job, a project, a skill, a bullet) or a whole section under
`sections:` needs no template change: see the comments at the top of each file. The two
files are written separately on purpose (the Design CV tells more, the Classic one is
concise); the contact details and the languages are the same facts twice, and the generator
stops if they differ.

The generator stops with a message if a version no longer fits on one page, if a web font
did not load (the designed CV uses Google Fonts, so generating it needs a network
connection), or if a check fails: the summary must read back word for word from the text
of each PDF (`pdftotext`, package poppler-utils), and some words must not appear on the
site.

`_cv/` starts with an underscore on purpose: GitHub Pages does not publish such folders,
so the CV source and the generator stay out of the public site.
