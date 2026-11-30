"""PHP (Laravel, Symfony, WordPress): composer.lock."""

from __future__ import annotations

import json
from pathlib import Path

from integration_watch_core.models import PACKAGIST, Component
from integration_watch_core.walk import iter_files, rel


def collect(root: Path) -> tuple[list[Component], list[str]]:
	components, warnings = [], []
	for path in iter_files(Path(root), names={"composer.lock"}):
		try:
			data = json.loads(path.read_text(encoding="utf-8"))
		except ValueError as exc:
			warnings.append(f"{rel(path, root)}: {exc}")
			continue
		vendor = path.parent / "vendor"
		for section in ("packages", "packages-dev"):
			for pkg in data.get(section) or []:
				name, version = pkg.get("name"), str(pkg.get("version", ""))
				if not name or not version:
					continue
				install = vendor / name
				components.append(
					Component(
						PACKAGIST,
						name,
						version.lstrip("vV"),
						rel(path, root),
						str(install) if install.is_dir() else None,
					)
				)
	return components, warnings
