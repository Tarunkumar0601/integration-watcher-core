"""One-call programmatic API used by the CLI and framework adapters."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from integration_watch_core.api_scan import scan_apis
from integration_watch_core.catalog import Catalog
from integration_watch_core.check import check_sdks
from integration_watch_core.collectors import collect_all
from integration_watch_core.models import ApiFinding, Component, SdkFinding
from integration_watch_core.walk import clear_cache


@dataclass
class ScanResult:
	sdk: list[SdkFinding] = field(default_factory=list)
	api: list[ApiFinding] = field(default_factory=list)
	warnings: list[str] = field(default_factory=list)

	@property
	def findings(self) -> list[SdkFinding | ApiFinding]:
		return [*self.sdk, *self.api]


def scan(
	root: Path,
	catalog: Catalog,
	checks: tuple[str, ...] = ("sdk", "api"),
	ecosystems: list[str] | None = None,
	python_envs: list[Path] | None = None,
	include_tests: bool = False,
	components: list[Component] | None = None,
	today: date | None = None,
) -> ScanResult:
	"""Scan ``root``. Adapters may pass ``components`` they collected themselves
	(e.g. from a live interpreter) instead of reading lockfiles."""
	clear_cache()
	result = ScanResult()
	if components is None:
		components, result.warnings = collect_all(Path(root), ecosystems, python_envs)
	if "sdk" in checks:
		result.sdk = check_sdks(components, catalog)
	if "api" in checks:
		result.api = scan_apis(Path(root), catalog, components, include_tests=include_tests, today=today)
	return result
