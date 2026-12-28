"""Incremental, target-constrained SQLite FTS5 retrieval. python -m core.knowledge.index_store"""

import argparse
from contextlib import closing
import difflib
from functools import lru_cache
import json
from pathlib import Path
import re
import sqlite3
from typing import Callable, Optional

import yaml

from core.knowledge.context import (
    BACKGROUND,
    NOTICE,
    TaskRetrievalContext,
    metadata,
    vector_op,
)
from core.knowledge.schema import Card, OpEntry, KINDS, SCOPES
from core.target_loader import ROOT, TARGETS
from tools.doc_pipeline.lint_cards import isolation_errors

HERE = Path(__file__).resolve().parent
DB = ROOT / "build/knowledge.sqlite3"
REGISTRY = HERE / "op_registry.json"
NAMES = {
    "ame_current": "gem5_minor",
    "ra_cmodel": "cmodel",
    "cmodel": "cmodel",
    "gem5_minor": "gem5_minor",
    "common": "common",
}


def active(target):
    if target not in NAMES:
        raise ValueError("unknown knowledge target")
    return NAMES[target]


@lru_cache(maxsize=2)
def _registry(stamp):
    return {k: OpEntry(**v) for k, v in json.loads(REGISTRY.read_text()).items()}


def registry():
    return _registry(REGISTRY.stat().st_mtime_ns)


def curated(path):
    ra = path.parent.name == "ra_cmodel"
    for row in yaml.safe_load(path.read_text()):
        name = row["id"]
        op = row.get("op")
        dialects = [op.split(".")[0]] if op else []
        if ra:
            scope = "compiler_lowering" if op else "cmodel_only"
            target = "common" if op and name != "alignment" else "cmodel"
            yield Card(
                name,
                "syntax" if op else "recipe",
                target,
                scope,
                dialects,
                [],
                [op] if op else [],
                row["keys"],
                name.replace("_", " "),
                row["rule"],
                row.get("contrast", ""),
                "targets/ra_cmodel/docs/" + row["topic"] + ".md"
                if op
                else "evaluation/reports/" + row["evidence"],
                "buddy-opt" if op else "trace_verified",
                **(metadata(row) if not op else {}),
                details={}
                if op
                else {
                    "workload": row["workload"],
                    "profiles": ",".join(row["profiles"]),
                },
            )
        else:
            yield Card(
                name,
                "pitfall",
                "gem5_minor",
                row["scope"],
                [],
                [],
                [],
                [],
                row["trigger"],
                " ".join(row[k] for k in ("rule", "verify_check", "evidence")),
                "",
                "targets/ame_current/cards.yaml#" + name,
                "trace_verified",
            )


def read_cards(path):
    if path == REGISTRY:
        for op, e in registry().items():
            if not e.minimal_examples:
                continue
            ex = e.minimal_examples[0]
            yield Card(
                op,
                "syntax",
                "gem5_minor"
                if e.dialect == "ame"
                else "cmodel"
                if vector_op(op)
                else "common",
                "compiler_lowering",
                [e.dialect],
                [],
                [op],
                [],
                op,
                ex["code"],
                "",
                ex["source_ref"],
                "buddy-opt",
                required_units=["rvv"] if vector_op(op) else [],
            )
    elif path.name == "cards.yaml" and path.parent.name in ("ame_current", "ra_cmodel"):
        yield from curated(path)
    else:
        text = path.read_text()
        if path.suffix == ".jsonl":
            rows = [json.loads(line) for line in text.splitlines() if line.strip()]
        else:
            rows = json.loads(text) if path.suffix == ".json" else yaml.safe_load(text)
        for raw in rows if isinstance(rows, list) else [rows]:
            card = Card.from_dict(raw)
            if (
                active(
                    next(
                        x.parent.name
                        for x in path.parents
                        if x.name == "cards_generated"
                    )
                )
                != card.target
            ):
                raise ValueError(f"misrouted {card.id} in {path}")
            yield card


def terms(text):
    """Separate op identifiers and CJK bigrams without a segmenter dependency."""
    for word in re.findall(
        r"[a-z0-9]+(?:[._-][a-z0-9]+)*|[\u3400-\u9fff]+", text.lower()
    ):
        if word.isascii():
            yield re.sub(r"[._-]", "", word)
        elif len(word) == 1:
            yield word
        else:
            yield from (word[i : i + 2] for i in range(len(word) - 1))


def sources(root):
    yield REGISTRY
    for target in ("ame_current", "ra_cmodel"):
        path = root / target / "cards.yaml"
        if path.exists():
            yield path
    for path in sorted(root.glob("*/cards_generated/**/*")):
        if (
            path.suffix in (".json", ".jsonl", ".yaml", ".yml")
            and path.is_file()
            and path.relative_to(root).parts[0] in NAMES
        ):
            yield path


def connect(db):
    Path(db).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db, timeout=15)
    conn.row_factory = sqlite3.Row
    return conn


def rebuild(db=DB, root=TARGETS, *, force=False):
    """A source file and all its postings change in the same transaction."""
    with closing(connect(db)) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("PRAGMA user_version").fetchone()[0] != 2:
            for table in ("ft", "cards", "sources"):
                conn.execute(f"DROP TABLE IF EXISTS {table}")
            conn.execute("PRAGMA user_version=2")
        conn.execute("CREATE TABLE IF NOT EXISTS sources(path PRIMARY KEY, stamp)")
        conn.execute(
            "CREATE TABLE IF NOT EXISTS cards(id TEXT PRIMARY KEY,target,kind,scope,dialects,src,data,execution_modes,required_units,actionable_in_current_ir,workload_aliases)"
        )
        conn.execute(
            "CREATE VIRTUAL TABLE IF NOT EXISTS ft USING fts5(names,keywords,body)"
        )
        existing = dict(conn.execute("SELECT path,stamp FROM sources"))
        policy = [
            Path(__file__),
            HERE / "schema.py",
            HERE / "context.py",
            ROOT / "tools/doc_pipeline/lint_cards.py",
            *TARGETS.glob("*/isa_manifest.yaml"),
            *TARGETS.glob("*/hardware_spec.yaml"),
        ]
        version = ":".join(str(f.stat().st_mtime_ns) for f in sorted(policy))
        inputs = {
            str(p): f"{version}:{p.stat().st_size}:{p.stat().st_mtime_ns}"
            for p in sources(Path(root))
        }
        stale = {
            p
            for p in existing.keys() | inputs.keys()
            if force or existing.get(p) != inputs.get(p)
        }
        for src in sorted(stale):
            conn.execute(
                "DELETE FROM ft WHERE rowid IN (SELECT rowid FROM cards WHERE src=?)",
                (src,),
            )
            conn.execute("DELETE FROM cards WHERE src=?", (src,))
            conn.execute("DELETE FROM sources WHERE path=?", (src,))
        for src in sorted(stale & inputs.keys()):
            for card in read_cards(Path(src)):
                errors = isolation_errors(card)
                if errors:
                    raise ValueError(f"{card.id}: {errors}")
                rowid = conn.execute(
                    "INSERT INTO cards VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        card.id,
                        card.target,
                        card.kind,
                        card.scope,
                        "|".join(card.dialects),
                        src,
                        json.dumps(card.to_dict(), ensure_ascii=False),
                        json.dumps(card.execution_modes),
                        json.dumps(card.required_units),
                        card.actionable_in_current_ir,
                        json.dumps(card.workload_aliases, ensure_ascii=False),
                    ),
                ).lastrowid
                fields = (
                    " ".join([card.id, *card.ops]),
                    " ".join([card.title, *card.aliases, *card.workload_aliases]),
                    card.search_text,
                )
                conn.execute(
                    "INSERT INTO ft(rowid,names,keywords,body) VALUES(?,?,?,?)",
                    (rowid, *(" ".join(terms(x)) for x in fields)),
                )
            conn.execute("INSERT INTO sources VALUES(?,?)", (src, inputs[src]))
        return dict(
            changed=len(stale),
            cards=conn.execute("SELECT count(*) FROM cards").fetchone()[0],
        )


OP_TOKEN = re.compile(r"\b[a-z][a-z0-9_]*\.[a-z0-9_.]+\b")


def lookup_op(conn, token, where, params, top_k):
    prefix = token.split(".", 1)[0]
    alias = yaml.safe_load((HERE / "op_aliases.yaml").read_text()).get(token)
    entries = registry()
    allowed = {prefix}
    if alias:
        allowed.update(op.split(".")[0] for op in alias["suggest_ops"])
    cards = {}
    for row in conn.execute(
        f"SELECT id,data FROM cards c WHERE {where} AND c.kind='syntax'", params
    ):
        name = row["id"]
        entry = entries.get(name)
        if entry and entry.dialect in allowed and entry.minimal_examples:
            cards[name] = dict(
                json.loads(row["data"]),
                assembly_format=entry.assembly_format,
                minimal_example=entry.minimal_examples[0]["code"],
            )
    result = dict(
        target=params["active_target"],
        op=token,
        status="ok",
        mode="exact_op",
        suggested_terms=[],
    )
    if token in cards:
        return dict(result, matches=[cards[token]])
    suggestions = [op for op in alias["suggest_ops"] if op in cards] if alias else []
    if suggestions:
        result.update(
            mode="op_alias",
            status=alias["status"],
            note=alias["note"],
            suggest_ops=suggestions,
        )
    else:
        names = [op for op in cards if op.startswith(prefix + ".")]
        suggestions = difflib.get_close_matches(token, names, n=3, cutoff=0)
        result.update(mode="op_not_found", status="op_not_found_in_dialect")
    result.update(
        matches=[cards[op] for op in suggestions[:top_k]], suggested_terms=suggestions
    )
    return result


def search_knowledge(
    query,
    kind="all",
    top_k=3,
    *,
    target="ame_current",
    context: TaskRetrievalContext | None = None,
    include_background=False,
    scope=None,
    dialect=None,
    rerank_fn: Optional[Callable] = None,
    db=DB,
    root=TARGETS,
    aliases_path=HERE / "aliases.yaml",
):
    """Returns only common + selected target. Filters also apply to fuzzy fallback."""
    target = active(context.target if context else target)
    if type(include_background) is not bool:
        raise ValueError("include_background must be boolean")
    if not isinstance(query, str) or not query.strip() or len(query) > 256:
        raise ValueError("expected query of 1..256 characters")
    if (
        type(top_k) is not int
        or not 1 <= top_k <= 10
        or kind not in KINDS | {"all"}
        or scope not in SCOPES | {None}
    ):
        raise ValueError("invalid kind, scope or top_k")
    rebuild(db, root)
    query = query.strip().lower()
    aliases = yaml.safe_load(Path(aliases_path).read_text()) if aliases_path else {}
    keys = [query]
    for key, values in aliases.items():
        if key == query or (not key.isascii() and key in query):
            keys.extend(values)
    where = "c.target IN ('common', :active_target)"
    params = {"active_target": target, "kind": kind, "scope": scope, "dialect": dialect}
    token = OP_TOKEN.fullmatch(query) or (
        OP_TOKEN.search(query) if kind == "syntax" else None
    )
    if target == "cmodel" and context is None:
        context = TaskRetrievalContext.unbound(keys)
    if context:
        params.update(
            mode=context.execution_mode,
            units=json.dumps(sorted(context.available_units)),
        )
        where += """ AND EXISTS (SELECT 1 FROM json_each(c.execution_modes) WHERE value IN ('common',:mode))
          AND NOT EXISTS (SELECT 1 FROM json_each(c.required_units)
                          WHERE value NOT IN (SELECT value FROM json_each(:units)))"""
    if not (include_background or BACKGROUND.search(query)):
        where += " AND c.actionable_in_current_ir=1"
    if not token and kind == "hardware":
        # A workload name asks for applied hardware advice, including measured recipes.
        params["query"] = query
        where += " AND (c.kind=:kind OR (c.kind IN ('recipe','pitfall') AND :query IN (SELECT value FROM json_each(c.workload_aliases))))"
    elif not token and kind != "all":
        where += " AND c.kind=:kind"
    if scope:
        where += " AND c.scope=:scope"
    if dialect:
        where += " AND instr('|'||c.dialects||'|', '|'||:dialect||'|')>0"
    with closing(connect(db)) as conn:
        if token:
            return lookup_op(conn, token.group(), where, params, top_k)

        def run(words, prefix=False):
            expr = " OR ".join(
                '"' + w + '"' + ("*" if prefix else "") for w in dict.fromkeys(words)
            )
            if not expr:
                return []
            sql = f"""SELECT c.data,bm25(ft,12,5,1) score FROM ft JOIN cards c ON c.rowid=ft.rowid
                WHERE {where} AND ft MATCH :expr ORDER BY score,c.id"""
            return [
                (json.loads(r["data"]), r["score"])
                for r in conn.execute(sql, dict(params, expr=expr))
            ]

        hits = run(terms(" ".join(keys)))
        suggested = []
        mode = "bm25"
        if not hits:
            mode = "fallback"
            choices = {
                r["id"]: r["data"]
                for r in conn.execute(
                    f"SELECT id,data FROM cards c WHERE {where} ORDER BY id", params
                )
            }

            def normalize(x):
                return "".join(terms(x))

            names = {normalize(k): k for k in choices}
            close = difflib.get_close_matches(normalize(query), names, n=5, cutoff=0)
            suggested = [names[k] for k in close]
            prefix = run([w[:-1] for w in terms(query) if len(w) > 3], True)
            matched = {card["id"]: card for card, _ in prefix}
            for key in suggested:
                matched.setdefault(key, json.loads(choices[key]))
            hits = [(card, 0) for card in matched.values()]

        def ranking(pair):
            card, score = pair
            anchors = card["workload_aliases"]
            anchored = any(
                a in keys or (not a.isascii() and a in query) for a in anchors
            )
            scoped = context and context.workload_name in anchors
            return (
                card["id"] != query,
                not anchored,
                not scoped if context else False,
                not (anchored and card["kind"] in ("recipe", "pitfall")),
                card["id"] not in keys,
                not bool(set(card["ops"]) & set(keys)),
                score * (1.15 if card["kind"] in ("recipe", "pitfall") else 1),
            )

        matches = [card for card, _ in sorted(hits, key=ranking)]
        if mode == "fallback":
            # Keep fuzzy suggestions brief and distinct from exact templates.
            matches = [
                {
                    k: c[k]
                    for k in (
                        "id",
                        "target",
                        "kind",
                        "title",
                        "source_ref",
                        "verified_by",
                        "dialects",
                        "scope",
                        "required_units",
                        "execution_modes",
                        "actionable_in_current_ir",
                        "workload_aliases",
                    )
                }
                for c in matches
            ]
        for card in matches:
            if not card["actionable_in_current_ir"]:
                card.update(
                    background="[BACKGROUND_ONLY]",
                    body=NOTICE + " " + card.get("body", card["title"]),
                )
        if rerank_fn:
            valid = {x["id"]: x for x in matches}
            order = rerank_fn(query, matches)
            matches = [
                valid[k] for k in dict.fromkeys(x["id"] for x in order) if k in valid
            ]
        return dict(
            status="ok",
            target=target,
            mode=mode,
            matches=matches[:top_k],
            suggested_terms=suggested,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fresh", action="store_true")
    print(rebuild(force=parser.parse_args().fresh))
