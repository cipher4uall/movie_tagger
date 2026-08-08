"""Augment TMDB data with Wikipedia content, then optionally structure it with a local LLM.

This script runs AFTER the initial TMDB enrichment pass. It fills gaps that
TMDB leaves empty:

- Movies: full cast from the Wikipedia infobox `starring` field when TMDB cast
  is missing or sparse.
- TV episodes: per-episode details (title, air date, plot, cast) from the
  show's Wikipedia episode table when TMDB episode data is missing or thin.

It then optionally uses a local LLM (Ollama) to structure the raw scraped
Wikipedia text into clean, consistent fields.

Usage:
    python -m movie_tagger.augment --scan "/Volumes/Audio Video" [--llm]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

from bs4 import BeautifulSoup

from .fetcher import MediaInfo
from .name_parser import ParsedItem
from .scanner import scan_directory

WIKI_API = "https://en.wikipedia.org/w/api.php"
USER_AGENT = "movie-tagger/0.1 (personal media collection; contact: local)"


# ---------------------------------------------------------------------------
# Wikipedia scraping
# ---------------------------------------------------------------------------
def _wiki_request(params: dict) -> dict | None:
    """Call the Wikipedia API with the given query params, with retry/backoff."""
    params = dict(params)
    params["format"] = "json"
    url = WIKI_API + "?" + "&".join(f"{k}={quote(str(v))}" for k, v in params.items())
    for attempt in range(4):
        try:
            req = Request(url, headers={"User-Agent": USER_AGENT})
            with urlopen(req, timeout=20) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            # 429 / throttling — back off and retry.
            if attempt < 3:
                time.sleep(2 * (attempt + 1))
                continue
            return None
    return None


def _get_wikitext(title: str) -> str | None:
    """Fetch the raw wikitext for a Wikipedia page title."""
    data = _wiki_request(
        {
            "action": "query",
            "prop": "revisions",
            "rvprop": "content",
            "rvslots": "main",
            "titles": title,
        }
    )
    if not data:
        return None
    pages = data.get("query", {}).get("pages", {})
    for page in pages.values():
        revs = page.get("revisions") or []
        if revs:
            return revs[0].get("slots", {}).get("main", {}).get("*", "")
    return None


def _search_wiki(query: str) -> str | None:
    """Search Wikipedia and return the best page title, or None."""
    data = _wiki_request(
        {"action": "query", "list": "search", "srsearch": query, "srlimit": 1}
    )
    if not data:
        return None
    results = data.get("query", {}).get("search", [])
    if results:
        return results[0].get("title")
    return None


def _parse_infobox_field(wikitext: str, field_name: str) -> list[str]:
    """Extract a list of names from a Wikipedia infobox field (e.g. starring)."""
    # Match "| starring = ..." up to the next "|" at line start or "}}"
    pattern = re.compile(
        r"\| *" + re.escape(field_name) + r" *= *(.*?)(?=\n\||\n}})", re.S | re.I
    )
    m = pattern.search(wikitext)
    if not m:
        return []
    raw = m.group(1)
    # Strip wiki markup: [[Name|Display]] -> Display, [[Name]] -> Name
    raw = re.sub(r"\[\[([^\]|]*)\|([^\]]*)\]\]", r"\2", raw)
    raw = re.sub(r"\[\[([^\]]*)\]\]", r"\1", raw)
    # Remove templates like {{Plainlist|...}} wrappers
    raw = re.sub(r"\{\{[^}]*\}\}", " ", raw)
    # Split on newlines, commas, bullets
    parts = re.split(r"[\n,•*]", raw)
    names = []
    for p in parts:
        p = p.strip().strip("[]{}")
        if p and not p.startswith("{{") and len(p) > 1:
            names.append(p)
    return names


def scrape_movie_cast(title: str, year: int | None = None) -> list[str]:
    """Fetch full cast for a movie from its Wikipedia infobox."""
    query = f"{title} ({year} film)" if year else f"{title} film"
    page = _search_wiki(query)
    if not page:
        return []
    wikitext = _get_wikitext(page)
    if not wikitext:
        return []
    return _parse_infobox_field(wikitext, "starring")


def scrape_episode_details(show: str, season: int, episode: int) -> dict | None:
    """Fetch per-episode details from a show's Wikipedia episode table.

    Returns a dict with keys: title, air_date, plot, cast (any may be absent).
    """
    # Episode tables usually live on a dedicated "List of <show> episodes" page.
    page = _search_wiki(f"List of {show} episodes")
    if not page:
        page = _search_wiki(f"{show} (TV series)")
    if not page:
        return None
    wikitext = _get_wikitext(page)
    if not wikitext:
        return None

    # Find the season's episode table. Wikipedia uses {{Episode list}} templates.
    # We look for the block for the requested season, then the Nth episode.
    # This is heuristic; fall back to searching the whole page.
    season_blocks = re.split(r"== *Season \d+ *(?:\(\d{4}\))? *==", wikitext)
    # Find which block index corresponds to our season
    season_headers = re.findall(r"== *Season (\d+) *(?:\(\d{4}\))? *==", wikitext)
    target_block = None
    for idx, hdr in enumerate(season_headers):
        if int(hdr) == season:
            target_block = season_blocks[idx + 1] if idx + 1 < len(season_blocks) else None
            break
    block = target_block or wikitext

    # Extract {{Episode list}} templates
    ep_templates = re.findall(r"\{\{Episode list(.*?)\}\}", block, re.S)
    if not ep_templates:
        return None
    if episode - 1 >= len(ep_templates):
        return None
    ep = ep_templates[episode - 1]

    def _field(name: str) -> str | None:
        m = re.search(r"\| *" + re.escape(name) + r" *= *(.*?)(?=\n\||\n\}\})", ep, re.S | re.I)
        if not m:
            return None
        val = m.group(1).strip()
        # Parse {{Start date|2015|6|24}} -> 2015-06-24
        sd = re.search(r"\{\{Start date\|(\d{4})\|(\d{1,2})\|(\d{1,2})", val)
        if sd:
            return f"{sd.group(1)}-{int(sd.group(2)):02d}-{int(sd.group(3)):02d}"
        val = re.sub(r"\[\[([^\]|]*)\|([^\]]*)\]\]", r"\2", val)
        val = re.sub(r"\[\[([^\]]*)\]\]", r"\1", val)
        val = re.sub(r"\{\{[^}]*\}\}", " ", val)
        return val.strip() or None

    return {
        "title": _field("Title"),
        "air_date": _field("OriginalAirDate") or _field("AirDate"),
        "plot": _field("ShortSummary") or _field("Synopsis"),
        "director": _field("DirectedBy"),
        "writer": _field("WrittenBy"),
    }


def scrape_show_cast(show: str) -> list[str]:
    """Fetch the main cast of a TV show from its Wikipedia infobox."""
    page = _search_wiki(f"{show} (TV series)")
    if not page:
        return []
    wikitext = _get_wikitext(page)
    if not wikitext:
        return []
    return _parse_infobox_field(wikitext, "starring")


# ---------------------------------------------------------------------------
# Local LLM structuring (Ollama)
# ---------------------------------------------------------------------------
@dataclass
class LLMConfig:
    model: str = "glm-5.2:cloud"      # preferred model (tried first)
    fallback_model: str = "ministral-3:3b"  # local fallback if preferred fails
    base_url: str = "http://localhost:11434"
    enabled: bool = False


def _ollama_generate(prompt: str, cfg: LLMConfig) -> str | None:
    """Call an Ollama model to structure/clean text.

    Tries the preferred model (default `glm-5.2:cloud`) first. The preferred
    model may be a cloud-only model that Ollama routes to remotely — it will
    not appear in the local model list, so we do NOT gate on availability.
    We simply send the query and wait for the response. Only if the call
    actually fails do we fall back to the local `ministral-3:3b` model.
    """
    import ollama

    client = ollama.Client(host=cfg.base_url)

    # Try the preferred model first (may be cloud-routed via Ollama).
    try:
        resp = client.generate(model=cfg.model, prompt=prompt, stream=False)
        return resp.get("response", "").strip()
    except Exception:
        pass

    # Fall back to the local model if the preferred call failed.
    if cfg.fallback_model != cfg.model:
        try:
            resp = client.generate(model=cfg.fallback_model, prompt=prompt, stream=False)
            return resp.get("response", "").strip()
        except Exception:
            return None
    return None


def structure_with_llm(raw_text: str, kind: str, cfg: LLMConfig) -> str | None:
    """Use a local LLM to turn raw scraped text into a clean summary."""
    if not cfg.enabled:
        return None
    if kind == "movie_cast":
        prompt = (
            "Extract the cast list from the following Wikipedia text. "
            "Return ONLY a comma-separated list of actor names, nothing else.\n\n"
            f"{raw_text}"
        )
    elif kind == "episode_plot":
        prompt = (
            "Rewrite the following raw episode summary into 2-3 clean, "
            "grammatical sentences describing the plot. No spoiler warnings, "
            "no markup.\n\n"
            f"{raw_text}"
        )
    else:
        return None
    return _ollama_generate(prompt, cfg)


# ---------------------------------------------------------------------------
# Augmentation driver
# ---------------------------------------------------------------------------
def _clean_cast_names(names: list[str]) -> list[str]:
    """Filter out template artifacts like 'Plainlist|' from cast lists."""
    out = []
    for n in names:
        n = n.strip()
        if not n or n.lower().startswith("plainlist") or n.startswith("{{"):
            continue
        if n not in out:
            out.append(n)
    return out


def augment_item(item: ParsedItem, info: MediaInfo, cfg: LLMConfig) -> MediaInfo:
    """Augment a single item's MediaInfo with Wikipedia data where TMDB is thin."""
    if item.kind == "movie":
        # Fill cast if TMDB gave none.
        if not info.cast:
            cast = _clean_cast_names(scrape_movie_cast(item.title, item.year))
            if cast:
                info.cast = cast
                info.source = f"{info.source}+Wikipedia"
                if cfg.enabled:
                    structured = structure_with_llm(", ".join(cast), "movie_cast", cfg)
                    if structured:
                        info.cast = [n.strip() for n in structured.split(",") if n.strip()]
    else:
        # Fill episode details if TMDB gave nothing useful.
        if not info.plot or not info.cast:
            ep = scrape_episode_details(item.title, item.season, item.episode)
            if ep:
                if not info.plot and ep.get("plot"):
                    info.plot = ep["plot"]
                    info.source = f"{info.source}+Wikipedia"
                    if cfg.enabled:
                        structured = structure_with_llm(ep["plot"], "episode_plot", cfg)
                        if structured:
                            info.plot = structured
                if not info.release_date and ep.get("air_date"):
                    info.release_date = ep["air_date"]
                    info.source = f"{info.source}+Wikipedia"
        # Fill cast from the show's main cast if TMDB gave none.
        if not info.cast:
            cast = _clean_cast_names(scrape_show_cast(item.title))
            if cast:
                info.cast = cast
                info.source = f"{info.source}+Wikipedia"
    return info


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="movie_tagger.augment", description=__doc__)
    parser.add_argument("--scan", required=True, help="Root directory to scan")
    parser.add_argument("--llm", action="store_true", help="Use local Ollama LLM to structure text")
    parser.add_argument("--model", default="glm-5.2:cloud", help="Preferred Ollama model (tried first)")
    parser.add_argument("--fallback-model", default="ministral-3:3b", help="Fallback Ollama model if preferred unavailable")
    parser.add_argument("--limit", type=int, default=0, help="Only process first N items (0 = all)")
    args = parser.parse_args(argv)

    cfg = LLMConfig(model=args.model, fallback_model=args.fallback_model, enabled=args.llm)
    if args.llm:
        print(f"LLM structuring enabled (model: {cfg.model}, fallback: {cfg.fallback_model})")

    root = Path(args.scan)
    items = scan_directory(root)
    if args.limit:
        items = items[: args.limit]
    print(f"Augmenting {len(items)} items from Wikipedia...")

    # Re-fetch TMDB data so we augment the real enriched state.
    from dotenv import load_dotenv

    project_root = Path(__file__).resolve().parent.parent.parent
    load_dotenv(project_root / ".env")
    from .fetcher import TMDBClient

    client = TMDBClient()
    enriched: list[tuple[ParsedItem, MediaInfo]] = []
    for i, item in enumerate(items, 1):
        if item.kind == "movie":
            info = client.enrich_movie(item)
        else:
            info = client.enrich_episode(item)
        before = (len(info.cast), bool(info.plot))
        info = augment_item(item, info, cfg)
        after = (len(info.cast), bool(info.plot))
        changed = before != after
        print(f"[{i}/{len(items)}] {item.title} {'AUGMENTED' if changed else 'unchanged'}")
        enriched.append((item, info))
        time.sleep(0.2)  # be polite to Wikipedia

    # Regenerate consolidated file AND per-item markdown files.
    from .generator import write_consolidated, write_item_markdown

    out_dir = root / "Movies"
    out_dir.mkdir(parents=True, exist_ok=True)
    consolidated = out_dir / "Movie_Collection.md"
    write_consolidated(enriched, consolidated)
    print(f"\nConsolidated file written to: {consolidated}")

    # Write per-item markdown next to each source file.
    for item, info in enriched:
        try:
            write_item_markdown(item, info, item.source_path.parent)
        except OSError as exc:
            print(f"  ! could not write next to source: {exc}")

    # Copy consolidated to ~/Movies.
    import shutil

    home_movies = Path.home() / "Movies"
    try:
        home_movies.mkdir(parents=True, exist_ok=True)
        shutil.copy2(consolidated, home_movies / consolidated.name)
        print(f"Consolidated file copied to: {home_movies / consolidated.name}")
    except OSError as exc:
        print(f"  ! could not copy to {home_movies}: {exc}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
