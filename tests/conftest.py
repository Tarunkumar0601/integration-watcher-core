import json
from pathlib import Path

import pytest

from integration_watch_core.catalog import load

CATALOG = {
	"schema_version": "1.0",
	"providers": [
		{
			"id": "stripe",
			"name": "Stripe",
			"category": "Payments",
			"packages": [
				{"ecosystem": "PyPI", "name": "stripe", "latest": "17.1.0"},
				{"ecosystem": "npm", "name": "stripe", "latest": "23.2.0"},
				{"ecosystem": "npm", "name": "@stripe/stripe-js", "latest": "10.4.0"},
				{
					"ecosystem": "Packagist",
					"name": "stripe/stripe-php",
					"latest": "23.1.0",
					"min_supported": "10.0.0",
				},
				{"ecosystem": "Maven", "name": "com.stripe:stripe-java", "latest": "34.2.0"},
				{"ecosystem": "RubyGems", "name": "stripe", "latest": "21.1.0"},
				{"ecosystem": "NuGet", "name": "Stripe.net", "latest": "53.2.0"},
				{"ecosystem": "Go", "name": "github.com/stripe/stripe-go/v87", "latest": "87.2.0"},
			],
			"apis": [
				{
					"id": "stripe-core",
					"name": "Stripe API",
					"context": "stripe",
					"hosts": ["api.stripe.com"],
					"version_patterns": [
						"(?i)(?:api_version|apiVersion|Stripe-Version)['\"]?\\s*(?:=>|[:=,])\\s*['\"](\\d{4}-\\d{2}-\\d{2}(?:\\.[a-z]+)?)['\"]"
					],
					"sdk_pins": [
						{
							"ecosystem": "PyPI",
							"package": "stripe",
							"file": "stripe/_api_version.py",
							"regex": "CURRENT\\s*=\\s*[\"']([^\"']+)[\"']",
						},
						{
							"ecosystem": "npm",
							"package": "stripe",
							"file": "cjs/apiVersion.js",
							"regex": "ApiVersion\\s*=\\s*[\"']([^\"']+)[\"']",
						},
					],
					"lifecycle": {"type": "latest-only"},
					"latest": "2026-11-18.endive",
				}
			],
		},
		{
			"id": "paypal",
			"name": "PayPal",
			"category": "Payments",
			"packages": [
				{"ecosystem": "PyPI", "name": "paypal-server-sdk", "latest": "2.4.0"},
				{
					"ecosystem": "PyPI",
					"name": "paypalrestsdk",
					"deprecated": True,
					"replacement": "paypal-server-sdk",
				},
			],
			"apis": [
				{
					"id": "paypal-api",
					"name": "PayPal API",
					"context": "paypal",
					"hosts": ["api-m.paypal.com"],
					"endpoints": [
						{
							"regex": "api(?:-3t)?(?:\\.sandbox)?\\.paypal\\.com/nvp",
							"status": "deprecated",
							"version": "NVP",
							"replacement": "Orders v2",
						},
						{"regex": "/v2/checkout/orders", "status": "current", "version": "Orders v2"},
					],
				}
			],
		},
		{
			"id": "shopify",
			"name": "Shopify",
			"category": "E-commerce",
			"packages": [{"ecosystem": "PyPI", "name": "ShopifyAPI", "latest": "12.7.0"}],
			"apis": [
				{
					"id": "shopify-admin",
					"name": "Shopify Admin API",
					"context": "shopify",
					"version_patterns": [
						"/admin/api/(\\d{4}-\\d{2})/",
						"(?i)\\bapi_?version\\b['\"]?\\s*(?:=>|[:=,])\\s*['\"](\\d{4}-\\d{2})['\"]",
					],
					"lifecycle": {"type": "quarterly-dated", "support_months": 12, "warn_days": 90},
				}
			],
		},
	],
}


@pytest.fixture
def catalog_doc():
	return json.loads(json.dumps(CATALOG))


@pytest.fixture
def catalog_file(tmp_path: Path, catalog_doc) -> Path:
	path = tmp_path / "_catalog" / "catalog.json"
	path.parent.mkdir()
	path.write_text(json.dumps(catalog_doc))
	return path


@pytest.fixture
def catalog(catalog_file):
	return load([str(catalog_file)])


@pytest.fixture
def project(tmp_path: Path) -> Path:
	root = tmp_path / "project"
	root.mkdir()
	return root


def write(root: Path, rel: str, text: str) -> Path:
	path = root / rel
	path.parent.mkdir(parents=True, exist_ok=True)
	path.write_text(text)
	return path


def make_venv(root: Path, packages: dict[str, str], name: str = ".venv") -> Path:
	env = root / name
	site = env / "lib" / "python3.12" / "site-packages"
	site.mkdir(parents=True)
	(env / "pyvenv.cfg").write_text("home = /usr/bin\n")
	for pkg, version in packages.items():
		info = site / f"{pkg}-{version}.dist-info"
		info.mkdir()
		(info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {pkg}\nVersion: {version}\n\nbody\n")
	return site
