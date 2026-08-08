# Movie Tagger

Generates Markdown summaries for a local movie / TV collection. It scans a
media drive, guesses each movie or TV-show name from the filename, enriches it
from the **TMDB API**, then **augments** it with **Wikipedia** content and
optionally structures it with a **local LLM (Ollama)**. Output:

- one Markdown file per movie / episode, saved **next to the source file**, and
- a consolidated `Movie_Collection.md` containing **both movies and TV series**
  in one queryable file, written to the Movies directory **and** copied to
  `~/Movies/`.

## Architecture

The pipeline runs in two passes:

```
┌─────────────┐   ┌──────────────────┐   ┌──────────────────────────┐
│  scanner.py │ → │  cli.py          │ → │  augment.py               │
│  walk drive │   │  TMDB enrichment │   │  Wikipedia + local LLM   │
└─────────────┘   └──────────────────┘   └──────────────────────────┘
```

### Pass 1 — TMDB enrichment (`cli.py`)

- `scanner.py` walks the drive, classifies each file as a movie or TV episode,
  and skips macOS `._AppleDouble` sidecars, hidden (dot-prefixed) directories
  (e.g. `.risque`), and the `spicy` folder (personal adult content).
- `name_parser.py` guesses the title from the messy filename — strips release
  tags (1080p, x265, YTS, WEBRip...), extracts the year, and parses `SxxEyy`
  episode numbers (including scene-style `S03E3_0` = episode 30).
- `fetcher.py` looks up plot, release date, and cast from the **TMDB API**,
  rate-limited to ~300 ms between requests with 429 backoff.

### Pass 2 — Wikipedia augmentation (`augment.py`)

Runs **after** the TMDB pass and fills the gaps TMDB leaves empty:

- **Movies** — full cast from the Wikipedia infobox `starring` field when TMDB
  cast is missing or sparse.
- **TV episodes** — per-episode title, air date, plot, and cast from the show's
  Wikipedia episode table. It finds the "List of `<show>` episodes" page,
  locates the correct season block, and pulls the Nth `{{Episode list}}`
  template. When TMDB episode cast is empty, it falls back to the show's main
  cast from the show page infobox.

The Wikipedia client uses the MediaWiki API with retry/backoff on rate limits.

### Local LLM structuring (optional)

With `--llm`, `augment.py` sends the raw scraped Wikipedia text to an **Ollama
model** to structure it into clean, grammatical prose — e.g. turning a messy
episode summary into polished sentences, or a raw cast list into a clean
comma-separated list.

The LLM is selected with a **preferred-then-fallback** strategy:

1. It first sends the query to the preferred model, `glm-5.2:cloud`. This is a
   cloud-only model that Ollama routes to remotely — it is not installed
   locally, so the client does not gate on local availability. It simply sends
   the query and waits for the response.
2. Only if that call actually fails does it fall back to the local
   `ministral-3:3b` model.

Override either with `--model` (preferred) and `--fallback-model` (fallback).
No data leaves your machine when the local fallback is used.

## Requirements

- Python 3.10+
- A free TMDB API key (https://www.themoviedb.org/settings/api)
- Optional: Ollama with a local model for the `--llm` structuring step. The
  preferred `glm-5.2:cloud` model is a cloud-only model routed via Ollama and
  is tried first; if that call fails, the local `ministral-3:3b` model is used
  as fallback.

## Setup

```bash
python3 -m venv venv
./venv/bin/pip install -e .
```

Create a `.env` file in the project root (already gitignored):

```
TMDB_API_KEY=your_key_here
```

## Usage

```bash
# Step 1: Full scan + TMDB enrichment
./venv/bin/python -m movie_tagger --scan "/Volumes/Audio Video"

# Step 2: Augment with Wikipedia (fills missing cast / episode details)
./venv/bin/python -m movie_tagger.augment --scan "/Volumes/Audio Video"

# Step 2 with local LLM structuring (Ollama) for cleaner prose
./venv/bin/python -m movie_tagger.augment --scan "/Volumes/Audio Video" --llm

# Step 2 with explicit model overrides (preferred + fallback)
./venv/bin/python -m movie_tagger.augment --scan "/Volumes/Audio Video" --llm \
    --model glm-5.2:cloud --fallback-model ministral-3:3b

# Dry run — scan and parse filenames only, no network
./venv/bin/python -m movie_tagger --scan "/Volumes/Audio Video" --dry-run

# Process only the first N items (useful for testing)
./venv/bin/python -m movie_tagger --scan "/Volumes/Audio Video" --limit 5
```

## Project layout

```
movie_tagger/
├── ABOUT.md            # project description (gitignored — contains API key)
├── .env                # TMDB credentials (gitignored)
├── .gitignore
├── pyproject.toml
├── requirements.txt
├── venv/               # virtual environment (gitignored)
└── src/movie_tagger/
    ├── cli.py          # pass 1: TMDB enrichment entry point
    ├── scanner.py      # walks the drive, classifies files, skips excluded dirs
    ├── name_parser.py  # guesses names from filenames
    ├── fetcher.py      # TMDB API lookups
    ├── augment.py      # pass 2: Wikipedia augmentation + optional LLM structuring
    └── generator.py    # renders Markdown output
```

## Notes

- macOS `._AppleDouble` sidecar files are skipped automatically.
- Hidden directories and the `spicy` folder are excluded from the scan.
- TMDB free tier is rate-limited (40 req / 10 s); the client keeps a
  conservative ~300 ms gap between requests and backs off on 429s.
- The Wikipedia client retries with backoff on rate limits.
- The consolidated file is overwritten each run. A `--limit N` run produces a
  truncated consolidated file — always do a full run for the real output.
