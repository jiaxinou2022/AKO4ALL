"""Source-level and layout checks for the BDL normalization stage."""

import json
from types import SimpleNamespace

from tools.doc_pipeline import normalize_docs as docs


def test_inventory_and_archival_isolation(tmp_path):
    source = tmp_path / "export"
    old = source / "old"
    old.mkdir(parents=True)
    files = {
        "index.html": (
            "<h1>Archived</h1><script>ignored()</script>\n"
            "<table><tr><th>A</th><th>B</th></tr>\n"
            "<tr><td>one|two</td><td>3</td></tr></table>"
        ),
        "metadata.json": '{"name":"archive"}',
        "README.txt": "Read only",
        "page.mhtml": "archived snapshot",
        "snapshot.zip": "no unpacking",
        "index.html:Zone.Identifier": "",
    }
    for name, data in files.items():
        (old / name).write_text(data)
    cache, report = tmp_path / "norm", tmp_path / "inventory.json"
    inventory = docs.normalize(source, cache, report)
    assert inventory == json.loads(report.read_text())
    assert inventory["count"] == len(files)
    assert inventory["statuses"] == {"archived": 3, "skipped": 3}
    assert all(e["reason"] and e["destination"] for e in inventory["files"])
    assert {p.name: p.read_text() for p in old.iterdir()} == files
    assert not (cache / "blocks.jsonl").read_text()
    article = (cache / "old/index.html.md").read_text()
    assert "ignored()" not in article and "old/index.html#L2" in article
    assert "| one&#124;two | 3 |" in article


def test_bookmarks_and_spanning_table(monkeypatch):
    class Manual(list):
        def get_toc(self):
            return [[1, "4 指令", 1], [2, "4.3 Ztt", 1]]

    def parts(page):
        header = ["Op", "Type"]
        table = dict(
            kind="table", rows=[header, ["a" if not page.number else "b", "i32"]]
        )
        if page.number:
            return [table, dict(kind="code", text="return")]
        return [
            dict(kind="heading", text="4 指令"),
            dict(kind="heading", text="4.3 Ztt"),
            dict(kind="heading", text="1.1 数据", size=10),
            table,
        ]

    monkeypatch.setattr(docs, "page_parts", parts)
    doc = Manual(SimpleNamespace(number=n) for n in range(2))
    blocks = docs.collect_pdf(doc, "new/manual.pdf")
    table, code = blocks[-2:]
    assert table["heading"] == "4 指令 > 4.3 Ztt > 1.1 数据"
    assert table["source_ref"] == "new/manual.pdf#p1-2"
    assert table["text"].splitlines() == [
        "| Op | Type |",
        "| --- | --- |",
        "| a | i32 |",
        "| b | i32 |",
    ]
    assert code["source_ref"] == "new/manual.pdf#p2"
    assert code["text"] == "```\nreturn\n```"
