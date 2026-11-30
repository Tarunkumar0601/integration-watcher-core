"""Render scan results as table, JSON, Markdown or SARIF 2.1.0."""

from __future__ import annotations

import json

from integration_watch_core import __version__
from integration_watch_core.models import ApiFinding, SdkFinding, severity

Finding = SdkFinding | ApiFinding


def sort_findings(findings: list[Finding]) -> list[Finding]:
	return sorted(findings, key=lambda f: (-severity(f.status), f.category, f.provider_name, f.kind))


def _sdk_row(f: SdkFinding) -> list[str]:
	return [
		f.status,
		f.provider_name,
		f"{f.ecosystem}:{f.package}",
		f.installed,
		f.latest or "?",
		f.note or (f"min {f.min_supported}" if f.min_supported else ""),
		f.source,
	]


def _api_row(f: ApiFinding) -> list[str]:
	where = f.locations[0] if f.locations else None
	more = f" (+{len(f.locations) - 1})" if len(f.locations) > 1 else ""
	note = f.note
	if f.replacement:
		note = f"{note} -> {f.replacement}".strip(" ->") if note else f"use {f.replacement}"
	return [
		f.status,
		f.provider_name,
		f"API:{f.api_name}",
		f.version or "?",
		f.latest or "",
		note,
		f"{where.path}:{where.line}{more}" if where else "",
	]


def to_table(findings: list[Finding]) -> str:
	if not findings:
		return "No provider SDKs or API usages found.\n"
	header = ["STATUS", "PROVIDER", "COMPONENT", "IN USE", "LATEST", "NOTE", "WHERE"]
	rows = [_sdk_row(f) if f.kind == "sdk" else _api_row(f) for f in sort_findings(findings)]
	last = len(header) - 1
	widths = [min(max(len(str(r[i])) for r in [header, *rows]), 60) for i in range(last)]
	lines = []
	for row in [header, *rows]:
		cells = [str(c)[: widths[i]].ljust(widths[i]) for i, c in enumerate(row[:last])]
		lines.append("  ".join([*cells, str(row[last])]).rstrip())  # never cut the file:line column
	return "\n".join(lines) + "\n"


def to_json(findings: list[Finding], warnings: list[str] | None = None) -> str:
	return json.dumps(
		{
			"tool": "integration-watch",
			"version": __version__,
			"findings": [f.to_dict() for f in sort_findings(findings)],
			"warnings": warnings or [],
		},
		indent=2,
	)


def to_markdown(findings: list[Finding]) -> str:
	issues = [f for f in sort_findings(findings) if severity(f.status) >= 2]
	ok = len(findings) - len(issues)
	out = ["## Integration Watch", ""]
	if not issues:
		out.append(f"All {len(findings)} provider SDK/API checks are OK. :white_check_mark:")
		return "\n".join(out) + "\n"
	out += [
		"| Status | Provider | Component | In use | Latest | Note | Where |",
		"|---|---|---|---|---|---|---|",
	]
	for f in issues:
		row = _sdk_row(f) if f.kind == "sdk" else _api_row(f)
		out.append("| " + " | ".join(str(c).replace("|", "\\|") for c in row) + " |")
	out += ["", f"{ok} other check(s) OK or informational."]
	return "\n".join(out) + "\n"


_LEVEL = {4: "error", 3: "warning", 2: "note", 1: "note"}


def to_sarif(findings: list[Finding]) -> str:
	rules, results = {}, []
	for f in sort_findings(findings):
		level = _LEVEL.get(severity(f.status))
		if not level:
			continue  # OK results are not alerts
		rule_id = f"{f.kind}/{f.status.lower().replace(' ', '-')}"
		rules.setdefault(
			rule_id,
			{
				"id": rule_id,
				"name": f"{'SDK' if f.kind == 'sdk' else 'API'} {f.status}",
				"shortDescription": {
					"text": f"Provider {'SDK' if f.kind == 'sdk' else 'API'} version: {f.status}"
				},
				"defaultConfiguration": {"level": level},
			},
		)
		if f.kind == "sdk":
			text = f"{f.provider_name} SDK {f.package} {f.installed} is {f.status.lower()} (latest {f.latest or '?'}). {f.note}"
			locations = [{"physicalLocation": {"artifactLocation": {"uri": f.source}}}]
		else:
			text = (
				f"{f.provider_name} {f.api_name} API {f.version or '(unknown version)'}: {f.status}. {f.note}"
			)
			if f.replacement:
				text += f" Replacement: {f.replacement}."
			locations = [
				{
					"physicalLocation": {
						"artifactLocation": {"uri": loc.path},
						"region": {"startLine": loc.line},
					}
				}
				for loc in f.locations[:10]
			]
		results.append(
			{"ruleId": rule_id, "level": level, "message": {"text": text.strip()}, "locations": locations}
		)
	sarif = {
		"$schema": "https://json.schemastore.org/sarif-2.1.0.json",
		"version": "2.1.0",
		"runs": [
			{
				"tool": {
					"driver": {
						"name": "integration-watch",
						"version": __version__,
						"informationUri": "https://github.com/Tarunkumar0601/integration-watcher-core",
						"rules": list(rules.values()),
					}
				},
				"results": results,
			}
		],
	}
	return json.dumps(sarif, indent=2)
