"""Version ordering per ecosystem.

Only *ordering* is needed (is installed older than latest? which major?), so each
ecosystem gets a comparator plus a helper that extracts the numeric release
parts. Unparseable versions return ``None`` so callers can report "Unknown"
rather than guessing.
"""

from __future__ import annotations

import re
from functools import cmp_to_key

from packaging.version import InvalidVersion, Version

from integration_watch_core.models import GO, MAVEN, NPM, NUGET, PACKAGIST, PYPI, RUBYGEMS

_NUM = re.compile(r"\d+")


def _cmp(a, b) -> int:
	return (a > b) - (a < b)


# --------------------------------------------------------------------------- PyPI


def _pypi_parse(v: str) -> Version | None:
	try:
		return Version(v)
	except InvalidVersion:
		return None


def _pypi_compare(a: str, b: str) -> int | None:
	pa, pb = _pypi_parse(a), _pypi_parse(b)
	if pa is None or pb is None:
		return None
	return _cmp(pa, pb)


def _pypi_release(v: str) -> tuple[int, ...] | None:
	p = _pypi_parse(v)
	return p.release if p else None


def _pypi_pre(v: str) -> bool:
	p = _pypi_parse(v)
	return bool(p and (p.is_prerelease or p.is_devrelease))


# ------------------------------------------------------------------ SemVer family
# npm, Go, NuGet (SemVer 2.0 with optional 4th part).

_SEMVER = re.compile(r"^[vV]?(?P<nums>\d+(?:\.\d+)*)(?:-(?P<pre>[0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?$")


def _semver_split(v: str):
	v = v.strip().replace("+incompatible", "")
	m = _SEMVER.match(v)
	if not m:
		return None
	nums = tuple(int(n) for n in m.group("nums").split("."))
	pre = m.group("pre")
	pre_ids = tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in pre.split(".")) if pre else ()
	return nums, pre_ids


def _pad(a: tuple[int, ...], b: tuple[int, ...]):
	n = max(len(a), len(b), 3)
	return a + (0,) * (n - len(a)), b + (0,) * (n - len(b))


def _semver_compare(a: str, b: str) -> int | None:
	sa, sb = _semver_split(a), _semver_split(b)
	if sa is None or sb is None:
		return None
	na, nb = _pad(sa[0], sb[0])
	if na != nb:
		return _cmp(na, nb)
	pa, pb = sa[1], sb[1]
	if not pa and not pb:
		return 0
	if not pa:
		return 1  # release > pre-release
	if not pb:
		return -1
	return _cmp(pa, pb)


def _semver_release(v: str) -> tuple[int, ...] | None:
	s = _semver_split(v)
	return s[0] if s else None


def _semver_pre(v: str) -> bool:
	s = _semver_split(v)
	return bool(s and s[1])


# ---------------------------------------------------------------------- Packagist
# Composer stabilities: dev < alpha < beta < RC < stable < patch.

_PKG = re.compile(
	r"^[vV]?(?P<nums>\d+(?:\.\d+)*)(?:[-.]?(?P<stab>dev|alpha|a|beta|b|rc|patch|pl|p)\.?(?P<n>\d*))?$",
	re.IGNORECASE,
)
_STAB_RANK = {"dev": 0, "alpha": 1, "a": 1, "beta": 2, "b": 2, "rc": 3, "": 4, "patch": 5, "pl": 5, "p": 5}


def _packagist_key(v: str):
	v = v.strip()
	if v.lower().startswith("dev-") or v.lower().endswith(".x-dev"):
		return None  # branch aliases have no comparable release
	m = _PKG.match(v)
	if not m:
		return None
	nums = tuple(int(n) for n in m.group("nums").split("."))
	stab = (m.group("stab") or "").lower()
	return nums, _STAB_RANK[stab], int(m.group("n") or 0)


def _packagist_compare(a: str, b: str) -> int | None:
	ka, kb = _packagist_key(a), _packagist_key(b)
	if ka is None or kb is None:
		return None
	na, nb = _pad(ka[0], kb[0])
	return _cmp((na, ka[1], ka[2]), (nb, kb[1], kb[2]))


def _packagist_release(v: str):
	k = _packagist_key(v)
	return k[0] if k else None


def _packagist_pre(v: str) -> bool:
	k = _packagist_key(v)
	return bool(k and k[1] < _STAB_RANK[""])


# -------------------------------------------------------------------------- Maven
# Simplified ComparableVersion: numeric items compare numerically; qualifiers by
# a well-known rank; unknown qualifiers sort after known ones, lexically.

_MAVEN_QUAL = {
	"alpha": 1,
	"a": 1,
	"beta": 2,
	"b": 2,
	"milestone": 3,
	"m": 3,
	"rc": 4,
	"cr": 4,
	"snapshot": 5,
	"": 6,
	"ga": 6,
	"final": 6,
	"release": 6,
	"sp": 7,
}


def _maven_items(v: str):
	items = []
	for token in re.findall(r"\d+|[A-Za-z]+", v.strip()):
		if token.isdigit():
			items.append((1, int(token), ""))
		else:
			q = token.lower()
			items.append((0, _MAVEN_QUAL.get(q, 8), q if q not in _MAVEN_QUAL else ""))
	while items and items[-1] == (1, 0, ""):
		items.pop()  # 1.0.0 == 1
	return items


def _maven_compare(a: str, b: str) -> int | None:
	if not _NUM.search(a) or not _NUM.search(b):
		return None
	ia, ib = _maven_items(a), _maven_items(b)
	release_item = (0, _MAVEN_QUAL[""], "")
	for i in range(max(len(ia), len(ib))):
		x = ia[i] if i < len(ia) else None
		y = ib[i] if i < len(ib) else None
		# A missing item equals "0" against a number, or "release" against a qualifier,
		# so 1.0 == 1, 1.0-beta < 1.0 and 1.0-sp > 1.0.
		if x is None:
			x = (1, 0, "") if y[0] == 1 else release_item
		if y is None:
			y = (1, 0, "") if x[0] == 1 else release_item
		if x == y:
			continue
		if x[0] != y[0]:
			return 1 if x[0] == 1 else -1  # number beats qualifier at the same position
		return _cmp(x, y)
	return 0


def _maven_release(v: str):
	nums = []
	for token in re.findall(r"\d+|[A-Za-z]+", v):
		if not token.isdigit():
			break
		nums.append(int(token))
	return tuple(nums) or None


def _maven_pre(v: str) -> bool:
	return any(item[0] == 0 and item[1] < _MAVEN_QUAL[""] for item in _maven_items(v))


# ----------------------------------------------------------------------- RubyGems
# Gem::Version: segments split on dots and digit/letter boundaries; a letter
# segment marks a pre-release and sorts before any number.


def _gem_segments(v: str):
	if not re.match(r"^\d", v.strip()):
		return None
	segs = [int(s) if s.isdigit() else s for s in re.findall(r"\d+|[A-Za-z]+", v.strip())]
	while len(segs) > 1 and segs[-1] == 0:
		segs.pop()
	return segs


def _gem_compare(a: str, b: str) -> int | None:
	sa, sb = _gem_segments(a), _gem_segments(b)
	if sa is None or sb is None:
		return None
	for i in range(max(len(sa), len(sb))):
		x = sa[i] if i < len(sa) else 0
		y = sb[i] if i < len(sb) else 0
		if x == y:
			continue
		if isinstance(x, str) and isinstance(y, int):
			return -1
		if isinstance(x, int) and isinstance(y, str):
			return 1
		return _cmp(x, y)
	return 0


def _gem_release(v: str):
	segs = _gem_segments(v)
	if segs is None:
		return None
	nums = []
	for s in segs:
		if isinstance(s, str):
			break
		nums.append(s)
	return tuple(nums)


def _gem_pre(v: str) -> bool:
	segs = _gem_segments(v)
	return bool(segs and any(isinstance(s, str) for s in segs))


# ------------------------------------------------------------------------ dispatch

_COMPARE = {
	PYPI: _pypi_compare,
	NPM: _semver_compare,
	GO: _semver_compare,
	NUGET: _semver_compare,
	PACKAGIST: _packagist_compare,
	MAVEN: _maven_compare,
	RUBYGEMS: _gem_compare,
}
_RELEASE = {
	PYPI: _pypi_release,
	NPM: _semver_release,
	GO: _semver_release,
	NUGET: _semver_release,
	PACKAGIST: _packagist_release,
	MAVEN: _maven_release,
	RUBYGEMS: _gem_release,
}
_PRE = {
	PYPI: _pypi_pre,
	NPM: _semver_pre,
	GO: _semver_pre,
	NUGET: _semver_pre,
	PACKAGIST: _packagist_pre,
	MAVEN: _maven_pre,
	RUBYGEMS: _gem_pre,
}


def compare(ecosystem: str, a: str, b: str) -> int | None:
	"""-1/0/1 like ``cmp``; ``None`` when either version can't be parsed."""
	return _COMPARE[ecosystem](a, b)


def release(ecosystem: str, v: str) -> tuple[int, ...] | None:
	"""Numeric release parts, e.g. (10, 12, 1); ``None`` when unparseable."""
	return _RELEASE[ecosystem](v)


def is_prerelease(ecosystem: str, v: str) -> bool:
	return _PRE[ecosystem](v)


def sort_key(ecosystem: str):
	"""Key for ``sorted()``; unparseable versions sort first."""

	def _c(a: str, b: str) -> int:
		r = compare(ecosystem, a, b)
		if r is not None:
			return r
		return _cmp(release(ecosystem, a) is not None, release(ecosystem, b) is not None)

	return cmp_to_key(_c)


# ------------------------------------------------------------------- API versions
# Provider API versions are dated (2024-06-20, 2024-01, 2025-09-30.clover) or
# simple (v1, v2, 2.0). Dates compare as strings; "vN" numerically.


def api_version_key(v: str):
	m = re.match(r"^(\d{4})-(\d{2})(?:-(\d{2}))?", v)
	if m:
		return (1, int(m.group(1)), int(m.group(2)), int(m.group(3) or 0))
	nums = tuple(int(n) for n in _NUM.findall(v))
	return (0, *nums) if nums else (-1,)
