"""Local, disposable knowledge index. Policy selection never consults this database."""

from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3

from paper_arsenal.company.artifacts import artifact, digest


class KnowledgeSearchIndex:
    def __init__(self, db_path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.db_path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS sources (source TEXT PRIMARY KEY, stamp TEXT)")
            columns = "kind UNINDEXED, cite_key, title, locator, body, source UNINDEXED"
            try:
                db.execute(
                    f"CREATE VIRTUAL TABLE IF NOT EXISTS knowledge USING fts5({columns}, tokenize='unicode61')"
                )
            except sqlite3.OperationalError as exc:
                if "no such module: fts5" not in str(exc):
                    raise
                db.execute("CREATE TABLE IF NOT EXISTS knowledge (kind, cite_key, title, locator, body, source)")
            schema = db.execute("SELECT sql FROM sqlite_master WHERE name='knowledge'").fetchone()[0]
            self.fts5 = "fts5" in schema.lower()

    def index_project(self, project_dir, *, vault_dir=None):
        root = Path(project_dir).resolve()
        sources = {}
        for name, kind in (
            (".foundry/evidence/evidence_matrix.jsonl", "evidence"),
            (".foundry/rd/promoted_rules.json", "rd"),
            (".foundry/playbook/approved.jsonl", "playbook"),
        ):
            path = artifact(root, name)
            if path.is_file():
                sources[name] = (path, kind, "")
        vaults = [artifact(root, p) for p in (".foundry/vault", "vault", "foundry/vault")]
        if vault_dir:
            vaults.append(Path(vault_dir).resolve())
        for base in dict.fromkeys(vaults):
            idx = artifact(base, "vault_index.json")
            if not idx.is_file():
                continue
            label = "vault/" + digest(str(base))[:12]
            sources[label] = (idx, "vault", "")
            for key, record in json.loads(idx.read_text(encoding="utf-8"))["works"].items():
                sha = record.get("sha256", "")
                if not re.fullmatch("[0-9a-f]{64}", sha):
                    continue
                path = artifact(base, "extracted/" + sha + ".txt")
                if path.is_file():
                    sources[label + "/" + sha + "/" + key] = (path, "quote", key)

        with closing(sqlite3.connect(self.db_path)) as db, db:
            old = dict(db.execute("SELECT source,stamp FROM sources"))
            for src in old.keys() - sources.keys():
                db.execute("DELETE FROM knowledge WHERE source=?", (src,))
                db.execute("DELETE FROM sources WHERE source=?", (src,))
            for src, (path, kind, key) in sources.items():
                stat = path.stat()
                stamp = f"{stat.st_mtime_ns}-{stat.st_size}"
                if old.get(src) == stamp:
                    continue
                db.execute("DELETE FROM knowledge WHERE source=?", (src,))
                rows = ((*row, src) for row in _records(path, kind, key))
                db.executemany("INSERT INTO knowledge VALUES (?,?,?,?,?,?)", rows)
                db.execute("INSERT OR REPLACE INTO sources VALUES (?,?)", (src, stamp))

    def search(self, query, kind=None, limit=10):
        raw_terms = re.findall(r"\w+", query, re.UNICODE)[:32]
        if not raw_terms or limit <= 0:
            return []
        acronym_expansions = {
            "kv": ["key", "value"],
            "uq": ["uncertainty", "quantification"],
            "dro": ["distributionally", "robust"],
            "dml": ["double", "machine", "learning"],
            "fdr": ["false", "discovery"],
        }
        terms = [t for t in raw_terms if len(t) >= 2 or t.isdigit()] or raw_terms

        def _query_db(match_expr_or_where: str, q_params: list[str], use_fts: bool) -> list[dict]:
            if use_fts:
                where = "knowledge MATCH ?"
                params = [match_expr_or_where]
                rank = "bm25(knowledge)"
                excerpt = "snippet(knowledge, 4, '', '', ' ... ', 40)"
            else:
                where = match_expr_or_where
                params = list(q_params)
                rank, excerpt = "length(body)", "substr(body,1,400)"
            if kind:
                where += " AND kind=?"
                params.append(kind)
            sql = (
                f"SELECT kind,cite_key,title,locator,{excerpt} AS snippet,source FROM knowledge WHERE {where} "
                f"ORDER BY {rank},kind,cite_key,locator,source,rowid LIMIT ?"
            )
            with closing(sqlite3.connect(self.db_path)) as db:
                db.row_factory = sqlite3.Row
                return [dict(row) for row in db.execute(sql, [*params, min(100, limit)])]

        if self.fts5:
            strict_rows = _query_db(" AND ".join(f'"{term}"' for term in terms), [], True)
            if strict_rows or len(terms) == 1:
                return strict_rows
            expanded_clauses = []
            for term in terms:
                exp = acronym_expansions.get(term.casefold())
                if exp:
                    expanded_clauses.append("(" + " OR ".join([f'"{term}"', *('"' + e + '"' for e in exp)]) + ")")
                elif len(term) >= 4:
                    expanded_clauses.append(f'"{term}"*')
                else:
                    expanded_clauses.append(f'"{term}"')
            relaxed_and = _query_db(" AND ".join(expanded_clauses), [], True)
            if relaxed_and:
                return relaxed_and
            long_clauses = [c for t, c in zip(terms, expanded_clauses) if len(t) >= 3 or t.casefold() in acronym_expansions]
            if len(long_clauses) >= 2:
                return _query_db(" OR ".join(long_clauses), [], True)
            return []

        where_s = " AND ".join(
            ["(cite_key || ' ' || title || ' ' || locator || ' ' || body) LIKE ? ESCAPE '!'"] * len(terms)
        )
        params_s = ["%" + term.replace("_", "!_") + "%" for term in terms]
        return _query_db(where_s, params_s, False)


def _records(path, kind, key):
    if kind == "quote":
        with path.open(encoding="utf-8") as stream:
            for number, line in enumerate(stream, 1):
                if line.strip():
                    yield "vault", key, "", f"{path.name}:L{number}", line.strip()
        return
    text = path.read_text(encoding="utf-8")
    if kind == "vault":
        for cite, item in json.loads(text)["works"].items():
            yield kind, cite, item.get("title", ""), "vault_index.json#" + cite, " ".join(
                str(item.get(k, "")) for k in ("doi", "version_tag", "status", "authors", "abstract")
            )
    elif kind == "rd":
        for card in json.loads(text):
            yield kind, card["rule_id"], card["summary"], "promoted_rules.json#" + card["rule_id"], card["summary"]
    else:
        for n, line in enumerate(text.splitlines(), 1):
            if line.strip():
                item = json.loads(line)
                body = " ".join(str(v) for v in item.values() if isinstance(v, str))
                yield (
                    kind,
                    item.get("cite_key", ""),
                    item.get("title", ""),
                    item.get("locator") or f"{path.name}:L{n}",
                    body,
                )


def search_knowledge_fts(project_dir, query, kind=None, limit=10, *, vault_dir=None):
    root = Path(project_dir).resolve()
    index = KnowledgeSearchIndex(artifact(root, ".foundry/knowledge.sqlite"))
    index.index_project(root, vault_dir=vault_dir)
    return index.search(query, kind, limit)
