"""MiniDB 的 SQL 解析与执行（子集）。

支持语句：
    CREATE TABLE t (id INT PRIMARY KEY, name VARCHAR(20) NOT NULL);
    INSERT INTO t (id, name) VALUES (1, 'a'), (2, 'b');
    SELECT * | id, name FROM t [WHERE col = value | col > value | col < value];
    UPDATE t SET col = value [, col2 = value2] [WHERE ...];
    DELETE FROM t [WHERE ...];
    CREATE [UNIQUE] INDEX idx_name ON t (col);
    DROP TABLE t;
    SHOW TABLES;

设计说明：
    * 使用正则做轻量词法分析，避免引入第三方解析库；
    * 所有写操作都先经 engine.Table.validate_row 做约束校验，再改内存，由上层决定落盘时机；
    * 返回统一结构：{type, columns, rows, affected, message}。
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from .engine import Column, Database, MiniDBError, Table


# ---------------------------------------------------------------------------
# 词法工具
# ---------------------------------------------------------------------------
_IDENT = r"[A-Za-z_][A-Za-z0-9_]*"
_TYPE = r"(?:INT|INTEGER|BIGINT|REAL|FLOAT|DOUBLE|NUMERIC|DECIMAL|VARCHAR|CHAR|TEXT|STRING)(?:\s*\(\s*\d+\s*(?:,\s*\d+\s*)?\))?"


def _strip_comments(sql: str) -> str:
    return re.sub(r"--[^\n]*", "", sql)


def _split_statements(script: str) -> List[str]:
    """按分号切分语句（MiniDB 不支持语句内字面量包含分号）。"""
    out, buf, quote = [], [], None
    for ch in script:
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in ("'", '"'):
            quote = ch
            buf.append(ch)
        elif ch == ";":
            stmt = "".join(buf).strip()
            if stmt:
                out.append(stmt)
            buf = []
        else:
            buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        out.append(tail)
    return out


def _parse_value(tok: str) -> Any:
    tok = tok.strip()
    if tok.upper() == "NULL":
        return None
    if tok.startswith("'") and tok.endswith("'"):
        return tok[1:-1].replace("''", "'")
    try:
        return int(tok)
    except ValueError:
        pass
    try:
        return float(tok)
    except ValueError:
        return tok


def _parse_columns_list(text: str) -> List[str]:
    return [c.strip() for c in text.split(",") if c.strip()]


# ---------------------------------------------------------------------------
# WHERE 子句
# ---------------------------------------------------------------------------
def _match_where(row: Dict[str, Any], where: Optional[Dict[str, Tuple[str, Any]]]) -> bool:
    if not where:
        return True
    for col, (op, val) in where.items():
        cur = row.get(col)
        if op == "=" and not _eq(cur, val):
            return False
        if op == ">" and not (cur is not None and cur > val):
            return False
        if op == "<" and not (cur is not None and cur < val):
            return False
    return True


def _eq(a: Any, b: Any) -> bool:
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    return str(a) == str(b)


_WHERE_RE = re.compile(
    r"""^\s*(?P<col>%s)\s*(?P<op>=|>|<)\s*(?P<val>'(?:[^']|'')*'|NULL|[-+]?\d+(?:\.\d+)?|%s)\s*$"""
    % (_IDENT, _IDENT),
    re.IGNORECASE,
)


def _parse_where(text: str) -> Dict[str, Tuple[str, Any]]:
    where: Dict[str, Tuple[str, Any]] = {}
    for part in re.split(r"\s+AND\s+", text, flags=re.IGNORECASE):
        m = _WHERE_RE.match(part)
        if not m:
            raise MiniDBError("unsupported WHERE clause: %s" % part.strip())
        where[m.group("col")] = (m.group("op"), _parse_value(m.group("val")))
    return where


# ---------------------------------------------------------------------------
# 各语句实现
# ---------------------------------------------------------------------------
_CREATE_TABLE_RE = re.compile(r"^CREATE\s+TABLE\s+(%s)\s*\((.*)\)\s*$" % _IDENT, re.IGNORECASE | re.DOTALL)
_INSERT_RE = re.compile(r"^INSERT\s+INTO\s+(%s)\s*(?:\(([^)]*)\))?\s*VALUES\s*(.*)$" % _IDENT, re.IGNORECASE | re.DOTALL)
_SELECT_RE = re.compile(r"^SELECT\s+(.+?)\s+FROM\s+(%s)(?:\s+WHERE\s+(.+))?$" % _IDENT, re.IGNORECASE | re.DOTALL)
_UPDATE_RE = re.compile(r"^UPDATE\s+(%s)\s+SET\s+(.+?)(?:\s+WHERE\s+(.+))?$" % _IDENT, re.IGNORECASE | re.DOTALL)
_DELETE_RE = re.compile(r"^DELETE\s+FROM\s+(%s)(?:\s+WHERE\s+(.+))?$" % _IDENT, re.IGNORECASE | re.DOTALL)
_CREATE_INDEX_RE = re.compile(r"^CREATE\s+(UNIQUE\s+)?INDEX\s+(%s)\s+ON\s+(%s)\s*\(\s*(%s)\s*\)\s*$" % (_IDENT, _IDENT, _IDENT), re.IGNORECASE)
_DROP_TABLE_RE = re.compile(r"^DROP\s+TABLE\s+(%s)\s*$" % _IDENT, re.IGNORECASE)


def _get_table(db: Database, name: str) -> Table:
    name = name.lower()
    if name not in db.tables:
        raise MiniDBError("table %s does not exist" % name)
    return db.tables[name]


def _parse_values_groups(text: str) -> List[List[Any]]:
    groups = re.findall(r"\(([^()]*)\)", text)
    if not groups:
        raise MiniDBError("no VALUES list found")
    return [[_parse_value(v) for v in _parse_columns_list(g)] for g in groups]


def _exec_create_table(db: Database, sql: str) -> Dict[str, Any]:
    m = _CREATE_TABLE_RE.match(sql)
    if not m:
        raise MiniDBError("syntax error in CREATE TABLE")
    tname = m.group(1).lower()
    if tname in db.tables:
        raise MiniDBError('relation "%s" already exists' % tname)
    cols: List[Column] = []
    for raw in _parse_columns_list(m.group(2)):
        cm = re.match(r"^(%s)\s+(%s)(?:\s+(.*))?$" % (_IDENT, _TYPE), raw, re.IGNORECASE)
        if not cm:
            raise MiniDBError("bad column definition: %s" % raw)
        cname, ctype, rest = cm.group(1), cm.group(2), (cm.group(3) or "").upper()
        cols.append(Column(cname, ctype, "PRIMARY KEY" in rest, "NOT NULL" in rest))
    table = Table(tname, cols, db._store_for(tname))
    table.rows = []
    db.tables[tname] = table
    db.save_table(table)
    return {"type": "ddl", "message": "CREATE TABLE", "affected": 0}


def _exec_insert(db: Database, sql: str) -> Dict[str, Any]:
    m = _INSERT_RE.match(sql)
    if not m:
        raise MiniDBError("syntax error in INSERT")
    table = _get_table(db, m.group(1))
    cols = [c.lower() for c in _parse_columns_list(m.group(2))] if m.group(2) else [c.name for c in table.columns]
    if m.group(2) is None and len(cols) != len(table.columns):
        raise MiniDBError("column count mismatch (expected %d)" % len(table.columns))
    groups = _parse_values_groups(m.group(3))
    inserted = 0
    for vals in groups:
        if len(vals) != len(cols):
            raise MiniDBError("VALUES count mismatch")
        row = {c.name: None for c in table.columns}
        for cname, val in zip(cols, vals):
            row[table.col(cname).name] = table.col(cname).coerce(val)
        table.validate_row(row)
        table.rows.append(row)
        table.add_to_index(len(table.rows) - 1)
        inserted += 1
    return {"type": "dml", "message": "INSERT 0 %d" % inserted, "affected": inserted}


def _exec_select(db: Database, sql: str) -> Dict[str, Any]:
    m = _SELECT_RE.match(sql)
    if not m:
        raise MiniDBError("syntax error in SELECT")
    table = _get_table(db, m.group(2))
    where = _parse_where(m.group(3)) if m.group(3) else None
    projected = [c.strip() for c in m.group(1).split(",")]
    if projected == ["*"]:
        names = [c.name for c in table.columns]
        rows = [{n: r.get(n) for n in names} for r in table.rows if _match_where(r, where)]
    else:
        names = []
        for p in projected:
            if p == "*":
                names.extend([c.name for c in table.columns])
            else:
                names.append(table.col(p).name)
        rows = [{n: r.get(n) for n in names} for r in table.rows if _match_where(r, where)]
    return {"type": "select", "columns": names, "rows": rows, "affected": len(rows)}


def _exec_update(db: Database, sql: str) -> Dict[str, Any]:
    m = _UPDATE_RE.match(sql)
    if not m:
        raise MiniDBError("syntax error in UPDATE")
    table = _get_table(db, m.group(1))
    sets: Dict[str, Any] = {}
    for part in m.group(2).split(","):
        if "=" not in part:
            raise MiniDBError("bad SET clause: %s" % part)
        cname, val = part.split("=", 1)
        sets[table.col(cname.strip()).name] = _parse_value(val.strip())
    where = _parse_where(m.group(3)) if m.group(3) else None
    affected = 0
    for i, row in enumerate(table.rows):
        if not _match_where(row, where):
            continue
        new_row = dict(row)
        for cname, val in sets.items():
            new_row[cname] = table.col(cname).coerce(val)
        for other_i, other in enumerate(table.rows):
            if other_i != i and table.pk is not None and other[table.pk.name] == new_row[table.pk.name]:
                raise MiniDBError('duplicate key value violates unique constraint "%s_%s_key"' % (table.name, table.pk.name))
        table.rows[i] = new_row
        affected += 1
    if affected:
        table.rebuild_indexes()
    return {"type": "dml", "message": "UPDATE %d" % affected, "affected": affected}


def _exec_delete(db: Database, sql: str) -> Dict[str, Any]:
    m = _DELETE_RE.match(sql)
    if not m:
        raise MiniDBError("syntax error in DELETE")
    table = _get_table(db, m.group(1))
    where = _parse_where(m.group(2)) if m.group(2) else None
    keep = [r for r in table.rows if not _match_where(r, where)]
    affected = len(table.rows) - len(keep)
    table.rows = keep
    table.rebuild_indexes()
    return {"type": "dml", "message": "DELETE %d" % affected, "affected": affected}


def _exec_create_index(db: Database, sql: str) -> Dict[str, Any]:
    m = _CREATE_INDEX_RE.match(sql)
    if not m:
        raise MiniDBError("syntax error in CREATE INDEX")
    tname, iname, col = m.group(3).lower(), m.group(2).lower(), m.group(4).lower()
    table = _get_table(db, tname)
    if iname in table.indexes:
        raise MiniDBError('index "%s" already exists' % iname)
    table.build_index(iname, table.col(col).name)
    db.save_table(table)
    return {"type": "ddl", "message": "CREATE INDEX", "affected": 0}


def _exec_drop_table(db: Database, sql: str) -> Dict[str, Any]:
    m = _DROP_TABLE_RE.match(sql)
    if not m:
        raise MiniDBError("syntax error in DROP TABLE")
    tname = m.group(1).lower()
    _get_table(db, tname)
    del db.tables[tname]
    try:
        import os
        os.remove(os.path.join(db.table_dir, tname + ".tbl"))
    except OSError:
        pass
    db._save_catalog()
    return {"type": "ddl", "message": "DROP TABLE", "affected": 0}


def _exec_show_tables(db: Database) -> Dict[str, Any]:
    names = sorted(db.tables.keys())
    return {"type": "select", "columns": ["table_name"], "rows": [{"table_name": n} for n in names],
            "affected": len(names)}


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------
def execute_direct(db: Database, sql: str) -> Dict[str, Any]:
    sql = _strip_comments(sql).strip()
    if not sql:
        return {"type": "empty", "message": "", "affected": 0}
    s = sql.rstrip(";").strip()
    low = s.lower()
    try:
        if low.startswith("show tables"):
            return _exec_show_tables(db)
        if low.startswith("create table"):
            return _exec_create_table(db, s)
        if low.startswith("insert into"):
            return _exec_insert(db, s)
        if low.startswith("select"):
            return _exec_select(db, s)
        if low.startswith("update"):
            return _exec_update(db, s)
        if low.startswith("delete"):
            return _exec_delete(db, s)
        if low.startswith("create index") or low.startswith("create unique index"):
            return _exec_create_index(db, s)
        if low.startswith("drop table"):
            return _exec_drop_table(db, s)
        raise MiniDBError("unsupported SQL statement: %s" % s[:40])
    except MiniDBError:
        raise
    except Exception as exc:  # noqa: BLE001 - 统一转成数据库错误
        raise MiniDBError(str(exc))
