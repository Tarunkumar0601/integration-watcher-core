"""Provider API version detection by language-agnostic text scanning.

For each catalog API the scan looks for, in this order of precedence:

1. explicit versions in code/config (``version_patterns``: ``api_version="2024-06-20"``,
   ``/admin/api/2024-01/``, ``Stripe-Version`` headers, ...);
2. known endpoints with a fixed status (``endpoints``: PayPal NVP = deprecated,
   ``/v2/checkout/orders`` = current, ...);
3. the API version an installed SDK pins by default (``sdk_pins``);
4. otherwise, a bare provider host match is reported as Unknown - never as OK.

Static scanning can't see URLs assembled at runtime; such call sites surface as
Unknown (or not at all), which is why results carry file:line evidence.
"""

from __future__ import annotations

import calendar
import re
from datetime import date, timedelta
from functools import partial
from pathlib import Path

from integration_watch_core.catalog import Catalog, normalize_name
from integration_watch_core.models import (
	API_CURRENT,
	API_DEPRECATED,
	API_SUNSET,
	API_SUPPORTED,
	API_UNKNOWN,
	ApiFinding,
	Component,
	Location,
)
from integration_watch_core.release_notes import format_release_notes_url
from integration_watch_core.versions import api_version_key
from integration_watch_core.walk import iter_files, rel

SOURCE_SUFFIXES = {
	".py", ".js", ".mjs", ".cjs", ".ts", ".jsx", ".tsx", ".vue", ".svelte", ".php", ".java", ".kt",
	".rb", ".cs", ".go", ".json", ".yaml", ".yml", ".env", ".toml", ".properties", ".xml", ".ini", ".cfg",
}  # fmt: skip
LOCKFILES = {
	"package-lock.json",
	"npm-shrinkwrap.json",
	"composer.lock",
	"packages.lock.json",
	"pnpm-lock.yaml",
}
MAX_FILE_BYTES = 1024 * 1024
IGNORE_MARKER = "integration-watch: ignore"
STATUS_MAP = {
	"current": API_CURRENT,
	"supported": API_SUPPORTED,
	"deprecated": API_DEPRECATED,
	"sunset": API_SUNSET,
}
_TEST_FILE = re.compile(
	r"(^test_.*\.py$|_test\.(py|go)$|\.(test|spec)\.[jt]sx?$|Test\.(java|kt|cs)$|_spec\.rb$)"
)
_LITERALS = re.compile(r"^[\w\-/.]+(?:\|[\w\-/.]+)*$")
_TEST_DIRS = {"test", "tests", "__tests__", "spec", "specs", "testing", "fixtures", "__mocks__"}


def is_test_path(path: Path) -> bool:
	return bool(_TEST_FILE.search(path.name)) or any(part in _TEST_DIRS for part in path.parts[:-1])


class _CompiledApi:
	def __init__(self, provider: dict, api: dict):
		self.provider, self.api = provider, api
		context = api.get("context") or ""
		# Literal alternations ("safaricom|mpesa") become substring checks on the
		# lower-cased text: far faster than a case-insensitive regex per file.
		self.keywords = context.lower().split("|") if _LITERALS.match(context) else None
		self.context = re.compile(context, re.IGNORECASE) if context and self.keywords is None else None
		self.patterns = [re.compile(p, re.MULTILINE) for p in api.get("version_patterns", [])]
		self.endpoints = [(re.compile(e["regex"], re.MULTILINE), e) for e in api.get("endpoints", [])]
		self.hosts = [re.compile(re.escape(h)) for h in api.get("hosts", [])]
		# Patterns may carry inline flags like (?i), so they can't be OR-ed into one regex.
		self.all = [*self.patterns, *(r for r, _ in self.endpoints), *self.hosts]

	def hits(self, text: str) -> bool:
		return any(p.search(text) for p in self.all)

	def in_context(self, text: str, lower: str) -> bool:
		if self.keywords is not None:
			return any(k in lower for k in self.keywords)
		return self.context is None or bool(self.context.search(text))


def _add_month(d: date, months: int) -> date:
	month = d.month - 1 + months
	year = d.year + month // 12
	month = month % 12 + 1
	return date(year, month, min(d.day, calendar.monthrange(year, month)[1]))


def quarterly_status(version: str, today: date, support_months: int = 12, warn_days: int = 90):
	"""Shopify-style lifecycle: YYYY-MM released quarterly, supported >= N months.

	Returns (status, sunset_iso, latest_stable) or None if not a quarterly version.
	"""
	m = re.match(r"^(\d{4})-(01|04|07|10)$", version)
	if not m:
		return None
	released = date(int(m.group(1)), int(m.group(2)), 1)
	sunset = _add_month(released, support_months)
	latest_month = ((today.month - 1) // 3) * 3 + 1
	latest = f"{today.year}-{latest_month:02d}"
	if today >= sunset:
		status = API_SUNSET
	elif released > today:
		status = API_SUPPORTED  # release candidate / unstable: not yet the stable default
	elif version == latest:
		status = API_CURRENT
	elif sunset - today <= timedelta(days=warn_days):
		status = API_DEPRECATED
	else:
		status = API_SUPPORTED
	return status, sunset.isoformat(), latest


def version_status(api: dict, version: str, today: date) -> dict:
	"""Status details for an explicitly detected API version."""
	for entry in api.get("versions", []):  # curated entries always win
		if entry.get("version") == version:
			return {
				"status": STATUS_MAP[entry["status"]],
				"sunset": entry.get("sunset"),
				"note": entry.get("note", ""),
				"replacement": entry.get("replacement"),
			}
	lifecycle = api.get("lifecycle", {})
	kind = lifecycle.get("type", "listed")
	if kind == "quarterly-dated":
		result = quarterly_status(
			version, today, lifecycle.get("support_months", 12), lifecycle.get("warn_days", 90)
		)
		if result:
			status, sunset, latest = result
			note = f"Supported until {sunset}; latest stable is {latest}"
			return {"status": status, "sunset": sunset, "note": note, "latest": latest}
	if kind == "latest-only" and api.get("latest"):
		latest = api["latest"]
		if api_version_key(version) >= api_version_key(latest):
			return {"status": API_CURRENT, "latest": latest, "note": ""}
		return {"status": API_SUPPORTED, "latest": latest, "note": f"Behind latest API version {latest}"}
	return {"status": API_UNKNOWN, "note": f"Version {version!r} is not described in the catalog"}


def _is_catalog(text: str) -> bool:
	head = text[:4096]
	return '"schema_version"' in head and '"providers"' in head and ('"apis"' in text or '"packages"' in text)


def _source_files(root: Path, include_tests: bool):
	for path in iter_files(root, suffixes=SOURCE_SUFFIXES):
		if path.name in LOCKFILES or path.name.endswith((".min.js", ".map")):
			continue
		if not include_tests and is_test_path(Path(rel(path, root))):
			continue
		try:
			if path.stat().st_size > MAX_FILE_BYTES:
				continue
		except OSError:
			continue
		yield path


def scan_apis(
	root: Path | list[Path],
	catalog: Catalog,
	components: list[Component] | None = None,
	include_tests: bool = False,
	today: date | None = None,
) -> list[ApiFinding]:
	"""Scan one project root, or several (e.g. each installed app of a site).

	With several roots, locations are reported relative to each root's parent so
	they start with the root's directory name (``stripe_payment/...``).
	"""
	roots = [Path(r) for r in root] if isinstance(root, list | tuple) else [Path(root)]
	root = roots[0]
	today = today or date.today()
	compiled = [_CompiledApi(p, a) for p, a in catalog.apis()]
	# (api index, bucket key) -> {"meta": ..., "locations": [...]}
	buckets: dict[tuple, dict] = {}

	def add(i: int, key: tuple, meta: dict, loc: Location) -> None:
		bucket = buckets.setdefault((i, *key), {"meta": meta, "locations": []})
		if len(bucket["locations"]) < 50:
			bucket["locations"].append(loc)

	files = (
		(path, scan_root.parent if len(roots) > 1 else scan_root)
		for scan_root in roots
		for path in _source_files(scan_root, include_tests)
	)
	for path, base in files:
		try:
			text = path.read_text(encoding="utf-8", errors="ignore")
		except OSError:
			continue
		if _is_catalog(text):
			continue  # catalogs contain every pattern by definition
		relpath = rel(path, base)
		lower = text.lower()
		lines = None
		for i, capi in enumerate(compiled):
			# cheapest test first: most files never mention the provider at all
			if not capi.in_context(text, lower):
				continue
			if not capi.all or not capi.hits(text):
				continue
			if lines is None:
				lines = text.splitlines()
			for lineno, line in enumerate(lines, 1):
				if IGNORE_MARKER in line or not capi.hits(line):
					continue
				loc = Location(relpath, lineno, line.strip()[:200])
				matched = False
				for pattern in capi.patterns:
					for m in pattern.finditer(line):
						add(i, ("version", m.group(1)), {"version": m.group(1)}, loc)
						matched = True
				for regex, endpoint in capi.endpoints:
					if regex.search(line):
						add(i, ("endpoint", endpoint["regex"]), {"endpoint": endpoint}, loc)
						matched = True
				if not matched and any(h.search(line) for h in capi.hosts):
					add(i, ("host",), {}, loc)

	findings: list[ApiFinding] = []
	for i, capi in enumerate(compiled):
		provider, api = capi.provider, capi.api
		mine = {k: v for k, v in buckets.items() if k[0] == i}
		has_version = any(k[1] == "version" for k in mine)
		has_endpoint = any(k[1] == "endpoint" for k in mine)
		finding = partial(_finding, provider, api)

		for key, bucket in mine.items():
			if key[1] == "version":
				details = version_status(api, bucket["meta"]["version"], today)
				findings.append(
					finding(bucket["meta"]["version"], details.pop("status"), bucket["locations"], **details)
				)
			elif key[1] == "endpoint":
				ep = bucket["meta"]["endpoint"]
				findings.append(
					finding(
						ep.get("version"),
						STATUS_MAP[ep["status"]],
						bucket["locations"],
						note=ep.get("note", ""),
						sunset=ep.get("sunset"),
						replacement=ep.get("replacement"),
						docs=ep.get("docs"),
					)
				)

		pinned = [] if has_version else _sdk_pins(api, components or [], root)
		for version, loc, note in pinned:
			details = version_status(api, version, today)
			details["note"] = f"{note}. {details.get('note', '')}".strip(". ").strip()
			findings.append(finding(version, details.pop("status"), [loc], **details))

		if not (has_version or has_endpoint or pinned) and ("host",) in {k[1:] for k in mine}:
			findings.append(
				finding(
					None,
					API_UNKNOWN,
					buckets[(i, "host")]["locations"],
					note="Provider API is called but the API version could not be determined statically",
				)
			)
	return findings


def _finding(provider: dict, api: dict, version, status, locations, **extra) -> ApiFinding:
	finding = ApiFinding(
		provider=provider["id"],
		provider_name=provider["name"],
		category=provider["category"],
		api=api["id"],
		api_name=api.get("name", api["id"]),
		version=version,
		status=status,
		locations=locations,
		docs=extra.pop("docs", None) or api.get("docs_url"),
		**{k: v for k, v in extra.items() if v is not None},
	)
	finding.release_notes = format_release_notes_url(api.get("release_notes"), finding.latest or version)
	return finding


def _sdk_pins(api: dict, components: list[Component], root: Path) -> list[tuple[str, Location, str]]:
	"""API versions pinned inside installed SDK files (e.g. stripe/_api_version.py)."""
	out, seen = [], set()
	for pin in api.get("sdk_pins", []):
		regex = re.compile(pin["regex"])
		wanted = normalize_name(pin["ecosystem"], pin["package"])
		for comp in components:
			if comp.ecosystem != pin["ecosystem"] or normalize_name(comp.ecosystem, comp.name) != wanted:
				continue
			if not comp.install_path:
				continue
			path = Path(comp.install_path) / pin["file"]
			if not path.is_file() or (str(path), comp.version) in seen:
				continue
			seen.add((str(path), comp.version))
			for lineno, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
				m = regex.search(line)
				if m:
					note = f"Default API version pinned by {comp.name} {comp.version}"
					out.append((m.group(1), Location(rel(path, root), lineno, line.strip()[:200]), note))
					break
	return out
