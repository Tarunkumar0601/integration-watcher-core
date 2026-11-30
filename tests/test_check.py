import pytest

from integration_watch_core.catalog import CatalogError, load, normalize_name, validate
from integration_watch_core.check import check_sdks
from integration_watch_core.models import (
	GO,
	NPM,
	PACKAGIST,
	PYPI,
	SDK_MAJOR_BEHIND,
	SDK_MINOR_BEHIND,
	SDK_UNKNOWN,
	SDK_UNSUPPORTED,
	SDK_UP_TO_DATE,
	Component,
)


def status_of(catalog, eco, name, version):
	findings = check_sdks([Component(eco, name, version, "f")], catalog)
	return findings[0].status if findings else None


def test_statuses(catalog):
	assert status_of(catalog, PYPI, "stripe", "17.1.0") == SDK_UP_TO_DATE
	assert status_of(catalog, PYPI, "stripe", "17.0.2") == SDK_MINOR_BEHIND
	assert status_of(catalog, PYPI, "stripe", "10.12.1") == SDK_MAJOR_BEHIND
	assert status_of(catalog, PACKAGIST, "stripe/stripe-php", "9.9.0") == SDK_UNSUPPORTED
	assert status_of(catalog, PYPI, "paypalrestsdk", "1.13.3") == SDK_UNSUPPORTED
	assert status_of(catalog, NPM, "stripe", "weird") == SDK_UNKNOWN
	assert status_of(catalog, GO, "github.com/stripe/stripe-go/v76", "76.25.0") == SDK_MAJOR_BEHIND


def test_non_provider_packages_ignored(catalog):
	comps = [Component(PYPI, "django", "5.0", "f"), Component(NPM, "react", "18.0.0", "f")]
	assert check_sdks(comps, catalog) == []


def test_name_normalisation(catalog):
	assert status_of(catalog, PYPI, "Stripe", "17.1.0") == SDK_UP_TO_DATE
	assert status_of(catalog, PYPI, "shopifyapi", "12.7.0") == SDK_UP_TO_DATE
	assert normalize_name(PYPI, "gocardless_pro") == normalize_name(PYPI, "GoCardless-Pro")


def test_duplicates_reported_once(catalog):
	comps = [
		Component(PYPI, "stripe", "10.0.0", "env"),
		Component(PYPI, "stripe", "10.0.0", "requirements.txt"),
	]
	assert len(check_sdks(comps, catalog)) == 1


def test_validation_errors(catalog_doc):
	bad = dict(catalog_doc, schema_version="2.0")
	with pytest.raises(CatalogError, match="schema_version"):
		validate(bad)
	catalog_doc["providers"][0]["apis"][0]["version_patterns"] = ["no-group"]
	with pytest.raises(CatalogError, match="capture group"):
		validate(catalog_doc)


def test_later_catalog_overrides(tmp_path, catalog_file, catalog_doc):
	override = {"schema_version": "1.0", "providers": [dict(catalog_doc["providers"][0], name="Stripe Inc")]}
	path = tmp_path / "override.json"
	path.write_text(__import__("json").dumps(override))
	merged = load([str(catalog_file), str(path)])
	assert {p["name"] for p in merged.providers} == {"Stripe Inc", "PayPal", "Shopify"}


def test_missing_catalog_is_catalog_error(tmp_path):
	with pytest.raises(CatalogError):
		load([str(tmp_path / "missing.json")])
