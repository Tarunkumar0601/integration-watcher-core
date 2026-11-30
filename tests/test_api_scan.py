from datetime import date

import pytest
from conftest import make_venv, write

from integration_watch_core.api_scan import quarterly_status, scan_apis
from integration_watch_core.collectors import collect_all
from integration_watch_core.models import API_CURRENT, API_DEPRECATED, API_SUNSET, API_SUPPORTED, API_UNKNOWN

TODAY = date(2026, 11, 30)


def by_version(findings):
	return {(f.provider, f.version): f for f in findings}


def test_explicit_versions_across_languages(project, catalog):
	write(project, "py/pay.py", 'import stripe\nstripe.api_version = "2024-06-20"\n')
	write(
		project,
		"js/pay.ts",
		"import Stripe from 'stripe';\nconst s = new Stripe(key, { apiVersion: '2026-11-18.endive' });\n",
	)
	write(project, "php/Pay.php", "<?php // stripe\n$h = ['Stripe-Version' => '2024-06-20'];\n")
	found = by_version(scan_apis(project, catalog, today=TODAY))
	old = found[("stripe", "2024-06-20")]
	assert old.status == API_SUPPORTED and "2026-11-18.endive" in old.note
	assert {loc.path for loc in old.locations} == {"py/pay.py", "php/Pay.php"}
	assert found[("stripe", "2026-11-18.endive")].status == API_CURRENT


def test_sdk_pin_used_when_no_explicit_version(project, catalog):
	site = make_venv(project, {"stripe": "10.12.1"})
	write(site, "stripe/_api_version.py", 'class _ApiVersion:\n    CURRENT = "2024-06-20"\n')
	write(project, "app.py", "import stripe\nstripe.PaymentIntent.create()\n")
	components, _ = collect_all(project)
	findings = scan_apis(project, catalog, components, today=TODAY)
	(f,) = [f for f in findings if f.provider == "stripe"]
	assert f.version == "2024-06-20" and "pinned by stripe 10.12.1" in f.note
	assert f.locations[0].path.endswith("stripe/_api_version.py")


def test_explicit_version_wins_over_sdk_pin(project, catalog):
	site = make_venv(project, {"stripe": "10.12.1"})
	write(site, "stripe/_api_version.py", 'CURRENT = "2024-06-20"\n')
	write(project, "app.py", 'import stripe\nstripe.api_version = "2026-11-18.endive"\n')
	components, _ = collect_all(project)
	versions = {f.version for f in scan_apis(project, catalog, components, today=TODAY)}
	assert versions == {"2026-11-18.endive"}


def test_npm_sdk_pin(project, catalog):
	write(project, "web/package-lock.json", '{"packages": {"node_modules/stripe": {"version": "14.0.0"}}}')
	write(project, "web/node_modules/stripe/cjs/apiVersion.js", "exports.ApiVersion = '2023-10-16';\n")
	components, _ = collect_all(project)
	(f,) = scan_apis(project, catalog, components, today=TODAY)
	assert f.version == "2023-10-16" and f.status == API_SUPPORTED


def test_deprecated_endpoint_in_any_language(project, catalog):
	write(project, "legacy/paypal.py", 'URL = "https://api-3t.paypal.com/nvp"  # paypal\n')
	write(project, "legacy/PayPal.java", 'String u = "https://api-3t.sandbox.paypal.com/nvp"; // PayPal\n')
	write(project, "new/paypal.js", "fetch(`${base}/v2/checkout/orders`) // paypal\n")
	found = by_version(scan_apis(project, catalog, today=TODAY))
	nvp = found[("paypal", "NVP")]
	assert nvp.status == API_DEPRECATED and nvp.replacement == "Orders v2"
	assert len(nvp.locations) == 2
	assert found[("paypal", "Orders v2")].status == API_CURRENT


def test_host_only_is_unknown_never_ok(project, catalog):
	write(
		project,
		"dyn.py",
		'BASE = "https://api-m.paypal.com"  # paypal\nrequests.post(BASE + path_from_config)\n',
	)
	(f,) = scan_apis(project, catalog, today=TODAY)
	assert f.status == API_UNKNOWN and f.version is None


def test_context_gates_generic_patterns(project, catalog):
	write(project, "other.py", 'api_version = "2024-01"\n')  # no "shopify" in file
	assert scan_apis(project, catalog, today=TODAY) == []


def test_ignore_marker_tests_and_catalogs_skipped(project, catalog, catalog_doc):
	write(project, "a.py", 'URL = "https://api-3t.paypal.com/nvp"  # paypal integration-watch: ignore\n')
	write(project, "tests/test_pp.py", 'URL = "https://api-3t.paypal.com/nvp"  # paypal\n')
	write(project, "pp.test.js", 'const u = "https://api-3t.paypal.com/nvp" // paypal\n')
	write(project, "my-catalog.json", __import__("json").dumps(catalog_doc, indent=2))
	assert scan_apis(project, catalog, today=TODAY) == []
	assert len(scan_apis(project, catalog, include_tests=True, today=TODAY)) == 1


@pytest.mark.parametrize(
	"version,status",
	[
		("2024-01", API_SUNSET),
		("2025-10", API_SUNSET),
		("2026-01", API_DEPRECATED),  # sunsets 2027-01-01, within 90 days
		("2026-04", API_SUPPORTED),
		("2026-10", API_CURRENT),
		("2027-01", API_SUPPORTED),  # release candidate
	],
)
def test_shopify_quarterly_lifecycle(version, status):
	assert quarterly_status(version, TODAY)[0] == status


def test_shopify_detection(project, catalog):
	write(project, "shopify/constants.py", 'MODULE_NAME = "shopify"\nAPI_VERSION = "2024-01"\n')
	write(project, "shop.js", "// shopify\nfetch(`https://${shop}/admin/api/2026-10/orders.json`)\n")
	found = by_version(scan_apis(project, catalog, today=TODAY))
	assert found[("shopify", "2024-01")].status == API_SUNSET
	assert found[("shopify", "2024-01")].sunset == "2025-01-01"
	assert found[("shopify", "2026-10")].status == API_CURRENT


def test_multiple_roots_prefix_locations_and_share_pin_logic(project, catalog):
	write(project, "app_a/app_a/pay.py", 'import stripe\nstripe.api_version = "2024-06-20"\n')
	write(project, "app_b/app_b/other.py", "print('nothing here')\n")
	findings = scan_apis([project / "app_a", project / "app_b"], catalog, today=TODAY)
	(f,) = findings
	assert f.locations[0].path == "app_a/app_a/pay.py"


def test_line_anchored_patterns_match_mid_file(project, catalog_doc, tmp_path):
	from integration_watch_core.catalog import load

	catalog_doc["providers"][0]["apis"][0]["version_patterns"] = ['^STRIPE_API = "(\\d{4}-\\d{2}-\\d{2})"']
	path = tmp_path / "anchored.json"
	path.write_text(__import__("json").dumps(catalog_doc))
	write(project, "conf.py", '# stripe settings\nSTRIPE_API = "2024-06-20"\n')
	(f,) = scan_apis(project, load([str(path)]), today=TODAY)
	assert f.version == "2024-06-20" and f.locations[0].line == 2
