"""MiniDB 命令行客户端（REPL + 脚本执行）。

用法：
    python -m minidb.cli [--db 数据目录] [--script 脚本文件]

支持：
    * 逐条输入 SQL（以分号结束），或使用 .help/.tables/.schema/.exit 等元命令；
    * BEGIN / COMMIT / ROLLBACK 事务命令；
    * --script 模式执行脚本文件（便于自动化测试与截图演示）。
"""
from __future__ import annotations

import argparse
import os
import sys

from .engine import Database, MiniDBError
from .sqlparser import _split_statements, execute_direct

HELP = """MiniDB 命令帮助
  元命令:
    .help                 显示帮助
    .tables               列出所有表
    .schema <table>       显示表结构
    .exit / .quit         退出
  事务:
    BEGIN / COMMIT / ROLLBACK
  SQL 子集:
    CREATE TABLE t (id INT PRIMARY KEY, name VARCHAR(20) NOT NULL);
    INSERT INTO t (id, name) VALUES (1, 'a'), (2, 'b');
    SELECT * FROM t [WHERE id = 1];
    UPDATE t SET name = 'x' WHERE id = 1;
    DELETE FROM t WHERE id = 1;
    CREATE INDEX idx_name ON t (name);
    DROP TABLE t;
    SHOW TABLES;
"""


def print_result(res) -> None:
    """打印执行结果：事务控制语句返回字符串，其余返回结果字典。"""
    if isinstance(res, str):
        print(res)
        return
    out = format_result(res)
    if out:
        print(out)


def format_result(res) -> str:
    if res is None:
        return ""
    if res.get("type") == "select":
        cols = res.get("columns") or []
        rows = res.get("rows") or []
        if not cols:
            return "(0 rows)"
        widths = [max(len(str(c)), *(len(str(r.get(c, ""))) for r in rows)) if rows else len(str(c)) for c in cols]
        line = " | ".join(str(c).ljust(w) for c, w in zip(cols, widths))
        sep = "-+-".join("-" * w for w in widths)
        body = "\n".join(" | ".join(str(r.get(c, "")).ljust(w) for c, w in zip(cols, widths)) for r in rows)
        return line + "\n" + sep + ("\n" + body if body else "") + "\n(%d rows)" % len(rows)
    return res.get("message", "")


class Session:
    def __init__(self, db: Database):
        self.db = db
        self.txn = None
        self.record_sql = None

    def execute(self, sql: str):
        s = sql.strip()
        upper = s.upper()
        if upper in ("BEGIN", "BEGIN;"):
            if self.txn is not None:
                raise MiniDBError("transaction already in progress")
            self.txn = self.db.begin()
            return "BEGIN"
        if upper in ("COMMIT", "COMMIT;"):
            if self.txn is None:
                raise MiniDBError("no transaction in progress")
            txn = self.txn
            self.txn = None
            txn.commit()
            return "COMMIT"
        if upper in ("ROLLBACK", "ROLLBACK;"):
            if self.txn is None:
                raise MiniDBError("no transaction in progress")
            txn = self.txn
            self.txn = None
            txn.rollback()
            return "ROLLBACK"
        res = execute_direct(self.db, s)
        if self.txn is not None and res.get("type") in ("dml",):
            self.txn.log(s.rstrip(";"))
        elif self.txn is None and res.get("type") in ("dml", "ddl"):
            self.db.persist()
        return res


def run_script(session: Session, script_path: str) -> int:
    with open(script_path, "r", encoding="utf-8") as f:
        text = f.read()
    rc = 0
    for stmt in _split_statements(text):
        if not stmt.strip():
            continue
        print("minidb=> %s;" % stmt.strip())
        try:
            res = session.execute(stmt)
            print_result(res)
        except MiniDBError as exc:
            print("ERROR: %s" % exc)
            rc = 1
    return rc


def repl(session: Session, db_dir: str) -> int:
    print("MiniDB 0.1 —— 简易数据库管理系统（课程实验）")
    print("数据目录：%s；输入 .help 查看帮助，.exit 退出。" % db_dir)
    buf: list[str] = []
    while True:
        prompt = "minidb=> " if not buf else "    ...> "
        try:
            line = input(prompt)
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        s = line.strip()
        if not s:
            continue
        if not buf and s.startswith("."):
            if s in (".exit", ".quit"):
                return 0
            if s == ".help":
                print(HELP)
            elif s == ".tables":
                print("\n".join(sorted(session.db.tables.keys())) or "(no tables)")
            elif s.startswith(".schema"):
                _, _, tname = s.partition(" ")
                tname = tname.strip()
                table = session.db.tables.get(tname)
                if table is None:
                    print("ERROR: table %s does not exist" % tname)
                else:
                    for c in table.columns:
                        flag = " PRIMARY KEY" if c.primary_key else (" NOT NULL" if c.not_null else "")
                        print("  %-12s %s%s" % (c.name, c.ctype, flag))
            else:
                print("unknown command: %s" % s)
            continue
        buf.append(line)
        joined = " ".join(buf)
        if ";" in line:
            for stmt in _split_statements(joined):
                try:
                    res = session.execute(stmt)
                    print_result(res)
                except MiniDBError as exc:
                    print("ERROR: %s" % exc)
            buf = []


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="MiniDB REPL")
    ap.add_argument("--db", default=os.environ.get("MINIDB_DIR", "./minidb_data"))
    ap.add_argument("--script", default=None)
    args = ap.parse_args(argv)
    db = Database(args.db)
    session = Session(db)
    if args.script:
        return run_script(session, args.script)
    return repl(session, args.db)


if __name__ == "__main__":
    sys.exit(main())
