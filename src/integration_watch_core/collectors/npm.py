"""JavaScript / TypeScript: package-lock.json, pnpm-lock.yaml, yarn.lock (v1 and berry)."""

from __future__ import annotations

import json
import os
import re
from functools import lru_cache
from pathlib import Path

import yaml

from integration_watch_core.models import NPM, Component
from integration_watch_core.walk import iter_files, rel


def _split_spec(spec: str) -> tuple[str, str]:
	"""'@scope/name@1.2.3' -> ('@scope/name', '1.2.3'); the leading @ is part of the name."""
	at = spec.rfind("@")
	if at <= 0:
		return spec, ""
	return spec[:at], spec[at + 1 :]


def _install_path(lock: Path, name: str) -> str | None:
	return _installed(str(lock.parent), name)


@lru_cache(maxsize=65536)
def _installed(lock_dir: str, name: str) -> str | None:
	candidate = os.path.join(lock_dir, "node_modules", name)
	return candidate if os.path.isdir(candidate) else None


def _package_lock(path: Path, root: Path) -> list[Component]:
	data = json.loads(path.read_text(encoding="utf-8"))
	out = []
	packages = data.get("packages")
	if isinstance(packages, dict):  # lockfileVersion 2/3
		for key, meta in packages.items():
			if not key or "node_modules/" not in key or not meta.get("version"):
				continue
			name = meta.get("name") or key.rsplit("node_modules/", 1)[1]
			out.append(Component(NPM, name, meta["version"], rel(path, root), _install_path(path, name)))
		return out

	def walk(deps: dict) -> None:  # lockfileVersion 1
		for name, meta in (deps or {}).items():
			if meta.get("version"):
				out.append(Component(NPM, name, meta["version"], rel(path, root), _install_path(path, name)))
			walk(meta.get("dependencies"))

	walk(data.get("dependencies"))
	return out


def _pnpm_lock(path: Path, root: Path) -> list[Component]:
	data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
	out = []
	for key in data.get("packages") or {}:
		spec = re.sub(r"\(.*\)$", "", str(key)).lstrip("/")  # drop peer-dependency suffix
		if "/" in spec and not spec.startswith("@") and "@" not in spec:
			# pnpm v5 style "/name/1.2.3"
			name, version = spec.rsplit("/", 1)
		else:
			name, version = _split_spec(spec)
		if name and version:
			out.append(Component(NPM, name, version, rel(path, root), _install_path(path, name)))
	return out


_YARN_VERSION = re.compile(r'^\s+version:?\s+"?([^"\s]+)"?')


def _yarn_lock(path: Path, root: Path) -> list[Component]:
	"""Line parser that handles both yarn v1 text and berry YAML entries."""
	out = []
	names: list[str] = []
	for line in path.read_text(encoding="utf-8").splitlines():
		if not line or line.startswith("#"):
			continue
		if not line[0].isspace() and line.rstrip().endswith(":"):
			header = line.rstrip()[:-1]
			names = []
			for descriptor in header.split(","):
				descriptor = descriptor.strip().strip('"')
				if descriptor == "__metadata":
					continue
				name, _ = _split_spec(descriptor)
				if name and name not in names:
					names.append(name)
			continue
		m = _YARN_VERSION.match(line)
		if m and names:
			for name in names:
				out.append(Component(NPM, name, m.group(1), rel(path, root), _install_path(path, name)))
			names = []
	return out


PARSERS = {
	"package-lock.json": _package_lock,
	"npm-shrinkwrap.json": _package_lock,
	"pnpm-lock.yaml": _pnpm_lock,
	"yarn.lock": _yarn_lock,
}


def collect(root: Path) -> tuple[list[Component], list[str]]:
	components, warnings = [], []
	for path in iter_files(Path(root), names=set(PARSERS)):
		try:
			components.extend(PARSERS[path.name](path, Path(root)))
		except (ValueError, yaml.YAMLError, AttributeError) as exc:
			warnings.append(f"{rel(path, root)}: {exc}")
	return components, warnings
