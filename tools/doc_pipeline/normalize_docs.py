"""Normalize the versioned BDL export. Keep legacy snapshots outside active blocks."""

import argparse
import hashlib
import json
import re
from bisect import bisect_right
from collections import Counter, defaultdict
from pathlib import Path
from html.parser import HTMLParser

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / "build/knowledge_norm"
REPORT = ROOT / "evaluation/reports/knowledge/export_knowledge_inventory.json"


def clean(text):
    return " ".join(text.split())


def table_markdown(rows):
    def render(row):
        return "| " + " | ".join(cell.replace("|", "&#124;") for cell in row) + " |"

    return "\n".join(
        [render(rows[0]), render(["---"] * len(rows[0])), *map(render, rows[1:])]
    )


def tables(page, lines):
    """Recover HTML-export tables from the per-cell bottom rules in this PDF.

    The renderer draws each cell bottom, including empty cells, but no vertical
    lines. Use each cell's x interval, preserving wrapped text and empty fields.
    """
    edges = defaultdict(set)
    for drawing in page.get_drawings():
        box = drawing["rect"]
        if 0 < box.height <= 0.7 and box.width > 5:
            edges[round(box.y1, 1)].add((round(box.x0, 1), round(box.x1, 1)))
    last = 0
    for y, segments in sorted(edges.items()):
        spans = sorted(segments)
        if abs(spans[0][0] - 45) > 1 or abs(spans[-1][1] - 550) > 1:
            continue
        starts = [a for a, b in spans]
        selected = []
        for line in lines:
            if last < line["mid"] < y and not line.get("table"):
                if (
                    line["size"] >= 7
                    or line["x"] < starts[0] + 2
                    or (
                        line["size"] >= 6
                        and (len(starts) != 2 or abs(starts[1] - 216.5) > 1)
                    )
                ):
                    selected.clear()
                elif line["x"] < spans[-1][1]:
                    selected.append(line)
        last = y
        if not selected:
            continue
        row = [[] for _ in starts]
        for line in selected:
            line["table"] = True
            idx = bisect_right(starts, line["x"]) - 1
            row[idx].append(line["text"])
        yield dict(
            top=selected[0]["top"],
            bottom=y,
            kind="table",
            rows=[[clean(" ".join(c)) for c in row]],
        )


def page_parts(page):
    lines = []
    for block in page.get_text("dict", flags=0)["blocks"]:
        for line in block["lines"]:
            x, top, _, bottom = line["bbox"]
            text = (
                "".join(s["text"] for s in line["spans"])
                .replace("\u00a0", " ")
                .rstrip()
            )
            if (
                not text
                or top > 809
                or clean(text) in ("BDLv1-mini 技术手册", "返回目录 ↑")
            ):
                continue
            span = line["spans"][0]
            lines.append(
                dict(
                    top=top,
                    bottom=bottom,
                    mid=(top + bottom) / 2,
                    x=x,
                    text=text,
                    size=round(span["size"], 1),
                    font=span["font"],
                )
            )
    lines.sort(key=lambda line: (line["top"], line["x"]))
    parts = list(tables(page, lines))
    for line in lines:
        if line.get("table"):
            continue
        if line["size"] >= 7 and line["x"] < 54 and "Bold" in line["font"]:
            line["kind"] = "heading"
        elif (line["font"] == "Consolas" and abs(line["x"] - 52.7) < 1) or line[
            "text"
        ].startswith(".insn "):
            line["kind"] = "code"
        else:
            line["kind"] = "paragraph"
        parts.append(line)
    merged = []
    for part in sorted(parts, key=lambda part: part["top"]):
        prev = merged[-1] if merged else None
        if prev and part["kind"] == prev["kind"]:
            gap = part["top"] - prev["bottom"]
            if (
                part["kind"] == "table"
                and gap < 8
                and len(prev["rows"][0]) == len(part["rows"][0])
            ):
                prev["rows"].extend(part["rows"])
            elif part["kind"] == "code" and gap < 14:
                prev["text"] += "\n" + part["text"]
            elif (
                part["kind"] == "paragraph"
                and 0 <= gap < 3
                and abs(part["x"] - prev["x"]) < 2
            ):
                prev["text"] += " " + part["text"]
            else:
                merged.append(part)
                continue
            prev["bottom"] = part["bottom"]
        else:
            merged.append(part)
    for part in merged:
        if part["kind"] == "table" and len(part["rows"]) == 1:
            part.update(kind="paragraph", text=" ".join(part.pop("rows")[0]))
    return merged


def collect_pdf(doc, source):
    outline = {(page, clean(label)): level for level, label, page in doc.get_toc()}
    headings, local, blocks = [], {}, []
    for page in doc:
        number = page.number + 1
        for item in page_parts(page):
            kind = item["kind"]
            if kind == "heading":
                title = clean(item["text"])
                level = outline.get((number, title))
                if level:
                    headings = headings[: level - 1] + [title]
                    local.clear()
                else:
                    depth = {14.7: 1, 10.0: 2, 8.0: 3}.get(item["size"], 4)
                    local = {k: v for k, v in local.items() if k < depth}
                    local[depth] = title
            heading = " > ".join([*headings, *local.values()]) or "封面"
            if kind == "table":
                text = table_markdown(item["rows"])
            elif kind == "code":
                text = "```\n" + item["text"] + "\n```"
            else:
                text = clean(item["text"])
            if (
                blocks
                and blocks[-1]["end_page"] == number - 1
                and heading == blocks[-1]["heading"]
            ):
                prev = blocks[-1]
                if kind == prev["kind"] == "table":
                    # Repeated column headers are removed once. Headerless
                    # key/value panels keep their first data row on every page.
                    before, after = prev["text"].splitlines(), text.splitlines()
                    if before[0] == after[0] or (
                        before[1] == after[1] and after[1].count("---") <= 2
                    ):
                        if before[0] != after[0]:
                            prev["text"] += "\n" + after[0]
                        prev["text"] += "\n" + "\n".join(after[2:])
                        prev["end_page"] = number
                        continue
                if kind == prev["kind"] == "code":
                    prev["text"] = prev["text"][:-3] + text[4:]
                    prev["end_page"] = number
                    continue
            blocks.append(
                dict(
                    source_file=source,
                    page=number,
                    end_page=number,
                    heading=heading,
                    kind=kind,
                    text=text,
                )
            )
    for block in blocks:
        span = str(block["page"])
        if block["end_page"] > block["page"]:
            span += "-" + str(block["end_page"])
        block["source_ref"] = source + "#p" + span
    return blocks


class ArchiveHTML(HTMLParser):
    """Static legacy exports only. No script execution or outbound requests."""

    def __init__(self):
        super().__init__()
        self.outline = []
        self.parts = []
        self.suppress = None
        self.buf = []
        self.tag = None
        self.rows = []
        self.line = 1

    def handle_starttag(self, tag, attrs):
        if self.suppress:
            return
        if tag in ("script", "style", "svg", "head", "template"):
            self.suppress = tag
        elif tag == "table":
            self.rows = []
            self.table_line = self.getpos()[0]
        elif tag == "tr":
            self.rows.append([])
        elif tag == "br":
            self.buf.append("\n")
        elif tag in ("p", "pre", "th", "td", "li") or re.fullmatch("h[1-6]", tag):
            self.line = self.getpos()[0]
            self.buf = []
            self.tag = tag

    def handle_data(self, text):
        if self.tag and not self.suppress:
            self.buf.append(text)

    def handle_endtag(self, tag):
        if self.suppress:
            if self.suppress == tag:
                self.suppress = None
            return
        if tag == "table" and self.rows:
            width = max(map(len, self.rows))
            if width:
                rows = [row + [""] * (width - len(row)) for row in self.rows]
                self.parts.append((self.table_line, table_markdown(rows)))
            self.rows = []
        if tag != self.tag:
            return
        self.tag = None
        value = "".join(self.buf)
        text = clean(value)
        if tag in ("td", "th") and self.rows:
            self.rows[-1].append(text)
        elif text:
            if tag == "pre":
                text = "```\n" + value.strip("\n") + "\n```"
            elif tag.startswith("h"):
                level = int(tag[1])
                self.outline.append(dict(line=self.line, level=level, title=text))
                text = "#" * level + " " + text
            self.parts.append((self.line, text))


def archive_text(path, entry):
    source = path.read_text(encoding="utf-8-sig")
    if entry["format"] == "html":
        parser = ArchiveHTML()
        parser.feed(source)
        parser.close()
        entry["outline"] = parser.outline
        return "\n\n".join(
            f"<!-- {entry['path']}#L{line} -->\n{text}" for line, text in parser.parts
        )
    if entry["format"] == "json":
        # Metadata may contain internal links. Never copy these to the inventory.
        json.loads(source)
        source = "```json\n" + source + "\n```"
    return f"<!-- {entry['path']}#L1 -->\n{source}"


def pdf_entry(path, entry):
    import pymupdf

    with pymupdf.open(path) as doc:
        entry.update(
            pages=len(doc),
            outline=[
                dict(level=level, title=clean(title), page=page)
                for level, title, page in doc.get_toc()
            ],
        )
        blocks = collect_pdf(doc, entry["path"])
    title_keys = {(b["page"], b["text"]) for b in blocks if b["kind"] == "heading"}
    if any((r["page"], r["title"]) not in title_keys for r in entry["outline"]):
        raise ValueError(f"missing PDF bookmark in {entry['path']}")
    entry.update(
        blocks=dict(Counter(b["kind"] for b in blocks)),
        joined_tables=sum(
            b["kind"] == "table" and b["end_page"] > b["page"] for b in blocks
        ),
    )
    return blocks


def markdown(block):
    text = block["text"]
    if block["kind"] == "heading":
        text = "#" * min(6, block["heading"].count(" > ") + 1) + " " + text
    return f"<!-- {block['source_ref']} · {block['heading']} -->\n{text}"


def normalize(source, cache, report):
    paths = sorted(p for p in source.rglob("*") if p.is_file())
    if not paths:
        raise ValueError(f"No export files in {source}")
    cache.mkdir(exist_ok=True, parents=True)
    files, active = [], []
    for path in paths:
        relative = path.relative_to(source).as_posix()
        fmt = (
            "zone.identifier"
            if path.name.endswith(":Zone.Identifier")
            else path.suffix.lower().lstrip(".")
        )
        entry = dict(
            path=relative,
            format=fmt,
            bytes=path.stat().st_size,
            sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
            pages=None,
            outline=[],
            status="skipped",
            destination="skip",
        )
        files.append(entry)
        if fmt == "zone.identifier":
            entry["reason"] = "Windows download metadata"
        elif fmt == "pdf" and relative.startswith("new/"):
            blocks = pdf_entry(path, entry)
            active.extend(blocks)
            entry.update(
                status="normalized",
                destination="cmodel",
                reason="Current manual. Card-level routing and conflicts are decided against local target manifests.",
            )
        elif relative.startswith("old/") and fmt in ("txt", "json", "html", "md"):
            output = cache / (relative + ".md")
            output.parent.mkdir(exist_ok=True, parents=True)
            output.write_text(archive_text(path, entry), encoding="utf-8")
            entry.update(
                status="archived",
                destination="archive_unimplemented",
                reason="Superseded export or its metadata, excluded from active blocks.",
            )
        elif fmt == "zip":
            entry["reason"] = (
                "Legacy archive. Expanded snapshot is inventoried separately. No extraction."
            )
        elif fmt == "mhtml":
            entry["reason"] = (
                "Legacy browser snapshot. Normalized sibling index.html instead."
            )
        elif "assets" in path.relative_to(source).parts:
            entry["reason"] = "Legacy presentation asset, excluded from technical text."
        else:
            entry["reason"] = (
                "Unsupported format or unversioned source. Requires review."
            )
    (cache / "blocks.jsonl").write_text(
        "".join(json.dumps(b, ensure_ascii=False) + "\n" for b in active),
        encoding="utf-8",
    )
    (cache / "manual.md").write_text(
        "\n\n".join(map(markdown, active)) + "\n", encoding="utf-8"
    )
    inventory = dict(
        count=len(files),
        total_bytes=sum(f["bytes"] for f in files),
        formats=dict(Counter(f["format"] for f in files)),
        statuses=dict(Counter(f["status"] for f in files)),
        files=files,
    )
    report.parent.mkdir(exist_ok=True, parents=True)
    report.write_text(
        json.dumps(inventory, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return inventory


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT.parent / "export_knowledge")
    parser.add_argument("--cache", type=Path, default=CACHE)
    parser.add_argument("--report", type=Path, default=REPORT)
    args = parser.parse_args()
    res = normalize(args.source, args.cache, args.report)
    print({k: v for k, v in res.items() if k != "files"})
