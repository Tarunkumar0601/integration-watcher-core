# integration-watch

Checks whether the **provider integrations** in a project are up to date, in any
framework:

- **SDK versions**: e.g. `stripe 10.12.1` when the latest is `17.1.0`, or a deprecated SDK
  like `paypalrestsdk`.
- **API versions and endpoints in use**: e.g. Shopify Admin API `2024-01` (sunset), PayPal
  NVP Express Checkout (deprecated), or Stripe API `2024-06-20` pinned by the SDK. Each finding
  points to the exact `file:line`.

It only reports providers listed in the catalog (Stripe, Razorpay, Braintree, GoCardless,
PayPal, Paytm, Paymob, M-Pesa, Shopify, Amazon SP-API, WooCommerce, …). General
dependencies such as Django or React are ignored on purpose.

## Supported stacks

| Frameworks | Ecosystem | Reads |
|---|---|---|
| Django, Flask, FastAPI, Frappe | PyPI | virtualenv metadata, `requirements*.txt`, `uv.lock`, `poetry.lock`, `Pipfile.lock` |
| MERN, MEAN, Next, Nest, Vue | npm | `package-lock.json`, `pnpm-lock.yaml`, `yarn.lock` (v1 and berry) |
| Laravel, Symfony, WordPress | Packagist | `composer.lock` |
| Spring, Java, Kotlin | Maven | `gradle.lockfile`, `pom.xml`, `build.gradle(.kts)` |
| Rails | RubyGems | `Gemfile.lock` |
| ASP.NET | NuGet | `packages.lock.json`, `*.csproj`, `Directory.Packages.props`, `packages.config` |
| Go | Go | `go.mod` |

API usage is found by a plain-text scan of source and config files (`.py .js .ts .php .java
.kt .rb .cs .go .json .yaml …`), so it works the same way in every language.

## Usage

```bash
pip install integration-watch-core      # or: pip install git+https://github.com/Tarunkumar0601/integration-watcher-core

integration-watch scan --path .                       # table
integration-watch scan --path . --only-issues         # hide OK rows
integration-watch scan --format json|markdown|sarif --output report.sarif
integration-watch scan --fail-on major                # exit 1 for CI
integration-watch scan --catalog ./my-catalog.json --catalog https://…/catalog.json
integration-watch catalog list
```

`--fail-on` takes one of `none`, `unknown`, `minor`, `major` / `deprecated` or
`unsupported` / `sunset`.

To silence a line, put the comment `integration-watch: ignore` on that line. Test files
are skipped unless you pass `--include-tests`.

### GitHub Action (any stack)

```yaml
permissions:
  contents: read
  pull-requests: write      # for the PR comment
  security-events: write    # only if sarif: true
steps:
  - uses: actions/checkout@v4
  - uses: Tarunkumar0601/integration-watcher-core@v0
    with:
      fail-on: sunset
      sarif: "true"
```

### Python API (framework adapters)

```python
from integration_watch_core.catalog import load
from integration_watch_core.scan import scan

result = scan(Path("."), load(["https://…/catalog.json"]))
for finding in result.findings:
    print(finding.to_dict())
```

The Frappe adapter (`integration_watch` app) is built on this API.

## How statuses are decided

| Kind | Status | Meaning |
|---|---|---|
| SDK | Unsupported | The SDK is deprecated, or older than the catalog's `min_supported` |
| SDK | Major behind / Minor behind / Up to date | Compared with the registry `latest` |
| API | Sunset | The provider no longer serves this version or endpoint |
| API | Deprecated | Marked deprecated, or within 90 days of its sunset date |
| API | Supported / Current | Still works / is the newest version |
| any | Unknown | Found, but the version couldn't be determined. **Unknown is never reported as OK.** |

Limitation: a static scan can't see URLs or versions built at runtime, such as values from
environment variables. Those show up as Unknown or not at all.

## Catalog

The catalog lives at [Tarunkumar0601/integration-advisories](https://github.com/Tarunkumar0601/integration-advisories).
It is refreshed daily from the package registries and the provider docs.
