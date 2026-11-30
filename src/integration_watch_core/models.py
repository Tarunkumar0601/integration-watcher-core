"""Plain data types shared by collectors, checks and reports."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

# Ecosystem identifiers (OSV naming where one exists).
PYPI = "PyPI"
NPM = "npm"
PACKAGIST = "Packagist"
MAVEN = "Maven"
RUBYGEMS = "RubyGems"
NUGET = "NuGet"
GO = "Go"
ECOSYSTEMS = (PYPI, NPM, PACKAGIST, MAVEN, RUBYGEMS, NUGET, GO)

# SDK statuses, worst first.
SDK_UNSUPPORTED = "Unsupported"
SDK_MAJOR_BEHIND = "Major behind"
SDK_MINOR_BEHIND = "Minor behind"
SDK_UNKNOWN = "Unknown"
SDK_UP_TO_DATE = "Up to date"
SDK_STATUSES = (SDK_UNSUPPORTED, SDK_MAJOR_BEHIND, SDK_MINOR_BEHIND, SDK_UNKNOWN, SDK_UP_TO_DATE)

# API statuses, worst first.
API_SUNSET = "Sunset"
API_DEPRECATED = "Deprecated"
API_UNKNOWN = "Unknown"
API_SUPPORTED = "Supported"
API_CURRENT = "Current"
API_STATUSES = (API_SUNSET, API_DEPRECATED, API_UNKNOWN, API_SUPPORTED, API_CURRENT)

# One shared severity scale so CLI --fail-on and adapters can rank both kinds.
SEVERITY = {
	SDK_UNSUPPORTED: 4,
	API_SUNSET: 4,
	SDK_MAJOR_BEHIND: 3,
	API_DEPRECATED: 3,
	SDK_MINOR_BEHIND: 2,
	SDK_UNKNOWN: 1,
	API_UNKNOWN: 1,
	API_SUPPORTED: 1,
	SDK_UP_TO_DATE: 0,
	API_CURRENT: 0,
}


@dataclass(frozen=True)
class Component:
	"""An installed or locked package found in the scanned project."""

	ecosystem: str
	name: str
	version: str
	source: str  # file the version was read from
	install_path: str | None = None  # package directory, when installed files are available


@dataclass
class Location:
	path: str
	line: int
	text: str


@dataclass
class SdkFinding:
	kind = "sdk"
	provider: str
	provider_name: str
	category: str
	ecosystem: str
	package: str
	installed: str
	latest: str | None
	min_supported: str | None
	status: str
	source: str
	note: str = ""
	changelog: str | None = None
	replacement: str | None = None

	def to_dict(self) -> dict:
		return {"kind": self.kind, **asdict(self)}


@dataclass
class ApiFinding:
	kind = "api"
	provider: str
	provider_name: str
	category: str
	api: str
	api_name: str
	version: str | None
	status: str
	note: str = ""
	sunset: str | None = None
	latest: str | None = None
	replacement: str | None = None
	docs: str | None = None
	release_notes: str | None = None
	locations: list[Location] = field(default_factory=list)

	def to_dict(self) -> dict:
		return {"kind": self.kind, **asdict(self)}


def severity(status: str) -> int:
	return SEVERITY.get(status, 0)
