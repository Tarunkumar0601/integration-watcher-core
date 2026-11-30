"""Find and extract the release notes between an installed and the latest version.

Sources, in order:
1. the catalog's ``changelog`` link (a GitHub CHANGELOG file or a ``/releases`` page),
2. the source repository named in the package registry's metadata: its GitHub
   Releases, else a CHANGELOG file at the repository root.

API release notes come from the catalog's ``release_notes`` URL template; a Markdown
page is cut down to the section about that version, anything else is returned as a link.
"""

from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import date

from integration_watch_core import __version__
from integration_watch_core.models import GO, NPM, PACKAGIST, PYPI, RUBYGEMS
from integration_watch_core.versions import compare, is_prerelease, release

TIMEOUT = 10
MAX_BYTES = 3 * 1024 * 1024
MAX_SECTIONS = 20
MAX_BODY = 20_000
MAX_HIGHLIGHTS = 12
CHANGELOG_FILES = ("CHANGELOG.md", "CHANGELOG", "CHANGES.md", "HISTORY.md", "CHANGELOG.rst")
HIGHLIGHT_WORDS = re.compile(
	r"\b(breaking|removed?|removal|deprecat\w*|security|vulnerab\w*|drop(?:ped|s)? support|no longer|end[- ]of[- ]life)\b",
	re.IGNORECASE,
)

_GITHUB = re.compile(r"^https?://(?:www\.)?github\.com/([\w.-]+)/([\w.-]+?)(?:\.git)?(?:[/#?].*)?$")
_GITHUB_BLOB = re.compile(r"^https?://github\.com/([\w.-]+)/([\w.-]+)/blob/(.+)$")
_HEADING = re.compile(r"^(#{1,4})\s+(.+?)\s*#*\s*$|^(==+)\s+(.+?)\s*$")
_VERSION = re.compile(
	r"(?<![\w.])v?(\d+(?:\.\d+)+(?:[-.]?(?:alpha|beta|rc|a|b|dev|pre)[.\d]*)?)(?![\w.])", re.I
)
_TAGS = re.compile(r"<[^>]+>")

Fetch = Callable[[str, dict], bytes | None]


@dataclass
class Section:
	version: str
	title: str
	body: str
	major: bool = False


@dataclass
class ReleaseNotes:
	component: str
	installed: str | None
	latest: str | None
	source_url: str | None = None
	sections: list[Section] = field(default_factory=list)
	highlights: list[dict] = field(default_factory=list)
	majors: list[str] = field(default_factory=list)
	more: int = 0
	error: str | None = None

	def to_dict(self) -> dict:
		return asdict(self)


def http_fetch(url: str, headers: dict) -> bytes | None:
	"""GET over https; ``None`` on 404 or any network error."""
	if not url.startswith("https://"):
		return None
	request = urllib.request.Request(
		url, headers={"User-Agent": f"integration-watch/{__version__}", **headers}
	)
	try:
		with urllib.request.urlopen(request, timeout=TIMEOUT) as response:  # noqa: S310 - https only
			return response.read(MAX_BYTES)
	except (OSError, ValueError):
		return None


def github_repo(url: str | None) -> tuple[str, str] | None:
	m = _GITHUB.match(url or "")
	return (m.group(1), m.group(2)) if m else None


def raw_github_url(url: str) -> str | None:
	"""github.com/o/r/blob/<ref>/<path> -> raw.githubusercontent.com/o/r/<ref>/<path>."""
	m = _GITHUB_BLOB.match(url)
	return f"https://raw.githubusercontent.com/{m.group(1)}/{m.group(2)}/{m.group(3)}" if m else None


# ------------------------------------------------------------------ parsing


def heading_version(text: str) -> str | None:
	m = _VERSION.search(_TAGS.sub("", text))
	return m.group(1) if m else None


def parse_changelog(text: str) -> list[Section]:
	"""Split a Markdown (or ``== Version x``) changelog into one section per version heading.

	The heading level of the first versioned heading is taken as the release level, so
	``### Features`` sub-headings stay inside their release.
	"""
	lines = text.splitlines()
	marks = []
	for i, line in enumerate(lines):
		m = _HEADING.match(line)
		if m:
			marker, title = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
			marks.append((i, marker, _TAGS.sub("", title).strip()))
	level = next((marker for _, marker, title in marks if heading_version(title)), None)
	if level is None:
		return []
	starts = [(i, title) for i, marker, title in marks if marker == level]
	sections = []
	for n, (i, title) in enumerate(starts):
		version = heading_version(title)
		if not version:
			continue
		end = starts[n + 1][0] if n + 1 < len(starts) else len(lines)
		body = "\n".join(lines[i + 1 : end]).strip()
		sections.append(Section(version=version, title=title, body=body))
	return sections


def releases_to_sections(releases: list[dict]) -> list[Section]:
	"""GitHub Releases API objects -> sections (drafts and pre-releases skipped)."""
	sections = []
	for rel in releases:
		if rel.get("draft") or rel.get("prerelease"):
			continue
		version = heading_version(rel.get("tag_name") or "") or heading_version(rel.get("name") or "")
		if version:
			sections.append(
				Section(version=version, title=rel.get("name") or rel["tag_name"], body=rel.get("body") or "")
			)
	return sections


def select_range(
	ecosystem: str, sections: list[Section], installed: str | None, latest: str
) -> list[Section]:
	"""Sections newer than ``installed`` up to ``latest``, newest first, majors marked."""
	picked = {}
	for section in sections:
		v = section.version
		if is_prerelease(ecosystem, v) or compare(ecosystem, v, latest) not in (-1, 0):
			continue
		if installed and compare(ecosystem, v, installed) != 1:
			continue
		picked.setdefault(v, section)
	ordered = sorted(picked.values(), key=lambda s: _key(ecosystem, s.version), reverse=True)
	for n, section in enumerate(ordered):
		older = ordered[n + 1].version if n + 1 < len(ordered) else installed
		section.major = _major(ecosystem, section.version) != _major(ecosystem, older) if older else False
	return ordered


def highlights(sections: list[Section]) -> list[dict]:
	"""Breaking changes, removals, deprecations and security fixes; major releases first."""
	found = []
	for section in sorted(sections, key=lambda s: not s.major):
		for line in section.body.splitlines():
			text = line.strip().lstrip("*-+ ").strip()
			if text and not text.startswith("#") and HIGHLIGHT_WORDS.search(text):
				found.append({"version": section.version, "text": text[:300]})
				if len(found) >= MAX_HIGHLIGHTS:
					return found
	return found


def _key(ecosystem, v):
	return release(ecosystem, v) or ()


def _major(ecosystem, v):
	parts = release(ecosystem, v)
	return parts[0] if parts else None


# ------------------------------------------------------------------ sources


def registry_repo(ecosystem: str, name: str, fetch: Fetch = http_fetch) -> str | None:
	"""The GitHub repository URL a package's registry metadata points at."""
	if ecosystem == GO:
		return f"https://{name}" if name.startswith("github.com/") else None
	quoted = urllib.parse.quote(name, safe="@/")
	urls = {
		PYPI: f"https://pypi.org/pypi/{quoted}/json",
		NPM: f"https://registry.npmjs.org/{quoted}/latest",
		RUBYGEMS: f"https://rubygems.org/api/v1/gems/{quoted}.json",
		PACKAGIST: f"https://repo.packagist.org/p2/{quoted}.json",
	}
	if ecosystem not in urls:
		return None
	data = _json(fetch(urls[ecosystem], {}))
	if not isinstance(data, dict):
		return None
	if ecosystem == PYPI:
		info = data.get("info") or {}
		candidates = [*(info.get("project_urls") or {}).values(), info.get("home_page")]
	elif ecosystem == NPM:
		repo = data.get("repository")
		candidates = [repo.get("url") if isinstance(repo, dict) else repo, data.get("homepage")]
	elif ecosystem == RUBYGEMS:
		candidates = [data.get("source_code_uri"), data.get("changelog_uri"), data.get("homepage_uri")]
	else:
		versions = (data.get("packages") or {}).get(name) or [{}]
		candidates = [(versions[0].get("source") or {}).get("url")]
	for url in candidates:
		if url and github_repo(str(url).removeprefix("git+")):
			return str(url).removeprefix("git+")
	return None


def sdk_notes(
	ecosystem: str,
	name: str,
	installed: str | None,
	latest: str | None,
	changelog: str | None = None,
	fetch: Fetch = http_fetch,
) -> ReleaseNotes:
	notes = ReleaseNotes(component=name, installed=installed, latest=latest, source_url=changelog)
	if not latest:
		notes.error = "No latest version is known for this package."
		return notes

	repo = github_repo(changelog) or github_repo(registry_repo(ecosystem, name, fetch))
	attempts = []
	if changelog and raw_github_url(changelog):
		attempts.append((changelog, lambda: parse_changelog(_text(fetch(raw_github_url(changelog), {})))))
	if repo:
		owner, project = repo
		releases_url = f"https://github.com/{owner}/{project}/releases"
		api = f"https://api.github.com/repos/{owner}/{project}/releases?per_page=100"
		headers = {"Accept": "application/vnd.github+json"}
		attempts.append((releases_url, lambda: releases_to_sections(_json(fetch(api, headers)) or [])))
		for filename in CHANGELOG_FILES:
			raw = f"https://raw.githubusercontent.com/{owner}/{project}/HEAD/{filename}"
			page = f"https://github.com/{owner}/{project}/blob/HEAD/{filename}"
			attempts.append((page, lambda raw=raw: parse_changelog(_text(fetch(raw, {})))))
		notes.source_url = notes.source_url or f"https://github.com/{owner}/{project}"

	up_to_date = bool(installed) and compare(ecosystem, installed, latest) in (0, 1)
	for source_url, load in attempts:
		if up_to_date:
			sections = select_range(ecosystem, load(), None, latest)[:1]
			for section in sections:
				section.major = False
		else:
			sections = select_range(ecosystem, load(), installed, latest)
		if sections and compare(ecosystem, sections[0].version, latest) == 0:
			_fill(notes, sections, source_url)
			return notes
	notes.error = "Release notes for this version could not be found automatically."
	return notes


def api_notes(
	api_name: str, version: str | None, latest: str | None, url: str | None, fetch: Fetch = http_fetch
) -> ReleaseNotes:
	"""Notes for one API version from a resolved ``release_notes`` URL."""
	notes = ReleaseNotes(component=api_name, installed=version, latest=latest, source_url=url)
	if not url:
		notes.error = "No release notes page is known for this API."
		return notes
	if not url.endswith(".md"):
		return notes  # an HTML page: the popup links to it
	text = _text(fetch(url, {"Accept": "text/markdown"}))
	section = find_version_section(text, latest or "")
	if section:
		_fill(notes, [section], url)
	else:
		notes.error = "This version was not found on the release notes page."
	return notes


def find_version_section(text: str, version: str) -> Section | None:
	"""The heading section of a Markdown page that mentions ``version`` or its date."""
	needles = [version.lower()]
	m = re.match(r"(\d{4})-(\d{2})-(\d{2})", version)
	if m:
		day = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
		needles += [
			day.isoformat(),
			f"{day.day} {day:%B %Y}".lower(),
			f"{day:%B} {day.day}, {day.year}".lower(),
		]
	lines = text.splitlines()
	for i, line in enumerate(lines):
		m = _HEADING.match(line)
		if not m or not m.group(1):
			continue
		title = _TAGS.sub("", m.group(2)).strip()
		if not any(n in title.lower() for n in needles):
			continue
		level = len(m.group(1))
		end = len(lines)
		for j in range(i + 1, len(lines)):
			h = _HEADING.match(lines[j])
			if h and h.group(1) and len(h.group(1)) <= level:
				end = j
				break
		return Section(version=version, title=title, body="\n".join(lines[i + 1 : end]).strip())
	return None


def format_release_notes_url(template: str | None, version: str | None) -> str | None:
	"""Fill ``{version}``, ``{date}`` and ``{codename}`` (Stripe's ``2026-11-18.endive`` -> endive)."""
	if not template or not version:
		return None
	date_part = re.match(r"\d{4}-\d{2}(?:-\d{2})?", version)
	codename = version.rsplit(".", 1)[1] if "." in version and not version[-1].isdigit() else ""
	return template.format(
		version=urllib.parse.quote(version, safe=""),
		date=date_part.group(0) if date_part else version,
		codename=codename,
	)


def _fill(notes: ReleaseNotes, sections: list[Section], source_url: str) -> None:
	notes.source_url = source_url
	notes.highlights = highlights(sections)
	notes.majors = [s.version for s in sections if s.major]
	notes.more = max(0, len(sections) - MAX_SECTIONS)
	notes.sections = sections[:MAX_SECTIONS]
	for section in notes.sections:
		if len(section.body) > MAX_BODY:
			section.body = section.body[:MAX_BODY] + "\n\n…"


def _text(data: bytes | None) -> str:
	return data.decode("utf-8", errors="replace") if data else ""


def _json(data: bytes | None):
	try:
		return json.loads(data) if data else None
	except ValueError:
		return None
