import pytest

from integration_watch_core import versions
from integration_watch_core.models import GO, MAVEN, NPM, NUGET, PACKAGIST, PYPI, RUBYGEMS


@pytest.mark.parametrize(
	"eco,a,b,expected",
	[
		(PYPI, "10.12.1", "17.1.0", -1),
		(PYPI, "2.0.0rc1", "2.0.0", -1),
		(PYPI, "1.0.post1", "1.0", 1),
		(NPM, "1.0.0-beta.2", "1.0.0-beta.11", -1),
		(NPM, "1.0.0-alpha", "1.0.0", -1),
		(NPM, "2.0.0", "10.0.0", -1),
		(GO, "v87.2.0", "87.2.0", 0),
		(GO, "2.0.0+incompatible", "2.0.1", -1),
		(NUGET, "53.2.0.1", "53.2.0", 1),
		(PACKAGIST, "v1.2.3", "1.2.3", 0),
		(PACKAGIST, "1.2.3-RC1", "1.2.3", -1),
		(PACKAGIST, "1.2.3-p1", "1.2.3", 1),
		(PACKAGIST, "1.2.3-beta2", "1.2.3-RC1", -1),
		(MAVEN, "1.0-beta", "1.0", -1),
		(MAVEN, "1.0.0", "1", 0),
		(MAVEN, "34.2.0", "9.0.0", 1),
		(MAVEN, "1.0-rc1", "1.0-beta3", 1),
		(RUBYGEMS, "1.0.a", "1.0", -1),
		(RUBYGEMS, "21.1.0", "3.2", 1),
		(RUBYGEMS, "1.0", "1.0.0", 0),
	],
)
def test_compare(eco, a, b, expected):
	assert versions.compare(eco, a, b) == expected


def test_unparseable_returns_none():
	assert versions.compare(PYPI, "not-a-version", "1.0") is None
	assert versions.compare(NPM, "latest", "1.0.0") is None
	assert versions.compare(PACKAGIST, "dev-master", "1.0.0") is None


def test_release_parts():
	assert versions.release(PYPI, "10.12.1") == (10, 12, 1)
	assert versions.release(GO, "v87.2.0") == (87, 2, 0)
	assert versions.release(MAVEN, "1.4.10-rc1") == (1, 4, 10)
	assert versions.release(RUBYGEMS, "3.2.a") == (3, 2)


def test_prerelease():
	assert versions.is_prerelease(NPM, "1.0.0-rc.1")
	assert not versions.is_prerelease(NPM, "1.0.0")
	assert versions.is_prerelease(MAVEN, "1.0-SNAPSHOT")
	assert versions.is_prerelease(PACKAGIST, "2.0.0-beta1")


def test_sort_key_puts_unparseable_first():
	assert sorted(["2.0.0", "garbage", "1.0.0"], key=versions.sort_key(NPM)) == ["garbage", "1.0.0", "2.0.0"]


def test_api_version_key():
	assert versions.api_version_key("2024-06-20") < versions.api_version_key("2026-11-18.endive")
	assert versions.api_version_key("2024-01") < versions.api_version_key("2024-04")
	assert versions.api_version_key("v1") < versions.api_version_key("v2")
