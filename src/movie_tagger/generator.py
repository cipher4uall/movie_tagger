"""Render Markdown files for movies and TV episodes."""

from __future__ import annotations

from pathlib import Path

from .fetcher import MediaInfo
from .name_parser import ParsedItem


def _cast_line(cast: list[str]) -> str:
    if not cast:
        return "Details not available"
    return ", ".join(cast)


def render_movie(item: ParsedItem, info: MediaInfo) -> str:
    title = info.title or item.title
    lines = [
        f"# {title}",
        "",
        f"- **Source file:** `{item.source_path.name}`",
        f"- **Release date:** {info.release_date or 'Details not available'}",
        f"- **Source:** {info.source}",
        "",
        "## Plot",
        "",
        info.plot or "Details not available",
        "",
        "## Cast",
        "",
        _cast_line(info.cast),
        "",
        "## Critics' Reviews",
        "",
        info.critics_summary or "Details not available",
        "",
        "## Audience Reviews",
        "",
        info.audience_summary or "Details not available",
        "",
    ]
    return "\n".join(lines)


def render_episode(item: ParsedItem, info: MediaInfo) -> str:
    show = item.title
    ep_label = f"S{item.season:02d}E{item.episode:02d}" if item.season else "Episode"
    title = info.title or item.episode_title or f"{show} {ep_label}"
    lines = [
        f"# {show} — {ep_label}: {title}",
        "",
        f"- **Source file:** `{item.source_path.name}`",
        f"- **Air date:** {info.release_date or 'Details not available'}",
        f"- **Source:** {info.source}",
        "",
        "## Plot",
        "",
        info.plot or "Details not available",
        "",
        "## Cast",
        "",
        _cast_line(info.cast),
        "",
    ]
    return "\n".join(lines)


def write_item_markdown(item: ParsedItem, info: MediaInfo, out_dir: Path) -> Path:
    """Write one Markdown file next to the source file (or out_dir)."""
    if item.kind == "movie":
        content = render_movie(item, info)
        base = (info.title or item.title).replace("/", "-")
    else:
        content = render_episode(item, info)
        base = f"{item.title} S{item.season:02d}E{item.episode:02d}".replace("/", "-")

    out_path = out_dir / f"{base}.md"
    out_path.write_text(content, encoding="utf-8")
    return out_path


def write_consolidated(items: list[tuple[ParsedItem, MediaInfo]], out_path: Path) -> Path:
    """Write a single consolidated Markdown file for a collection.

    The file contains BOTH movies and TV series in one place, organised under
    top-level "# Movies" and "# TV Series" sections, with an index at the top
    so the whole collection can be browsed or queried from one file.
    """
    movies = [it for it in items if it[0].kind == "movie"]
    series = [it for it in items if it[0].kind == "tv"]

    lines = ["# Movie & TV Collection", ""]

    # ---- Index ----------------------------------------------------------
    lines.append("## Index")
    lines.append("")
    lines.append(f"- **Movies:** {len(movies)}")
    lines.append(f"- **TV episodes:** {len(series)}")
    lines.append("")
    if movies:
        lines.append("### Movies")
        for item, info in movies:
            lines.append(f"- {info.title or item.title}")
        lines.append("")
    if series:
        lines.append("### TV Series")
        seen = set()
        for item, info in series:
            if item.title not in seen:
                seen.add(item.title)
                lines.append(f"- {item.title}")
        lines.append("")

    # ---- Movies ---------------------------------------------------------
    lines.append("---")
    lines.append("")
    lines.append("# Movies")
    lines.append("")
    for item, info in movies:
        lines.append(f"## {info.title or item.title}")
        lines.append(f"- **Release date:** {info.release_date or 'Details not available'}")
        lines.append(f"- **Cast:** {_cast_line(info.cast)}")
        lines.append(f"- **Source file:** `{item.source_path.name}`")
        lines.append("")
        lines.append(info.plot or "Details not available")
        lines.append("")

    # ---- TV Series ------------------------------------------------------
    lines.append("---")
    lines.append("")
    lines.append("# TV Series")
    lines.append("")
    # Group episodes under their show heading.
    by_show: dict[str, list] = {}
    for item, info in series:
        by_show.setdefault(item.title, []).append((item, info))
    for show_name in sorted(by_show):
        lines.append(f"## {show_name}")
        lines.append("")
        for item, info in by_show[show_name]:
            ep_label = f"S{item.season:02d}E{item.episode:02d}" if item.season else "?"
            lines.append(f"### {ep_label}: {info.title or item.episode_title or ''}")
            lines.append(f"- **Air date:** {info.release_date or 'Details not available'}")
            lines.append(f"- **Cast:** {_cast_line(info.cast)}")
            lines.append("")
            lines.append(info.plot or "Details not available")
            lines.append("")

    out_path.write_text("\n".join(lines), encoding="utf-8")
    return out_path
