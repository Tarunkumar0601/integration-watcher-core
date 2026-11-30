"""Ruby (Rails): Gemfile.lock."""

from __future__ import annotations

import re
from pathlib import Path

from integration_watch_core.models import RUBYGEMS, Component
from integration_watch_core.walk import iter_files, rel

# "    stripe (12.6.0)" or "    nokogiri (1.16.0-x86_64-linux)"; exactly 4 spaces = a resolved spec
_SPEC = re.compile(r"^ {4}([A-Za-z0-9_.\-]+) \(([^)\s]+)\)$")
_PLATFORM = re.compile(r"-(x86|x64|arm|aarch|java|universal|mingw|mswin|darwin|linux).*$")


def collect(root: Path) -> tuple[list[Component], list[str]]:
	components = []
	for path in iter_files(Path(root), names={"Gemfile.lock", "gems.locked"}):
		in_specs = False
		for line in path.read_text(encoding="utf-8").splitlines():
			if line.strip() == "specs:":
				in_specs = True
				continue
			if line and not line.startswith(" "):
				in_specs = False
			if in_specs:
				m = _SPEC.match(line)
				if m:
					components.append(
						Component(RUBYGEMS, m.group(1), _PLATFORM.sub("", m.group(2)), rel(path, root))
					)
	return components, []
