"""SDK version status: compare each provider SDK found against the catalog."""

from __future__ import annotations

from integration_watch_core import versions
from integration_watch_core.catalog import Catalog, normalize_name
from integration_watch_core.models import (
	SDK_MAJOR_BEHIND,
	SDK_MINOR_BEHIND,
	SDK_UNKNOWN,
	SDK_UNSUPPORTED,
	SDK_UP_TO_DATE,
	Component,
	SdkFinding,
)


def sdk_status(ecosystem: str, installed: str, pkg: dict) -> tuple[str, str]:
	"""(status, note) for one installed version against a catalog package entry."""
	if pkg.get("deprecated"):
		return SDK_UNSUPPORTED, pkg.get("note") or "This SDK is deprecated by the provider"
	minimum = pkg.get("min_supported")
	if minimum:
		below = versions.compare(ecosystem, installed, minimum)
		if below is not None and below < 0:
			return SDK_UNSUPPORTED, f"Below minimum supported version {minimum}"
	latest = pkg.get("latest")
	if not latest:
		return SDK_UNKNOWN, "Latest version not known in catalog"
	cmp = versions.compare(ecosystem, installed, latest)
	if cmp is None:
		return SDK_UNKNOWN, f"Could not parse version {installed!r}"
	if cmp >= 0:
		return SDK_UP_TO_DATE, ""
	have, want = versions.release(ecosystem, installed), versions.release(ecosystem, latest)
	if have and want and have[0] < want[0]:
		return SDK_MAJOR_BEHIND, f"{want[0] - have[0]} major version(s) behind"
	return SDK_MINOR_BEHIND, ""


def check_sdks(components: list[Component], catalog: Catalog) -> list[SdkFinding]:
	findings: list[SdkFinding] = []
	seen: set[tuple[str, str, str]] = set()
	for comp in components:
		hit = catalog.package(comp.ecosystem, comp.name)
		if hit is None:
			continue  # not a provider SDK: out of scope by design
		key = (comp.ecosystem, normalize_name(comp.ecosystem, comp.name), comp.version)
		if key in seen:
			continue  # same version seen via env + lockfile: report once
		seen.add(key)
		provider, pkg = hit
		status, note = sdk_status(comp.ecosystem, comp.version, pkg)
		findings.append(
			SdkFinding(
				provider=provider["id"],
				provider_name=provider["name"],
				category=provider["category"],
				ecosystem=comp.ecosystem,
				package=pkg["name"],
				installed=comp.version,
				latest=pkg.get("latest"),
				min_supported=pkg.get("min_supported"),
				status=status,
				source=comp.source,
				note=note,
				changelog=pkg.get("changelog"),
				replacement=pkg.get("replacement"),
			)
		)
	return findings
