import re

from conftest import ROOT


def test_every_error_code_is_documented():
    used = set()
    for path in (ROOT / "src" / "cpc").glob("*.py"):
        used |= set(re.findall(r'"([LSRH]\d{3})"', path.read_text(encoding="utf-8")))
    doc = (ROOT / "docs" / "errors.md").read_text(encoding="utf-8")
    documented = set(re.findall(r'<a id="[lsrh]\d{3}"></a>([LSRH]\d{3})', doc))
    assert used and used == documented
