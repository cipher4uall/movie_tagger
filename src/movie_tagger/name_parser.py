"""Guess movie / TV-show names from filenames and folder names.

Handles the messy real-world naming seen on the "Audio Video" drive:

Movies:
    A.Make.Or.Break.Holiday.2025.1080p.WEBRip.x265.10bit.AAC-[YTS.LT].mp4
    Monty.Python's.Life.Of.Brian.BluRay.720p.mp4
    Ghost.in.the.Machine.2026.1080p.WEB-DL.AAC2.0.H.264.mkv
    The.Devil.Wears.Prada.2.2026.mkv
    Motor City 2025/Motor.City.2025.1080p.CAMRip.Legendado.mkv

TV:
    Adolescence.S01E02.Episode.2.1080p.WEB-DL.AAC5.1.x265-PSYPHER.mkv
    Mr. Robot S04E06 406 Not Acceptable.mkv
    Mr.Robot.S01E04.eps1.3_da3m0ns.mp4.1080p.10bit.BluRay.6CH.x265.HEVC-PSA.mkv
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

# ---------------------------------------------------------------------------
# Release / quality tags that carry no title information. Stripped greedily.
# ---------------------------------------------------------------------------
RELEASE_TAGS = [
    r"\b\d{3,4}p\b",            # 720p, 1080p, 2160p
    r"\b4k\b",
    r"\buhd\b",
    r"\bp7\b",                  # Dolby Vision profile 7
    r"(?-i:\b[iI][tT]\b)",      # iTunes release group (iT/IT, never lowercase "it")
    r"\bweb[- ]?dl\b",
    r"\bweb[- ]?rip\b",
    r"\bweb\b",
    r"\bblu[- ]?ray\b",
    r"\bbd[- ]?rip\b",
    r"\bcam[- ]?rip\b",
    r"\bhd[- ]?rip\b",
    r"\bbr[- ]?rip\b",
    r"\bx26[45]\b",             # x264, x265
    r"\bh\.?26[45]\b",          # H.264, H.265
    r"\bhevc\b",
    r"\bavc\b",
    r"\b10bit\b",
    r"\b8bit\b",
    r"\baac\b",
    r"\baac\d(?:\.\d)?\b",
    r"\bddp?\d(?:\.\d)?\b",     # DDP5.1, DD5.1
    r"\batmos\b",
    r"\bdv\b",
    r"\bhdr\b",
    r"\bhdr10\+?p?\b",           # HDR10, HDR10+, HDR10P
    r"\bdvd[- ]?rip\b",          # DVDRip
    r"\b6ch\b",
    r"\b5\.1\b",
    r"\b7\.1\b",
    r"\b2\.0\b",
    r"\blegendado\b",
    r"\bdublado\b",
    r"\bmulti\b",
    r"\bdual\b",
    r"\bproper\b",
    r"\brepack\b",
    r"\bextended\b",
    r"\bunrated\b",
    r"\bimax\b",
    r"\bremux\b",
    r"\b[0-9]{3,4}mb\b",
    r"\b[0-9.]+gb\b",
    # Release groups / scene tags (often in brackets or after a dash)
    r"\[[^\]]*\]",              # [1080p], [YTS.LT], [WEBRip] ...
    r"-[A-Z0-9._]+$",           # -YTS.LT, -PSYPHER, -PSA, -BYNDR
]

# Combined, case-insensitive
_TAG_RE = re.compile("|".join(RELEASE_TAGS), re.IGNORECASE)

# Year in parentheses: (2025)  or  dotted: .2025.
_YEAR_PAREN_RE = re.compile(r"\((\d{4})\)")
_YEAR_DOTTED_RE = re.compile(r"\.(\d{4})\b")

# TV episode pattern: S01E02, S01E02E03, "S4 E6", or scene-style S03E3_0 (= S03E30)
_EPISODE_RE = re.compile(
    r"\bS(\d{1,2})\s*E(\d{1,2})(?:_(\d+))?(?:\s*E(\d{1,2}))?\b", re.IGNORECASE
)

# Common words that should stay lowercase-ish in a title (kept simple).
_LOWER_WORDS = {"a", "an", "the", "and", "of", "or", "in", "on", "for", "to"}


@dataclass
class ParsedItem:
    """A single parsed media item."""

    kind: str                      # "movie" | "tv"
    title: str                     # clean title (movie) or show name (tv)
    year: int | None = None
    season: int | None = None      # tv only
    episode: int | None = None     # tv only
    episode_title: str | None = None  # tv only
    source_path: Path = field(default=None)  # the video file
    raw_name: str = field(default="")       # original stem for reference


def _clean_title(raw: str) -> str:
    """Normalise a raw title fragment: dots->spaces, collapse, title-case."""
    t = raw.replace(".", " ").replace("_", " ")
    t = re.sub(r"\s+", " ", t).strip()
    # Remove stray separators
    t = t.strip(" -_[]()")
    if not t:
        return ""
    words = t.split(" ")
    out = []
    for i, w in enumerate(words):
        if not w:
            continue
        low = w.lower()
        if low in _LOWER_WORDS and i != 0 and i != len(words) - 1:
            out.append(low)
        else:
            out.append(w[0].upper() + w[1:] if w[0].isalpha() else w)
    return " ".join(out)


def _strip_tags(text: str) -> str:
    """Remove release/quality tags from a string."""
    out = _TAG_RE.sub(" ", text)
    out = re.sub(r"\s+", " ", out).strip()
    return out


def parse_movie(stem: str, folder: str | None = None) -> ParsedItem:
    """Parse a movie filename (and optionally its parent folder)."""
    raw = stem
    year = None

    # 1. Year from parentheses first (most reliable): "Title (2025)"
    m = _YEAR_PAREN_RE.search(raw)
    if m:
        year = int(m.group(1))
        raw = raw[: m.start()] + " " + raw[m.end():]

    # 2. Strip release tags
    raw = _strip_tags(raw)

    # 3. Year from dotted form if not already found: "Title.2025"
    if year is None:
        m = _YEAR_DOTTED_RE.search(raw)
        if m:
            year = int(m.group(1))
            raw = raw[: m.start()] + " " + raw[m.end():]

    title = _clean_title(raw)

    # 4. If the filename gave a weak/empty title, fall back to the folder name.
    if (not title or len(title) < 3) and folder:
        f = _strip_tags(folder)
        m = _YEAR_PAREN_RE.search(f)
        if m and year is None:
            year = int(m.group(1))
            f = f[: m.start()] + " " + f[m.end():]
        title = _clean_title(f)

    return ParsedItem(
        kind="movie",
        title=title,
        year=year,
        source_path=None,
        raw_name=stem,
    )


def parse_tv(stem: str, folder: str | None = None) -> ParsedItem:
    """Parse a TV episode filename into show / season / episode / ep title."""
    raw = stem
    m = _EPISODE_RE.search(raw)
    if not m:
        # No SxxEyy — treat as a movie-ish fallback but flag as tv.
        return ParsedItem(
            kind="tv",
            title=_clean_title(_strip_tags(raw)),
            source_path=None,
            raw_name=stem,
        )

    season = int(m.group(1))
    episode = int(m.group(2))
    # Scene-style S03E3_0 means episode 30 (underscore continues the number).
    if m.group(3):
        episode = int(f"{episode}{m.group(3)}")
    show_part = raw[: m.start()]
    ep_part = raw[m.end():]

    # Episode title: strip tags from the part after SxxEyy.
    ep_title = _clean_title(_strip_tags(ep_part))
    if not ep_title or ep_title.lower().startswith("episode"):
        ep_title = None

    show = _clean_title(_strip_tags(show_part))
    # Drop a trailing parenthesised year from the show name, e.g. "1923 (2022"
    # (the closing paren may already have been stripped by _clean_title).
    show = re.sub(r"\s*\(\d{4}\)?\s*$", "", show).strip()

    # Fall back to folder name for the show if filename part is weak.
    if (not show or len(show) < 3) and folder:
        show = _clean_title(_strip_tags(folder))

    return ParsedItem(
        kind="tv",
        title=show,
        year=None,
        season=season,
        episode=episode,
        episode_title=ep_title,
        source_path=None,
        raw_name=stem,
    )


def parse_path(path: Path) -> ParsedItem:
    """Classify a file path as movie or TV and parse it."""
    stem = path.stem
    folder = path.parent.name if path.parent else None

    # Heuristic: TV if the filename contains an SxxEyy pattern.
    if _EPISODE_RE.search(stem):
        item = parse_tv(stem, folder)
    else:
        item = parse_movie(stem, folder)

    item.source_path = path
    return item
