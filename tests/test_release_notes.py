import json

from integration_watch_core.release_notes import (
	api_notes,
	find_version_section,
	format_release_notes_url,
	parse_changelog,
	raw_github_url,
	registry_repo,
	sdk_notes,
)

STRIPE_STYLE = """# Changelog

## <a id="3-1-0"></a>3.1.0 - 2026-11-18
* Add `timeout` to the client

## <a id="3-0-0"></a>3.0.0 - 2026-11-11
### Breaking changes
* Removed the deprecated `charges.create` helper
* Dropped support for Python 3.8

## 2.5.0 - 2026-10-01
* Security: validate webhook signatures in constant time

## 2.4.0 - 2026-09-01
* Something old
"""

RAW = "https://raw.githubusercontent.com/acme/acme-python/master/CHANGELOG.md"
BLOB = "https://github.com/acme/acme-python/blob/master/CHANGELOG.md"


def fake(pages: dict):
	calls = []

	def fetch(url, headers):
		calls.append(url)
		value = pages.get(url)
		return value.encode() if isinstance(value, str) else value

	fetch.calls = calls
	return fetch


def test_parse_changelog_keeps_subheadings_inside_release():
	sections = parse_changelog(STRIPE_STYLE)
	assert [s.version for s in sections] == ["3.1.0", "3.0.0", "2.5.0", "2.4.0"]
	assert "### Breaking changes" in sections[1].body
	assert sections[0].title == "3.1.0 - 2026-11-18"


def test_parse_rdoc_and_link_style_headings():
	assert [
		s.version for s in parse_changelog("== Unreleased\n\n== Version 12.7.0\n* x\n== Version 12.6.0\n* y")
	] == [
		"12.7.0",
		"12.6.0",
	]
	assert parse_changelog("## [2.0.1][2.0.1] - 2026-03-09\n* fix\n")[0].version == "2.0.1"


def test_sdk_notes_range_majors_and_highlights():
	notes = sdk_notes("PyPI", "acme", "2.4.0", "3.1.0", BLOB, fetch=fake({RAW: STRIPE_STYLE}))
	assert notes.error is None
	assert notes.source_url == BLOB
	assert [s.version for s in notes.sections] == ["3.1.0", "3.0.0", "2.5.0"]
	assert notes.majors == ["3.0.0"]
	texts = [h["text"] for h in notes.highlights]
	assert texts[0].startswith("Removed the deprecated")  # major release first
	assert any("Security" in t for t in texts)


def test_sdk_notes_falls_back_to_github_releases_from_registry():
	releases = [
		{"tag_name": "v2.0.1", "name": "v2.0.1", "body": "* fix", "draft": False, "prerelease": False},
		{"tag_name": "v2.1.0b1", "name": "beta", "body": "", "draft": False, "prerelease": True},
		{
			"tag_name": "v2.0.0",
			"name": "v2.0.0",
			"body": "* breaking: new auth",
			"draft": False,
			"prerelease": False,
		},
	]
	fetch = fake(
		{
			"https://pypi.org/pypi/acme/json": json.dumps(
				{"info": {"project_urls": {"Source": "https://github.com/acme/acme-python"}}}
			),
			"https://api.github.com/repos/acme/acme-python/releases?per_page=100": json.dumps(releases),
		}
	)
	notes = sdk_notes("PyPI", "acme", "1.9.0", "2.0.1", fetch=fetch)
	assert [s.version for s in notes.sections] == ["2.0.1", "2.0.0"]
	assert notes.majors == ["2.0.0"]
	assert notes.source_url == "https://github.com/acme/acme-python/releases"


def test_sdk_notes_reports_when_latest_section_missing():
	notes = sdk_notes("PyPI", "acme", "2.4.0", "9.0.0", BLOB, fetch=fake({RAW: STRIPE_STYLE}))
	assert notes.sections == []
	assert notes.error


def test_registry_repo_npm_git_url():
	fetch = fake(
		{
			"https://registry.npmjs.org/@acme/sdk/latest": json.dumps(
				{"repository": {"url": "git+https://github.com/acme/sdk.git"}}
			)
		}
	)
	assert registry_repo("npm", "@acme/sdk", fetch) == "https://github.com/acme/sdk.git"
	assert registry_repo("Go", "github.com/acme/sdk-go/v3") == "https://github.com/acme/sdk-go/v3"


def test_raw_github_url():
	assert raw_github_url(BLOB) == RAW
	assert raw_github_url("https://github.com/acme/acme-python/releases") is None


def test_api_release_notes_url_and_dated_section():
	url = format_release_notes_url("https://docs.example.com/changelog/{codename}.md", "2026-11-18.endive")
	assert url == "https://docs.example.com/changelog/endive.md"
	assert (
		format_release_notes_url("https://shop.example/notes/{version}", "2025-01")
		== "https://shop.example/notes/2025-01"
	)
	page = (
		"# Endive\n\nintro\n\n#### 18 November 2026\n\n- New thing\n\n#### 30 September 2026\n\n- Old thing\n"
	)
	section = find_version_section(page, "2026-11-18.endive")
	assert section.title == "18 November 2026" and section.body == "- New thing"

	notes = api_notes("Acme API", "2024-06-20", "2026-11-18.endive", url, fetch=fake({url: page}))
	assert notes.sections[0].body == "- New thing"
	html_page = api_notes("Shop API", "2024-01", "2026-10", "https://shop.example/notes/2026-10")
	assert html_page.sections == [] and html_page.error is None


def test_sdk_notes_up_to_date_shows_latest_release_only():
	notes = sdk_notes("PyPI", "acme", "3.1.0", "3.1.0", BLOB, fetch=fake({RAW: STRIPE_STYLE}))
	assert [s.version for s in notes.sections] == ["3.1.0"]
	assert notes.majors == []
