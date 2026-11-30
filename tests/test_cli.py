import json

from conftest import make_venv, write

from integration_watch_core.cli import main


def setup_project(project):
	make_venv(project, {"stripe": "10.12.1", "requests": "2.0.0"})
	write(project, "pay.py", 'import paypal\nURL = "https://api-3t.paypal.com/nvp"\n')


def run(capsys, *argv):
	code = main(list(argv))
	return code, capsys.readouterr()


def test_table_and_exit_codes(project, catalog_file, capsys):
	setup_project(project)
	code, out = run(capsys, "scan", "--path", str(project), "--catalog", str(catalog_file))
	assert code == 0
	assert "Major behind" in out.out and "Deprecated" in out.out and "requests" not in out.out
	code, _ = run(
		capsys, "scan", "--path", str(project), "--catalog", str(catalog_file), "--fail-on", "major"
	)
	assert code == 1
	code, _ = run(
		capsys, "scan", "--path", str(project), "--catalog", str(catalog_file), "--fail-on", "unsupported"
	)
	assert code == 0


def test_json_format_and_checks_filter(project, catalog_file, capsys):
	setup_project(project)
	code, out = run(
		capsys,
		"scan",
		"--path",
		str(project),
		"--catalog",
		str(catalog_file),
		"--format",
		"json",
		"--checks",
		"sdk",
	)
	data = json.loads(out.out)
	assert code == 0
	assert {f["kind"] for f in data["findings"]} == {"sdk"}
	assert data["findings"][0]["package"] == "stripe"


def test_sarif_has_locations(project, catalog_file, capsys, tmp_path):
	setup_project(project)
	out_file = tmp_path / "r.sarif"
	run(
		capsys,
		"scan",
		"--path",
		str(project),
		"--catalog",
		str(catalog_file),
		"--format",
		"sarif",
		"--output",
		str(out_file),
	)
	sarif = json.loads(out_file.read_text())
	results = sarif["runs"][0]["results"]
	api = next(r for r in results if r["ruleId"].startswith("api/"))
	assert api["locations"][0]["physicalLocation"]["region"]["startLine"] == 2
	assert {r["level"] for r in results} <= {"error", "warning", "note"}


def test_markdown_lists_only_issues(project, catalog_file, capsys):
	setup_project(project)
	_, out = run(
		capsys, "scan", "--path", str(project), "--catalog", str(catalog_file), "--format", "markdown"
	)
	assert out.out.startswith("## Integration Watch") and "| Deprecated |" in out.out


def test_catalog_env_var_and_errors(project, catalog_file, capsys, monkeypatch):
	monkeypatch.setenv("INTEGRATION_WATCH_CATALOG", str(catalog_file))
	code, out = run(capsys, "catalog", "list")
	assert code == 0 and "Stripe (stripe)" in out.out and "[deprecated]" in out.out
	code, out = run(capsys, "scan", "--path", str(project), "--catalog", str(project / "missing.json"))
	assert code == 2 and "catalog error" in out.err
	code, out = run(capsys, "scan", "--path", str(project / "nope"))
	assert code == 2
