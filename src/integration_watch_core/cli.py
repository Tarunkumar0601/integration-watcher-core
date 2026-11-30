"""Command line: ``integration-watch scan`` / ``integration-watch catalog list``."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from integration_watch_core import __version__, report
from integration_watch_core.catalog import CatalogError, load
from integration_watch_core.models import ECOSYSTEMS, severity
from integration_watch_core.scan import scan

DEFAULT_CATALOG = "https://raw.githubusercontent.com/Tarunkumar0601/integration-advisories/main/catalog.json"
FAIL_ON = {"none": 99, "unsupported": 4, "sunset": 4, "major": 3, "deprecated": 3, "minor": 2, "unknown": 1}
FORMATS = {"table", "json", "markdown", "sarif"}


def _catalog_sources(args) -> list[str]:
	if args.catalog:
		return args.catalog
	env = os.environ.get("INTEGRATION_WATCH_CATALOG")
	return [s.strip() for s in env.split(",") if s.strip()] if env else [DEFAULT_CATALOG]


def _build_parser() -> argparse.ArgumentParser:
	parser = argparse.ArgumentParser(
		prog="integration-watch",
		description="Check provider SDK and API versions (Stripe, Razorpay, Shopify, ...) in any project.",
	)
	parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
	sub = parser.add_subparsers(dest="command", required=True)

	s = sub.add_parser("scan", help="scan a project directory")
	s.add_argument("--path", default=".", help="project root to scan (default: .)")
	s.add_argument(
		"--catalog",
		action="append",
		help="catalog URL or file; repeatable (default: $INTEGRATION_WATCH_CATALOG or the public catalog)",
	)
	s.add_argument("--format", choices=sorted(FORMATS), default="table")
	s.add_argument("--output", help="write the report to this file instead of stdout")
	s.add_argument("--fail-on", choices=list(FAIL_ON), default="none", help="exit 1 at or above this status")
	s.add_argument("--checks", default="sdk,api", help="comma list of: sdk, api (default: both)")
	s.add_argument(
		"--ecosystem", action="append", choices=ECOSYSTEMS, help="limit SDK collectors; repeatable"
	)
	s.add_argument("--python-env", action="append", type=Path, help="python virtualenv to read; repeatable")
	s.add_argument("--include-tests", action="store_true", help="also scan test files for API usage")
	s.add_argument("--only-issues", action="store_true", help="hide OK / informational results")

	c = sub.add_parser("catalog", help="inspect catalogs")
	c.add_argument("action", choices=["list"])
	c.add_argument("--catalog", action="append")
	return parser


def _cmd_scan(args) -> int:
	checks = tuple(x.strip() for x in args.checks.split(",") if x.strip())
	if not set(checks) <= {"sdk", "api"}:
		print(f"--checks: unknown value in {args.checks!r}", file=sys.stderr)
		return 2
	root = Path(args.path)
	if not root.exists():
		print(f"--path: {root} does not exist", file=sys.stderr)
		return 2
	catalog = load(_catalog_sources(args))
	result = scan(
		root,
		catalog,
		checks=checks,
		ecosystems=args.ecosystem,
		python_envs=args.python_env,
		include_tests=args.include_tests,
	)
	findings = result.findings
	if args.only_issues:
		findings = [f for f in findings if severity(f.status) >= 2]
	if args.format == "json":
		text = report.to_json(findings, result.warnings)
	elif args.format == "markdown":
		text = report.to_markdown(findings)
	elif args.format == "sarif":
		text = report.to_sarif(findings)
	else:
		text = report.to_table(findings)
	if args.output:
		Path(args.output).write_text(text, encoding="utf-8")
	else:
		sys.stdout.write(text)
	for warning in result.warnings:
		print(f"warning: {warning}", file=sys.stderr)
	worst = max((severity(f.status) for f in result.findings), default=0)
	return 1 if worst >= FAIL_ON[args.fail_on] else 0


def _cmd_catalog(args) -> int:
	catalog = load(_catalog_sources(args))
	for provider in sorted(catalog.providers, key=lambda p: (p["category"], p["name"])):
		print(f"{provider['category']}: {provider['name']} ({provider['id']})")
		for pkg in provider.get("packages", []):
			flag = " [deprecated]" if pkg.get("deprecated") else ""
			print(f"  sdk  {pkg['ecosystem']:<10} {pkg['name']:<45} latest {pkg.get('latest') or '?'}{flag}")
		for api in provider.get("apis", []):
			print(f"  api  {api.get('name', api['id'])}")
	return 0


def main(argv: list[str] | None = None) -> int:
	args = _build_parser().parse_args(argv)
	try:
		return _cmd_scan(args) if args.command == "scan" else _cmd_catalog(args)
	except CatalogError as exc:
		print(f"catalog error: {exc}", file=sys.stderr)
		return 2


if __name__ == "__main__":
	sys.exit(main())
