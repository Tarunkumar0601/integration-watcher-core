import json

from conftest import make_venv, write

from integration_watch_core.collectors import collect_all, composer, go, maven, npm, nuget, pypi, rubygems


def names(components):
	return {(c.name, c.version) for c in components}


def test_pypi_venv_requirements_and_locks(project):
	make_venv(project, {"stripe": "10.12.1", "Django": "5.0"})
	write(
		project,
		"requirements.txt",
		"stripe==9.0.0 ; python_version>'3'\nrequests>=2\n-e .\nShopifyAPI[extra]==12.7.0\n",
	)
	write(project, "svc/uv.lock", '[[package]]\nname = "paypal-server-sdk"\nversion = "2.4.0"\n')
	write(project, "svc2/poetry.lock", '[[package]]\nname = "braintree"\nversion = "4.20.0"\n')
	write(project, "svc3/Pipfile.lock", json.dumps({"default": {"razorpay": {"version": "==2.0.1"}}}))
	found, warnings = pypi.collect(project)
	assert not warnings
	assert {
		("stripe", "10.12.1"),
		("Django", "5.0"),
		("stripe", "9.0.0"),
		("ShopifyAPI", "12.7.0"),
		("paypal-server-sdk", "2.4.0"),
		("braintree", "4.20.0"),
		("razorpay", "2.0.1"),
	} <= names(found)
	env_stripe = next(c for c in found if c.name == "stripe" and c.version == "10.12.1")
	assert env_stripe.install_path.endswith("site-packages")


def test_pypi_lib64_symlink_not_double_counted(project):
	site = make_venv(project, {"stripe": "10.12.1"})
	(project / ".venv" / "lib64").symlink_to(site.parent.parent)
	found, _ = pypi.collect(project)
	assert [c.name for c in found].count("stripe") == 1


def test_npm_package_lock_v3_and_v1(project):
	write(
		project,
		"web/package-lock.json",
		json.dumps(
			{
				"lockfileVersion": 3,
				"packages": {
					"": {"name": "web"},
					"node_modules/stripe": {"version": "14.0.0"},
					"node_modules/a/node_modules/@stripe/stripe-js": {"version": "3.0.0"},
				},
			}
		),
	)
	write(
		project,
		"old/package-lock.json",
		json.dumps(
			{
				"lockfileVersion": 1,
				"dependencies": {
					"stripe": {"version": "8.0.0", "dependencies": {"qs": {"version": "6.0.0"}}}
				},
			}
		),
	)
	found, _ = npm.collect(project)
	assert {
		("stripe", "14.0.0"),
		("@stripe/stripe-js", "3.0.0"),
		("stripe", "8.0.0"),
		("qs", "6.0.0"),
	} <= names(found)


def test_npm_pnpm_v6_v9(project):
	write(
		project,
		"a/pnpm-lock.yaml",
		"lockfileVersion: '6.0'\npackages:\n  /stripe@14.1.0:\n    resolution: {}\n  /@stripe/stripe-js@3.1.0(react@18.0.0):\n    resolution: {}\n",
	)
	write(
		project,
		"b/pnpm-lock.yaml",
		"lockfileVersion: '9.0'\npackages:\n  stripe@15.0.0:\n    resolution: {}\n",
	)
	found, _ = npm.collect(project)
	assert {("stripe", "14.1.0"), ("@stripe/stripe-js", "3.1.0"), ("stripe", "15.0.0")} <= names(found)


def test_npm_yarn_v1_and_berry(project):
	write(
		project,
		"v1/yarn.lock",
		'# yarn lockfile v1\n\n"@stripe/stripe-js@^2.0.0", "@stripe/stripe-js@^2.1.0":\n  version "2.4.0"\n  resolved "x"\n\nstripe@^12:\n  version "12.18.0"\n',
	)
	write(
		project,
		"berry/yarn.lock",
		'__metadata:\n  version: 6\n\n"stripe@npm:^13.0.0":\n  version: 13.11.0\n  resolution: "stripe@npm:13.11.0"\n',
	)
	found, _ = npm.collect(project)
	assert {("@stripe/stripe-js", "2.4.0"), ("stripe", "12.18.0"), ("stripe", "13.11.0")} <= names(found)


def test_composer(project):
	write(
		project,
		"composer.lock",
		json.dumps(
			{
				"packages": [{"name": "stripe/stripe-php", "version": "v13.0.0"}],
				"packages-dev": [{"name": "phpunit/phpunit", "version": "10.0.0"}],
			}
		),
	)
	found, _ = composer.collect(project)
	assert {("stripe/stripe-php", "13.0.0"), ("phpunit/phpunit", "10.0.0")} == names(found)


def test_maven_pom_gradle(project):
	write(
		project,
		"api/pom.xml",
		"""<project xmlns="http://maven.apache.org/POM/4.0.0"><properties><stripe.version>24.0.0</stripe.version></properties>
		<dependencies><dependency><groupId>com.stripe</groupId><artifactId>stripe-java</artifactId><version>${stripe.version}</version></dependency>
		<dependency><groupId>x</groupId><artifactId>managed</artifactId></dependency></dependencies></project>""",
	)
	write(project, "app/gradle.lockfile", "com.razorpay:razorpay-java:1.4.3=runtimeClasspath\nempty=\n")
	write(
		project,
		"app/build.gradle.kts",
		'dependencies { implementation("com.braintreepayments.gateway:braintree-java:3.20.0") }\n',
	)
	found, _ = maven.collect(project)
	assert {
		("com.stripe:stripe-java", "24.0.0"),
		("com.razorpay:razorpay-java", "1.4.3"),
		("com.braintreepayments.gateway:braintree-java", "3.20.0"),
	} == names(found)


def test_rubygems(project):
	write(
		project,
		"Gemfile.lock",
		"GEM\n  remote: https://rubygems.org/\n  specs:\n    stripe (10.1.0)\n      faraday (>= 1)\n    nokogiri (1.16.0-x86_64-linux)\n\nPLATFORMS\n  ruby\n",
	)
	found, _ = rubygems.collect(project)
	assert {("stripe", "10.1.0"), ("nokogiri", "1.16.0")} == names(found)


def test_nuget(project):
	write(
		project,
		"src/packages.lock.json",
		json.dumps({"dependencies": {"net8.0": {"Stripe.net": {"resolved": "43.0.0"}}}}),
	)
	write(
		project,
		"src/App.csproj",
		'<Project><ItemGroup><PackageReference Include="Braintree" Version="5.20.0" />'
		'<PackageReference Include="X"><Version>1.0.0</Version></PackageReference>'
		'<PackageReference Include="Y" Version="$(YVer)" /></ItemGroup></Project>',
	)
	found, _ = nuget.collect(project)
	assert {("Stripe.net", "43.0.0"), ("Braintree", "5.20.0"), ("X", "1.0.0")} == names(found)


def test_go(project):
	write(
		project,
		"go.mod",
		"module example.com/app\n\ngo 1.22\n\nrequire github.com/razorpay/razorpay-go v1.3.0\n\nrequire (\n\tgithub.com/stripe/stripe-go/v76 v76.25.0\n\tgolang.org/x/net v0.20.0 // indirect\n)\n",
	)
	found, _ = go.collect(project)
	assert {
		("github.com/razorpay/razorpay-go", "1.3.0"),
		("github.com/stripe/stripe-go/v76", "76.25.0"),
		("golang.org/x/net", "0.20.0"),
	} == names(found)


def test_broken_files_become_warnings(project):
	write(project, "package-lock.json", "{not json")
	write(project, "composer.lock", "{nope")
	_, warnings = collect_all(project)
	assert len(warnings) == 2


def test_node_modules_and_vendor_skipped(project):
	write(
		project,
		"node_modules/x/package-lock.json",
		json.dumps({"packages": {"node_modules/stripe": {"version": "1.0.0"}}}),
	)
	write(
		project,
		"vendor/y/composer.lock",
		json.dumps({"packages": [{"name": "stripe/stripe-php", "version": "1.0.0"}]}),
	)
	found, _ = collect_all(project)
	assert found == []
