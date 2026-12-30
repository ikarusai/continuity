import base64
import hashlib
import json
import re

from conftest import cli

from continuity.dashboard import render


def test_snapshot_is_standalone_and_csp_restricts_untrusted_content(project):
    project.record("item", "task", "</script><img src=x onerror=alert(1)><script>bad()</script>")
    project.record("hidden", "constraint", "password=hiddeninput")
    output = render(project, task="Review")
    assert "onerror=alert(1)>" not in output
    assert "hiddeninput" not in output
    assert "default-src 'none'" in output and "connect-src 'none'" in output
    assert "innerHTML" not in output
    assert "<script src" not in output and "<link " not in output
    for tag in ("style", "script"):
        value = re.search(rf"<{tag}>(.*?)</{tag}>", output, re.S)[1]
        checksum = base64.b64encode(hashlib.sha256(value.encode()).digest()).decode()
        assert f"sha256-{checksum}" in output
    data = json.loads(re.search(r'id="payload">(.*?)</script>', output, re.S)[1])
    assert data["view"] == project.status()
    assert data["bundle"] == project.bundle("Review").text


def test_dashboard_export_is_exclusive(repo, project, tmp_path):
    output = tmp_path / "report.html"
    cli(repo, "dashboard", "-o", str(output))
    assert output.read_text(encoding="utf-8").startswith("<!doctype html>")
    cli(repo, "dashboard", "-o", str(output), expected=2)
    assert "file:" in cli(repo, "dashboard").stdout
