"""Walk the media drive and classify every video file as movie or TV episode."""

from __future__ import annotations

from pathlib import Path

from .name_parser import ParsedItem, parse_path

VIDEO_EXTENSIONS = {".mp4", ".mkv", ".avi", ".mov", ".m4v", ".wmv", ".flv", ".ts"}

# Directory names to skip entirely (case-insensitive). The user keeps personal
# adult content in a folder named "spicy" and does not want it listed.
EXCLUDED_DIRS = {"spicy"}


def is_video_file(path: Path) -> bool:
    return path.suffix.lower() in VIDEO_EXTENSIONS


def is_apple_double(path: Path) -> bool:
    """Skip macOS ._AppleDouble sidecar files."""
    return path.name.startswith("._")


def is_hidden_dir(path: Path) -> bool:
    """Skip hidden (dot-prefixed) directories, e.g. .risque, .Spotlight-V100."""
    return any(part.startswith(".") for part in path.parts)


def is_excluded_dir(path: Path) -> bool:
    """True if any path component is an excluded directory name."""
    return any(part.lower() in EXCLUDED_DIRS for part in path.parts)


def scan_directory(root: Path) -> list[ParsedItem]:
    """Recursively scan a directory and return parsed items for every video file."""
    items: list[ParsedItem] = []
    if not root.exists():
        return items

    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if is_apple_double(path):
            continue
        if is_hidden_dir(path):
            continue
        if is_excluded_dir(path):
            continue
        if not is_video_file(path):
            continue
        items.append(parse_path(path))

    return items
