"""Python: installed venv metadata, requirements pins, uv/poetry/Pipfile locks."""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

from integration_watch_core.models import PYPI, Component
from integration_watch_core.walk import iter_files, rel

ENV_DIR_NAMES = ("env", ".venv", "venv")
_REQ = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[[^\]]*\])?\s*===?\s*([^\s;#]+)")


def find_site_packages(env: Path) -> list[Path]:
	found = sorted(env.glob("lib/python*/site-packages")) + sorted(env.glob("lib64/python*/site-packages"))
	windows = env / "Lib" / "site-packages"
	if windows.is_dir():
		found.append(windows)
	unique: dict[Path, Path] = {}
	for path in found:  # lib64 is often a symlink to lib
		if path.is_dir():
			unique.setdefault(path.resolve(), path)
	return list(unique.values())


def _discover_envs(root: Path) -> list[Path]:
	"""Envs at the root and one level down (monorepos, bench root)."""
	candidates = []
	for base in (root, *sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith("."))):
		for name in ENV_DIR_NAMES:
			env = base / name
			if (env / "pyvenv.cfg").exists():
				candidates.append(env)
	return candidates


def _read_metadata(dist_info: Path) -> tuple[str, str] | None:
	meta = dist_info / "METADATA"
	if not meta.exists():
		meta = dist_info / "PKG-INFO"
	if not meta.exists():
		return None
	name = version = None
	with meta.open(encoding="utf-8", errors="replace") as fh:
		for line in fh:
			if not line.strip():
				break  # end of headers
			if line.startswith("Name:"):
				name = line.split(":", 1)[1].strip()
			elif line.startswith("Version:"):
				version = line.split(":", 1)[1].strip()
	return (name, version) if name and version else None


def collect_env(env: Path, root: Path) -> list[Component]:
	components = []
	for site in find_site_packages(env):
		for dist_info in sorted(site.glob("*.dist-info")) + sorted(site.glob("*.egg-info")):
			meta = _read_metadata(dist_info)
			if meta:
				components.append(
					Component(PYPI, meta[0], meta[1], rel(dist_info, root), install_path=str(site))
				)
	return components


def _requirements(path: Path, root: Path) -> list[Component]:
	out = []
	for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
		m = _REQ.match(line)
		if m:
			out.append(Component(PYPI, m.group(1), m.group(2), rel(path, root)))
	return out


def _toml_lock(path: Path, root: Path) -> list[Component]:
	data = tomllib.loads(path.read_text(encoding="utf-8"))
	return [
		Component(PYPI, pkg["name"], str(pkg["version"]), rel(path, root))
		for pkg in data.get("package", [])
		if pkg.get("name") and pkg.get("version")
	]


def _pipfile_lock(path: Path, root: Path) -> list[Component]:
	data = json.loads(path.read_text(encoding="utf-8"))
	out = []
	for section in ("default", "develop"):
		for name, spec in (data.get(section) or {}).items():
			version = str(spec.get("version", "")).lstrip("=")
			if version:
				out.append(Component(PYPI, name, version, rel(path, root)))
	return out


def collect(root: Path, python_envs: list[Path] | None = None) -> tuple[list[Component], list[str]]:
	root = Path(root)
	components: list[Component] = []
	warnings: list[str] = []
	envs = list(python_envs or []) or (_discover_envs(root) if root.is_dir() else [])
	unique_envs = {Path(e).resolve(): Path(e) for e in envs}
	for env in unique_envs.values():
		components.extend(collect_env(Path(env), root))
	for path in iter_files(root, names={"uv.lock", "poetry.lock", "Pipfile.lock"}):
		try:
			components.extend(
				_pipfile_lock(path, root) if path.name == "Pipfile.lock" else _toml_lock(path, root)
			)
		except (ValueError, KeyError, tomllib.TOMLDecodeError) as exc:
			warnings.append(f"{rel(path, root)}: {exc}")
	for path in iter_files(root, suffixes={".txt"}):
		if path.name.startswith("requirements") or path.parent.name == "requirements":
			components.extend(_requirements(path, root))
	return components, warnings
