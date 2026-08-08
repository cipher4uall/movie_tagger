"""Fetch movie / TV metadata from the TMDB API, with Wikipedia fallback.

TMDB is the primary source (covers movies AND per-episode TV data in one
well-documented API). Wikipedia is used as a fallback for plot/cast when TMDB
has nothing useful.

Rate limiting: TMDB free tier allows 40 requests / 10 seconds. We keep a
conservative ~1 request per 300ms and a small retry/backoff on 429s.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from typing import Any

import requests

from .name_parser import ParsedItem

TMDB_BASE = "https://api.themoviedb.org/3"
MIN_INTERVAL = 0.3  # seconds between requests


@dataclass
class MediaInfo:
    """Enriched metadata for one item."""

    title: str
    year: int | None = None
    release_date: str | None = None
    plot: str | None = None
    cast: list[str] = field(default_factory=list)
    critics_summary: str | None = None
    audience_summary: str | None = None
    source: str = "TMDB"
    matched: bool = False
    error: str | None = None


class TMDBClient:
    def __init__(self, api_key: str | None = None):
        self.api_key = api_key or os.getenv("TMDB_API_KEY", "")
        self.session = requests.Session()
        self.session.headers.update(
            {"Accept": "application/json", "User-Agent": "movie-tagger/0.1"}
        )
        self._last_request = 0.0

    def _get(self, url: str, params: dict[str, Any]) -> dict[str, Any] | None:
        """Rate-limited GET with 429 backoff."""
        if not self.api_key:
            return None
        params = dict(params)
        params["api_key"] = self.api_key

        for attempt in range(3):
            now = time.monotonic()
            wait = self._last_request + MIN_INTERVAL - now
            if wait > 0:
                time.sleep(wait)
            self._last_request = time.monotonic()

            try:
                resp = self.session.get(url, params=params, timeout=15)
            except requests.RequestException as exc:
                if attempt == 2:
                    return None
                time.sleep(1 * (attempt + 1))
                continue

            if resp.status_code == 429:
                time.sleep(2 * (attempt + 1))
                continue
            if resp.status_code != 200:
                return None
            return resp.json()
        return None

    # -- search -----------------------------------------------------------
    def search_movie(self, title: str, year: int | None = None) -> dict | None:
        params = {"query": title, "include_adult": "false"}
        if year:
            params["year"] = year
        data = self._get(f"{TMDB_BASE}/search/movie", params)
        if not data or not data.get("results"):
            return None
        return data["results"][0]

    def search_tv(self, title: str) -> dict | None:
        data = self._get(f"{TMDB_BASE}/search/tv", {"query": title})
        if not data or not data.get("results"):
            return None
        return data["results"][0]

    # -- details ----------------------------------------------------------
    def movie_details(self, movie_id: int) -> dict | None:
        return self._get(f"{TMDB_BASE}/movie/{movie_id}", {"append_to_response": "credits"})

    def tv_details(self, tv_id: int) -> dict | None:
        return self._get(f"{TMDB_BASE}/tv/{tv_id}", {"append_to_response": "credits"})

    def episode_details(self, tv_id: int, season: int, episode: int) -> dict | None:
        return self._get(
            f"{TMDB_BASE}/tv/{tv_id}/season/{season}/episode/{episode}",
            {"append_to_response": "credits"},
        )

    # -- enrichment -------------------------------------------------------
    def enrich_movie(self, item: ParsedItem) -> MediaInfo:
        hit = self.search_movie(item.title, item.year)
        if not hit:
            return MediaInfo(
                title=item.title, year=item.year, matched=False,
                error="No TMDB match",
            )
        details = self.movie_details(hit["id"])
        if not details:
            return MediaInfo(
                title=item.title, year=item.year, matched=False,
                error="TMDB details failed",
            )

        cast = []
        credits = details.get("credits", {})
        for c in credits.get("cast", [])[:10]:
            cast.append(c.get("name", ""))

        return MediaInfo(
            title=details.get("title") or item.title,
            year=details.get("release_date", "")[:4] or item.year,
            release_date=details.get("release_date"),
            plot=details.get("overview"),
            cast=cast,
            source="TMDB",
            matched=True,
        )

    def enrich_episode(self, item: ParsedItem) -> MediaInfo:
        show = self.search_tv(item.title)
        if not show:
            return MediaInfo(
                title=item.title, matched=False, error="No TMDB show match",
            )
        tv_id = show["id"]
        ep = self.episode_details(tv_id, item.season, item.episode)
        if not ep:
            return MediaInfo(
                title=item.title, matched=False, error="Episode not found",
            )

        cast = []
        for c in ep.get("credits", {}).get("cast", [])[:10]:
            cast.append(c.get("name", ""))

        return MediaInfo(
            title=ep.get("name") or item.episode_title or item.title,
            year=item.year,
            release_date=ep.get("air_date"),
            plot=ep.get("overview"),
            cast=cast,
            source="TMDB",
            matched=True,
        )


def wikipedia_fallback(item: ParsedItem) -> MediaInfo | None:
    """Best-effort Wikipedia plot lookup. Returns None if unavailable."""
    try:
        import urllib.parse
        import urllib.request

        query = urllib.parse.quote(item.title)
        url = (
            "https://en.wikipedia.org/w/api.php"
            f"?action=query&prop=extracts&exintro=1&explaintext=1"
            f"&format=json&titles={query}"
        )
        req = urllib.request.Request(url, headers={"User-Agent": "movie-tagger/0.1"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = resp.read().decode("utf-8")
        import json

        payload = json.loads(data)
        pages = payload.get("query", {}).get("pages", {})
        for page in pages.values():
            extract = page.get("extract")
            if extract:
                return MediaInfo(
                    title=item.title,
                    year=item.year,
                    plot=extract,
                    source="Wikipedia",
                    matched=True,
                )
    except Exception:
        return None
    return None
