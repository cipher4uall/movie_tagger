"""Command-line entry point for Movie Tagger.

Usage:
    python -m movie_tagger --scan "/Volumes/Audio Video"
    python -m movie_tagger --scan "/Volumes/Audio Video" --limit 5
    python -m movie_tagger --scan "/Volumes/Audio Video" --dry-run
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path

from dotenv import load_dotenv

from .fetcher import TMDBClient, wikipedia_fallback
from .generator import write_consolidated, write_item_markdown
from .scanner import scan_directory


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="movie_tagger", description=__doc__)
    parser.add_argument("--scan", required=True, help="Root directory to scan")
    parser.add_argument("--limit", type=int, default=0, help="Only process first N items (0 = all)")
    parser.add_argument("--dry-run", action="store_true", help="Scan and parse only, no network")
    parser.add_argument("--out", default=None, help="Consolidated output directory (default: <scan>/Movies)")
    args = parser.parse_args(argv)

    # Load .env from the project root (one level up from src/movie_tagger).
    project_root = Path(__file__).resolve().parent.parent.parent
    load_dotenv(project_root / ".env")

    root = Path(args.scan)
    if not root.exists():
        print(f"ERROR: scan root not found: {root}", file=sys.stderr)
        return 1

    print(f"Scanning {root} ...")
    items = scan_directory(root)
    print(f"Found {len(items)} video files "
          f"({sum(1 for i in items if i.kind == 'movie')} movies, "
          f"{sum(1 for i in items if i.kind == 'tv')} TV episodes)")

    if args.limit:
        items = items[: args.limit]

    if args.dry_run:
        for item in items:
            tag = f"[{item.kind}]"
            extra = ""
            if item.kind == "tv":
                extra = f" S{item.season:02d}E{item.episode:02d}"
            print(f"{tag} {item.title}{extra}  <-  {item.source_path.name}")
        return 0

    api_key = os.getenv("TMDB_API_KEY", "")
    if not api_key:
        print("ERROR: TMDB_API_KEY not set. Check .env", file=sys.stderr)
        return 1

    client = TMDBClient(api_key)

    # Output dir for per-item markdown: same directory as each source file.
    # Consolidated output: <scan>/Movies (or --out).
    out_dir = Path(args.out) if args.out else root / "Movies"
    out_dir.mkdir(parents=True, exist_ok=True)

    enriched: list[tuple] = []
    for i, item in enumerate(items, 1):
        print(f"[{i}/{len(items)}] {item.title} ...", end=" ", flush=True)
        if item.kind == "movie":
            info = client.enrich_movie(item)
            if not info.matched:
                fb = wikipedia_fallback(item)
                if fb:
                    info = fb
        else:
            info = client.enrich_episode(item)
            if not info.matched:
                fb = wikipedia_fallback(item)
                if fb:
                    info = fb

        enriched.append((item, info))
        if info.matched:
            print("OK")
        else:
            print(f"NO MATCH ({info.error or 'unknown'})")

        # Write per-item markdown next to the source file.
        try:
            write_item_markdown(item, info, item.source_path.parent)
        except OSError as exc:
            print(f"  ! could not write next to source: {exc}")

    # Consolidated file.
    consolidated = out_dir / "Movie_Collection.md"
    write_consolidated(enriched, consolidated)
    print(f"\nConsolidated file written to: {consolidated}")

    # Also copy the consolidated file to the user's ~/Movies directory.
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
