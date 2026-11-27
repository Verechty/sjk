"""MiniDB —— 一个用于课程实验的简易数据库管理系统（DBMS）核心引擎。

本模块实现：
    * 目录（catalog）与表结构管理（CREATE TABLE）
    * 基于 4KB 页的堆表存储（行记录序列化为 JSON，按页组织）
    * 简单 SQL 解析（CREATE TABLE / INSERT / SELECT / UPDATE / DELETE / CREATE INDEX）
    * 基础事务（BEGIN / COMMIT / ROLLBACK），基于 WAL 的提交与崩溃恢复
    * 主键唯一约束、非空约束与简单的哈希索引（等值查询加速）

设计目标：代码量可控、结构清晰、便于在报告中讲解原理。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import time
from typing import Any, Dict, Iterable, List, Optional, Tuple

PAGE_SIZE = 4096          # 页大小：4KB
MAX_PAGE_ROW_PAYLOAD = PAGE_SIZE - 2  # 每页前 2 字节记录本页已用长度


# ---------------------------------------------------------------------------
# 数据类型
# ---------------------------------------------------------------------------
class Column:
    def __init__(self, name: str, ctype: str, primary_key: bool = False, not_null: bool = False):
        self.name = name
        self.ctype = ctype.upper()
        self.primary_key = primary_key
        self.not_null = not_null or primary_key

    def to_dict(self) -> Dict[str, Any]:
        return {"name": self.name, "type": self.ctype,
                "primary_key": self.primary_key, "not_null": self.not_null}

    @staticmethod
    def from_dict(d: Dict[str, Any]) -> "Column":
        return Column(d["name"], d["type"], d.get("primary_key", False), d.get("not_null", False))

    def coerce(self, value: Any) -> Any:
        if value is None:
            if self.not_null:
                raise MiniDBError("column %s cannot be NULL" % self.name)
            return None
        if self.ctype == "INT":
            return int(value)
        if self.ctype in ("REAL", "FLOAT", "DOUBLE"):
            return float(value)
        return str(value)


class MiniDBError(Exception):
    """数据库错误（语法错误、约束冲突等），CLI 会捕获并打印 ERROR 信息。"""


# ---------------------------------------------------------------------------
# 页式堆表存储
# ---------------------------------------------------------------------------
class PageStore:
    """4KB 页的堆表文件：每页 = 2 字节已用长度 + 变长行记录（4 字节长度 + JSON 文本）。"""

    def __init__(self, path: str):
        self.path = path

    def read_pages(self) -> List[List[Dict[str, Any]]]:
        pages: List[List[Dict[str, Any]]] = []
        if not os.path.exists(self.path):
            return pages
        with open(self.path, "rb") as f:
            while True:
                header = f.read(2)
                if len(header) < 2:
                    break
                used = int.from_bytes(header, "little")
                body = f.read(used)
                rows, off = [], 0
                while off < used:
                    ln = int.from_bytes(body[off:off + 4], "little")
                    off += 4
                    rows.append(json.loads(body[off:off + ln].decode("utf-8")))
                    off += ln
                pages.append(rows)
        return pages

    def write_pages(self, pages: List[List[Dict[str, Any]]]) -> None:
        """原子写：先写临时文件再 rename，避免写到一半导致表文件损坏。"""
        tmp = self.path + ".tmp%d" % os.getpid()
        with open(tmp, "wb") as f:
            for rows in pages:
                body = bytearray()
                for r in rows:
                    data = json.dumps(r, ensure_ascii=False).encode("utf-8")
                    body += len(data).to_bytes(4, "little") + data
                if len(body) > MAX_PAGE_ROW_PAYLOAD:
                    raise MiniDBError("page overflow")
                f.write(len(body).to_bytes(2, "little"))
                f.write(body)
        os.replace(tmp, self.path)

    @staticmethod
    def rows_per_pages(pages: List[List[Dict[str, Any]]]) -> Iterable[Dict[str, Any]]:
        for page in pages:
            for row in page:
                yield row

    def append_rows(self, rows: List[Dict[str, Any]]) -> Tuple[int, int]:
        """把若干行追加到表文件，返回 (起始页号, 起始槽位)。"""
        pages = self.read_pages()
        start_page, start_slot = len(pages), 0
        if pages:
            start_page, start_slot = len(pages) - 1, len(pages[-1])
        for row in rows:
            data = json.dumps(row, ensure_ascii=False).encode("utf-8")
            size = 2 + 4 + len(data)
            if not pages:
                pages.append([])
            used = 2 + sum(4 + len(json.dumps(r, ensure_ascii=False).encode("utf-8")) for r in pages[-1])
            if used + size > PAGE_SIZE:
                pages.append([])
            pages[-1].append(row)
        self.write_pages(pages)
        return start_page, start_slot


# ---------------------------------------------------------------------------
# 表与索引
# ---------------------------------------------------------------------------
class Table:
    def __init__(self, name: str, columns: List[Column], store: PageStore):
        self.name = name
        self.columns = columns
        self.store = store
        self.rows: List[Dict[str, Any]] = list(PageStore.rows_per_pages(store.read_pages()))
        self.indexes: Dict[str, int] = {}       # index_name -> col index
        self.index_data: Dict[str, Dict[Any, List[int]]] = {}  # index_name -> value -> row ids

    # ---------- 列工具 ----------
    def col_index(self, name: str) -> int:
        for i, c in enumerate(self.columns):
            if c.name == name:
                return i
        raise MiniDBError("column %s does not exist" % name)

    def col(self, name: str) -> Column:
        return self.columns[self.col_index(name)]

    @property
    def pk(self) -> Optional[Column]:
        for c in self.columns:
            if c.primary_key:
                return c
        return None

    def to_dict(self) -> Dict[str, Any]:
        return {"name": self.name, "columns": [c.to_dict() for c in self.columns],
                "indexes": {name: self.columns[i].name for name, i in self.indexes.items()}}

    # ---------- 索引 ----------
    def build_index(self, index_name: str, col_name: str) -> None:
        ci = self.col_index(col_name)
        data: Dict[Any, List[int]] = {}
        for rid, row in enumerate(self.rows):
            data.setdefault(row[self.columns[ci].name], []).append(rid)
        self.indexes[index_name] = ci
        self.index_data[index_name] = data

    def add_to_index(self, rid: int) -> None:
        row = self.rows[rid]
        for name, ci in self.indexes.items():
            col = self.columns[ci].name
            self.index_data.setdefault(name, {}).setdefault(row[col], []).append(rid)

    def rebuild_indexes(self) -> None:
        for name, ci in self.indexes.items():
            data: Dict[Any, List[int]] = {}
            for rid, row in enumerate(self.rows):
                data.setdefault(row[self.columns[ci].name], []).append(rid)
            self.index_data[name] = data

    # ---------- 约束校验 ----------
    def validate_row(self, row: Dict[str, Any]) -> None:
        for c in self.columns:
            if row.get(c.name) is None and c.not_null:
                raise MiniDBError("column %s cannot be NULL" % c.name)
        values = [row[c.name] for c in self.columns]
        pk = self.pk
        if pk is not None:
            pv = row[pk.name]
            for other in self.rows:
                if other[pk.name] == pv:
                    raise MiniDBError("duplicate key value violates unique constraint \"%s_%s_key\"" % (self.name, pk.name))


# ---------------------------------------------------------------------------
# 数据库引擎
# ---------------------------------------------------------------------------
class Database:
    def __init__(self, base_dir: str):
        self.base_dir = os.path.abspath(base_dir)
        self.tables: Dict[str, Table] = {}
        self.catalog_path = os.path.join(self.base_dir, "catalog.json")
        self.table_dir = os.path.join(self.base_dir, "tables")
        self.wal_path = os.path.join(self.base_dir, "wal.log")
        os.makedirs(self.table_dir, exist_ok=True)
        self._load_catalog()
        self._recover()

    def _store_for(self, table_name: str) -> "PageStore":
        """为新表创建页式堆表存储。"""
        return PageStore(os.path.join(self.table_dir, table_name + ".tbl"))

    # ---------- 元数据持久化 ----------
    def _load_catalog(self) -> None:
        if not os.path.exists(self.catalog_path):
            return
        with open(self.catalog_path, "r", encoding="utf-8") as f:
            cat = json.load(f)
        for tname, tdef in cat.get("tables", {}).items():
            cols = [Column.from_dict(c) for c in tdef["columns"]]
            store = PageStore(os.path.join(self.table_dir, tname + ".tbl"))
            table = Table(tname, cols, store)
            for name, colname in tdef.get("indexes", {}).items():
                table.indexes[name] = table.col_index(colname)
            table.rebuild_indexes()
            self.tables[tname] = table

    def _save_catalog(self) -> None:
        cat = {"version": 1, "tables": {name: t.to_dict() for name, t in self.tables.items()}}
        tmp = self.catalog_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cat, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.catalog_path)

    # ---------- WAL ----------
    def _wal_append(self, record: Dict[str, Any]) -> None:
        with open(self.wal_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())

    def _wal_reset(self) -> None:
        if os.path.exists(self.wal_path):
            os.remove(self.wal_path)

    def _recover(self) -> None:
        """启动时重放 WAL 中「已提交但未应用」的事务（崩溃恢复）。"""
        if not os.path.exists(self.wal_path):
            return
        applied: List[Dict[str, Any]] = []
        pending: Dict[int, List[Dict[str, Any]]] = {}
        with open(self.wal_path, "r", encoding="utf-8") as f:
            for line in f:
                rec = json.loads(line)
                if rec.get("type") == "begin":
                    pending[rec["txn"]] = []
                elif rec.get("type") == "stmt":
                    pending.setdefault(rec["txn"], []).append(rec["sql"])
                elif rec.get("type") == "commit":
                    applied.extend(pending.pop(rec["txn"], []))
        for sql in applied:
            self._execute_direct(sql)
        self._wal_reset()

    # ---------- 直接执行（事务内单条语句） ----------
    def _execute_direct(self, sql: str) -> List[Dict[str, Any]]:
        from .sqlparser import execute_direct
        return execute_direct(self, sql)

    # ---------- 事务支持 ----------
    def begin(self) -> "Transaction":
        return Transaction(self)

    def persist(self) -> None:
        """自动提交：把当前所有表落盘（非事务语句执行后调用）。"""
        for table in self.tables.values():
            self.save_table(table)

    def save_table(self, table: Table) -> None:
        pages: List[List[Dict[str, Any]]] = [[]]
        for row in table.rows:
            data = json.dumps(row, ensure_ascii=False).encode("utf-8")
            # 页内估算：2 字节页头 + 4 字节长度 + 数据
            used = 2 + sum(4 + len(json.dumps(r, ensure_ascii=False).encode("utf-8")) for r in pages[-1])
            if used + 4 + len(data) > PAGE_SIZE:
                pages.append([])
            pages[-1].append(row)
        table.store.write_pages(pages)
        self._save_catalog()
        table.rebuild_indexes()


class Transaction:
    """简单事务：BEGIN 时对内存状态做快照；COMMIT 写 WAL 后落盘；ROLLBACK 恢复快照。"""

    _next_id = 1

    def __init__(self, db: Database):
        self.db = db
        self.txn_id = Transaction._next_id
        Transaction._next_id += 1
        self.active = True
        self.snapshot: Dict[str, List[Dict[str, Any]]] = {
            name: [dict(r) for r in t.rows] for name, t in db.tables.items()
        }
        db._wal_append({"type": "begin", "txn": self.txn_id, "ts": time.time()})

    def log(self, sql: str) -> None:
        if self.active:
            self.db._wal_append({"type": "stmt", "txn": self.txn_id, "sql": sql})

    def commit(self, crash_after_wal: bool = False) -> None:
        if not self.active:
            raise MiniDBError("no active transaction")
        self.db._wal_append({"type": "commit", "txn": self.txn_id, "ts": time.time()})
        if crash_after_wal:
            raise MiniDBError("simulated crash after WAL write")
        for table in self.db.tables.values():
            self.db.save_table(table)
        self.db._wal_reset()
        self.active = False

    def rollback(self) -> None:
        if not self.active:
            raise MiniDBError("no active transaction")
        for name, rows in self.snapshot.items():
            if name in self.db.tables:
                self.db.tables[name].rows = rows
        self.db._wal_reset()
        self.active = False
