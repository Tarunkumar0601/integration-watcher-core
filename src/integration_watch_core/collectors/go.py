"""Go services: go.mod require directives."""

from __future__ import annotations

import re
from pathlib import Path

from integration_watch_core.models import GO, Component
from integration_watch_core.walk import iter_files, rel

_REQ = re.compile(r"^\s*(?:require\s+)?([\w.\-~/]+\.[\w.\-~/]+)\s+(v[\w.\-+]+)")


def collect(root: Path) -> tuple[list[Component], list[str]]:
	components = []
	for path in iter_files(Path(root), names={"go.mod"}):
		in_block = False
		for raw in path.read_text(encoding="utf-8").splitlines():
			line = raw.split("//", 1)[0].rstrip()
			stripped = line.strip()
			if stripped.startswith("require ("):
				in_block = True
				continue
			if in_block and stripped == ")":
				in_block = False
				continue
			if in_block or stripped.startswith("require "):
				m = _REQ.match(stripped)
				if m:
					components.append(Component(GO, m.group(1), m.group(2).lstrip("v"), rel(path, root)))
	return components, []
