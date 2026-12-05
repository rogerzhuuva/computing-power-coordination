import re

from conftest import ROOT


def test_every_error_code_is_documented():
    used = set()
    for path in (ROOT / "src" / "cpc").glob("*.py"):
        used |= set(re.findall(r'"([LSRH]\d{3})"', path.read_text(encoding="utf-8")))
    doc = (ROOT / "docs" / "errors.md").read_text(encoding="utf-8")
    documented = set(re.findall(r'<a id="[lsrh]\d{3}"></a>([LSRH]\d{3})', doc))
    assert used and used == documented


def test_fields_reference_matches_schema():
    from cpc.docgen import fields_doc
    from cpc.loader import read_yaml
    schema, _ = read_yaml(ROOT / "schema" / "records.yaml", "schema/records.yaml")
    assert (ROOT / "docs" / "fields.md").read_text(encoding="utf-8") == fields_doc(schema), "运行 python -m cpc docs 重新生成"


def test_examples_validate(ws):
    """docs/examples 里的示例放进一个资料库后能通过校验，每类记录至少一份。"""
    import shutil
    from conftest import DIRS
    data = ws.root / "data"
    for folder in DIRS.values():
        shutil.rmtree(data / folder)
        (data / folder).mkdir()
    seen = set()
    for path in sorted((ROOT / "docs" / "examples").glob("*.yaml")):
        prefix = path.stem.split("-")[0]
        seen.add(prefix)
        shutil.copy(path, data / DIRS[prefix] / path.name)
    assert seen == set(DIRS)
    assert ws.issues() == []
