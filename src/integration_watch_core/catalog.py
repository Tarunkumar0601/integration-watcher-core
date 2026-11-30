"""Load, validate and index provider catalogs.

A catalog lists providers (Stripe, Shopify, ...) with their SDK packages per
ecosystem and the rules that detect which provider API versions code calls.
Only components that appear in a catalog are ever reported, which is what keeps
the tool focused on provider integrations rather than general dependencies.
"""

from __future__ import annotations

import json
import re
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from integration_watch_core import __version__
from integration_watch_core.models import ECOSYSTEMS, GO, MAVEN, NPM

SUPPORTED_SCHEMA = "1"
MAX_BYTES = 5 * 1024 * 1024
TIMEOUT = 10
API_ENDPOINT_STATUSES = ("current", "supported", "deprecated", "sunset")
LIFECYCLES = ("listed", "latest-only", "quarterly-dated")


class CatalogError(ValueError):
	pass


def normalize_name(ecosystem: str, name: str) -> str:
	"""Registry-specific name identity (PEP 503 for PyPI, case rules elsewhere)."""
	if ecosystem == "PyPI":
		return re.sub(r"[-_.]+", "-", name).lower()
	if ecosystem == GO:
		return re.sub(r"/v\d+$", "", name).lower()
	if ecosystem in (NPM, MAVEN):
		return name
	return name.lower()


@dataclass
class Catalog:
	providers: list[dict] = field(default_factory=list)
	sources: list[str] = field(default_factory=list)
	_packages: dict[tuple[str, str], tuple[dict, dict]] = field(default_factory=dict)

	def package(self, ecosystem: str, name: str) -> tuple[dict, dict] | None:
		"""(provider, package entry) for a component, or None if not a provider SDK."""
		return self._packages.get((ecosystem, normalize_name(ecosystem, name)))

	def apis(self):
		for provider in self.providers:
			for api in provider.get("apis", []):
				yield provider, api

	def reindex(self) -> None:
		self._packages = {}
		for provider in self.providers:
			for pkg in provider.get("packages", []):
				self._packages[(pkg["ecosystem"], normalize_name(pkg["ecosystem"], pkg["name"]))] = (
					provider,
					pkg,
				)


def read_source(source: str) -> bytes:
	"""Read a catalog from an http(s) URL or a local path, size-capped."""
	if re.match(r"^https?://", source):
		request = urllib.request.Request(source, headers={"User-Agent": f"integration-watch/{__version__}"})
		with urllib.request.urlopen(request, timeout=TIMEOUT) as response:  # noqa: S310 - http(s) only
			data = response.read(MAX_BYTES + 1)
	else:
		data = Path(source).read_bytes()
	if len(data) > MAX_BYTES:
		raise CatalogError(f"{source}: catalog larger than {MAX_BYTES} bytes")
	return data


def _require(cond: bool, where: str, msg: str) -> None:
	if not cond:
		raise CatalogError(f"{where}: {msg}")


def _check_regex(pattern: str, where: str, groups: int = 0) -> None:
	try:
		compiled = re.compile(pattern)
	except re.error as exc:
		raise CatalogError(f"{where}: invalid regex {pattern!r}: {exc}") from exc
	_require(compiled.groups >= groups, where, f"regex {pattern!r} needs a capture group")


def validate(doc: dict, where: str = "catalog") -> None:
	"""Structural validation; raises CatalogError with a precise location."""
	_require(isinstance(doc, dict), where, "must be a JSON object")
	version = str(doc.get("schema_version", ""))
	_require(version.split(".")[0] == SUPPORTED_SCHEMA, where, f"unsupported schema_version {version!r}")
	providers = doc.get("providers")
	_require(isinstance(providers, list), where, "'providers' must be a list")
	seen = set()
	for i, provider in enumerate(providers):
		pw = f"{where}.providers[{i}]"
		for key in ("id", "name", "category"):
			_require(isinstance(provider.get(key), str) and provider[key], pw, f"'{key}' is required")
		_require(provider["id"] not in seen, pw, f"duplicate provider id {provider['id']!r}")
		seen.add(provider["id"])
		for j, pkg in enumerate(provider.get("packages", [])):
			kw = f"{pw}.packages[{j}]"
			_require(pkg.get("ecosystem") in ECOSYSTEMS, kw, f"ecosystem must be one of {ECOSYSTEMS}")
			_require(isinstance(pkg.get("name"), str) and pkg["name"], kw, "'name' is required")
		for j, api in enumerate(provider.get("apis", [])):
			aw = f"{pw}.apis[{j}]"
			_require(isinstance(api.get("id"), str) and api["id"], aw, "'id' is required")
			lifecycle = api.get("lifecycle", {}).get("type", "listed")
			_require(lifecycle in LIFECYCLES, aw, f"lifecycle.type must be one of {LIFECYCLES}")
			notes = api.get("release_notes")
			_require(
				notes is None or (isinstance(notes, str) and notes.startswith("https://")),
				aw,
				"release_notes must be an https URL template",
			)
			if api.get("context"):
				_check_regex(api["context"], aw)
			for k, pattern in enumerate(api.get("version_patterns", [])):
				_check_regex(pattern, f"{aw}.version_patterns[{k}]", groups=1)
			for k, endpoint in enumerate(api.get("endpoints", [])):
				ew = f"{aw}.endpoints[{k}]"
				_check_regex(endpoint.get("regex", ""), ew)
				_require(
					endpoint.get("status") in API_ENDPOINT_STATUSES,
					ew,
					f"status must be one of {API_ENDPOINT_STATUSES}",
				)
			for k, pin in enumerate(api.get("sdk_pins", [])):
				pw2 = f"{aw}.sdk_pins[{k}]"
				_require(pin.get("ecosystem") in ECOSYSTEMS, pw2, "bad ecosystem")
				_require(
					bool(pin.get("package")) and bool(pin.get("file")), pw2, "'package' and 'file' required"
				)
				_check_regex(pin.get("regex", ""), pw2, groups=1)
			for k, entry in enumerate(api.get("versions", [])):
				_require(
					entry.get("status") in API_ENDPOINT_STATUSES,
					f"{aw}.versions[{k}]",
					f"status must be one of {API_ENDPOINT_STATUSES}",
				)


def load(sources: list[str]) -> Catalog:
	"""Load and merge catalogs; later sources override providers with the same id."""
	merged: dict[str, dict] = {}
	for source in sources:
		try:
			doc = json.loads(read_source(source))
		except (OSError, json.JSONDecodeError) as exc:
			raise CatalogError(f"{source}: {exc}") from exc
		validate(doc, where=source)
		for provider in doc["providers"]:
			merged[provider["id"]] = provider
	catalog = Catalog(providers=list(merged.values()), sources=list(sources))
	catalog.reindex()
	return catalog
