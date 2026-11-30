"""Project tree walking shared by collectors and the API scan."""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

# Directories never worth descending into: dependency stores, build output,
# VCS metadata. Python envs are handled by the PyPI collector explicitly.
SKIP_DIRS = {
	".git",
	".hg",
	".svn",
	"node_modules",
	"vendor",
	"target",
	"build",
	"dist",
	"bin",
	"obj",
	"__pycache__",
	".venv",
	"venv",
	"env",
	".tox",
	".mypy_cache",
	".pytest_cache",
	".ruff_cache",
	".next",
	".nuxt",
	".gradle",
	".idea",
	".vscode",
	"bower_components",
	"site-packages",
	"logs",
	"coverage",
}


def _descend(parent: Path, name: str) -> bool:
	if name in SKIP_DIRS or (name.startswith(".") and name != ".github"):
		return False
	# Frappe bench "sites/" holds site files and backups, not code.
	if name == "sites" and (parent / name / "apps.txt").exists():
		return False
	return True


def iter_files(root: Path, names: set[str] | None = None, suffixes: set[str] | None = None) -> Iterator[Path]:
	"""Yield files under ``root`` matching exact ``names`` or ``suffixes``.

	Symlinked directories are not followed, so a bench's ``apps/*`` links and
	cyclic links can't cause double counting or infinite walks.
	"""
	root = Path(root)
	files = [root] if root.is_file() else _listing(root)
	for path in files:
		if (names and path.name in names) or (suffixes and path.suffix.lower() in suffixes):
			yield path


_LISTINGS: dict[str, list[Path]] = {}


def _listing(root: Path) -> list[Path]:
	"""Walk once per scan; every collector and the API scan reuse the listing."""
	key = str(root.resolve())
	if key not in _LISTINGS:
		files = []
		for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
			dirnames[:] = sorted(d for d in dirnames if _descend(Path(dirpath), d))
			files.extend(Path(dirpath) / f for f in sorted(filenames))
		_LISTINGS[key] = files
	return _LISTINGS[key]


def clear_cache() -> None:
	"""Forget cached listings; call at the start of each scan (long-lived processes)."""
	_LISTINGS.clear()


def rel(path: Path, root: Path) -> str:
	"""Path relative to the scan root, for reports (string math: no filesystem calls)."""
	root_s = os.path.abspath(root)
	path_s = os.path.abspath(path)
	if root_s == path_s:
		return os.path.basename(path_s)
	if path_s.startswith(root_s.rstrip(os.sep) + os.sep):
		return os.path.relpath(path_s, root_s)
	return str(path)
