""".NET (ASP.NET): packages.lock.json, *.csproj / *.fsproj / *.vbproj, Directory.Packages.props, packages.config."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path

from integration_watch_core.models import NUGET, Component
from integration_watch_core.walk import iter_files, rel

PROJECT_SUFFIXES = {".csproj", ".fsproj", ".vbproj"}


def _lock(path: Path, root: Path) -> list[Component]:
	data = json.loads(path.read_text(encoding="utf-8-sig"))
	out = []
	for framework in (data.get("dependencies") or {}).values():
		for name, meta in framework.items():
			if meta.get("resolved"):
				out.append(Component(NUGET, name, meta["resolved"], rel(path, root)))
	return out


def _xml(path: Path, root: Path) -> list[Component]:
	tree = ET.parse(path).getroot()  # noqa: S314 - local project file
	out = []
	for el in tree.iter():
		tag = el.tag.split("}", 1)[-1] if isinstance(el.tag, str) else ""
		if tag in ("PackageReference", "PackageVersion"):
			name = el.get("Include") or el.get("Update")
			version = el.get("Version") or next(
				((c.text or "").strip() for c in el if str(c.tag).endswith("Version")), ""
			)
		elif tag == "package":  # packages.config
			name, version = el.get("id"), el.get("version")
		else:
			continue
		version = (version or "").strip("[]() ")
		if name and version and "$(" not in version:
			out.append(Component(NUGET, name, version.split(",")[0], rel(path, root)))
	return out


def collect(root: Path) -> tuple[list[Component], list[str]]:
	components, warnings = [], []
	root = Path(root)
	names = {"packages.lock.json", "Directory.Packages.props", "packages.config"}
	for path in iter_files(root, names=names, suffixes=PROJECT_SUFFIXES):
		try:
			components.extend(_lock(path, root) if path.name == "packages.lock.json" else _xml(path, root))
		except (ET.ParseError, ValueError) as exc:
			warnings.append(f"{rel(path, root)}: {exc}")
	return components, warnings
