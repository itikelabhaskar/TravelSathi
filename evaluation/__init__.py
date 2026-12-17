"""Shared paths for development and the source-only submission."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "src" if (ROOT / "src/app").is_dir() else ROOT
