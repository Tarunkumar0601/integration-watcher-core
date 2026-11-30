"""Lockfile / manifest readers, one per package ecosystem.

Every collector exposes ``collect(root: Path) -> list[Component]`` and must be
read-only: it parses files and never imports or executes project code.
"""

from __future__ import annotations

from pathlib import Path

from integration_watch_core.collectors import composer, go, maven, npm, nuget, pypi, rubygems
from integration_watch_core.models import GO, MAVEN, NPM, NUGET, PACKAGIST, PYPI, RUBYGEMS, Component

COLLECTORS = {
	PYPI: pypi.collect,
	NPM: npm.collect,
	PACKAGIST: composer.collect,
	MAVEN: maven.collect,
	RUBYGEMS: rubygems.collect,
	NUGET: nuget.collect,
	GO: go.collect,
}


def collect_all(
	root: Path, ecosystems: list[str] | None = None, python_envs: list[Path] | None = None
) -> tuple[list[Component], list[str]]:
	"""Run collectors; returns (components, warnings). A broken file never aborts the scan."""
	components: list[Component] = []
	warnings: list[str] = []
	for ecosystem, collector in COLLECTORS.items():
		if ecosystems and ecosystem not in ecosystems:
			continue
		try:
			if ecosystem == PYPI:
				found, warns = collector(root, python_envs=python_envs)
			else:
				found, warns = collector(root)
		except Exception as exc:  # defensive: one ecosystem failing must not hide the others
			warnings.append(f"{ecosystem} collector failed: {exc}")
			continue
		components.extend(found)
		warnings.extend(warns)
	return components, warnings
