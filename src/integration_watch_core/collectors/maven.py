"""JVM (Spring, Kotlin): gradle.lockfile, pom.xml, build.gradle(.kts) literals."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

from integration_watch_core.models import MAVEN, Component
from integration_watch_core.walk import iter_files, rel

_GRADLE_LOCK = re.compile(r"^([\w.\-]+):([\w.\-]+):([^=\s]+)=")
_GRADLE_LITERAL = re.compile(r"""["']([\w.\-]+):([\w.\-]+):(\d[\w.\-]*)["']""")
_PROP = re.compile(r"\$\{([^}]+)\}")


def _gradle_lock(path: Path, root: Path) -> list[Component]:
	out = []
	for line in path.read_text(encoding="utf-8").splitlines():
		m = _GRADLE_LOCK.match(line.strip())
		if m:
			out.append(Component(MAVEN, f"{m.group(1)}:{m.group(2)}", m.group(3), rel(path, root)))
	return out


def _gradle_build(path: Path, root: Path) -> list[Component]:
	text = path.read_text(encoding="utf-8")
	return [
		Component(MAVEN, f"{m.group(1)}:{m.group(2)}", m.group(3), rel(path, root))
		for m in _GRADLE_LITERAL.finditer(text)
	]


def _strip_ns(tree: ET.Element) -> None:
	for el in tree.iter():
		if isinstance(el.tag, str) and "}" in el.tag:
			el.tag = el.tag.split("}", 1)[1]


def _pom(path: Path, root: Path) -> list[Component]:
	tree = ET.parse(path).getroot()  # noqa: S314 - local project file, no entity expansion in ElementTree
	_strip_ns(tree)
	props = {}
	properties = tree.find("properties")
	if properties is not None:
		props = {child.tag: (child.text or "").strip() for child in properties}
	project_version = (tree.findtext("version") or tree.findtext("parent/version") or "").strip()
	props.setdefault("project.version", project_version)

	def resolve(value: str) -> str:
		return _PROP.sub(lambda m: props.get(m.group(1), m.group(0)), value)

	out = []
	for dep in tree.iter("dependency"):
		group, artifact = dep.findtext("groupId"), dep.findtext("artifactId")
		version = resolve((dep.findtext("version") or "").strip())
		if group and artifact and version and "${" not in version:
			out.append(Component(MAVEN, f"{group.strip()}:{artifact.strip()}", version, rel(path, root)))
	return out


def collect(root: Path) -> tuple[list[Component], list[str]]:
	components, warnings = [], []
	root = Path(root)
	for path in iter_files(root, names={"gradle.lockfile", "pom.xml", "build.gradle", "build.gradle.kts"}):
		try:
			if path.name == "gradle.lockfile":
				components.extend(_gradle_lock(path, root))
			elif path.name == "pom.xml":
				components.extend(_pom(path, root))
			else:
				components.extend(_gradle_build(path, root))
		except (ET.ParseError, ValueError) as exc:
			warnings.append(f"{rel(path, root)}: {exc}")
	return components, warnings
