"""MiniDB 单元测试（unittest）。

运行：python -m unittest discover -s tests -v
覆盖：DDL/DML/SELECT、主键约束、事务 ROLLBACK/COMMIT、WAL 崩溃恢复、索引。
"""
from __future__ import annotations

import os
import shutil
import tempfile
import unittest

import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from minidb.engine import Database, MiniDBError  # noqa: E402
from minidb.cli import Session, format_result  # noqa: E402


class MiniDBTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="minidb_test_")
        self.db = Database(self.dir)
        self.session = Session(self.db)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def run_sql(self, sql):
        return self.session.execute(sql)

    def test_create_table_and_insert_select(self):
        self.run_sql("CREATE TABLE student (id INT PRIMARY KEY, name VARCHAR(20) NOT NULL, age INT)")
        res = self.run_sql("INSERT INTO student (id, name, age) VALUES (1, '张三', 19), (2, '李四', 20)")
        self.assertEqual(res["affected"], 2)
        res = self.run_sql("SELECT * FROM student")
        self.assertEqual(res["affected"], 2)
        self.assertEqual([r["name"] for r in res["rows"]], ["张三", "李四"])
        res = self.run_sql("SELECT name FROM student WHERE id = 2")
        self.assertEqual(res["rows"][0]["name"], "李四")

    def test_primary_key_conflict(self):
        self.run_sql("CREATE TABLE t (id INT PRIMARY KEY, v VARCHAR(10))")
        self.run_sql("INSERT INTO t VALUES (1, 'a')")
        with self.assertRaises(MiniDBError) as ctx:
            self.run_sql("INSERT INTO t VALUES (1, 'b')")
        self.assertIn("duplicate key", str(ctx.exception))

    def test_not_null(self):
        self.run_sql("CREATE TABLE t (id INT PRIMARY KEY, v VARCHAR(10) NOT NULL)")
        with self.assertRaises(MiniDBError) as ctx:
            self.run_sql("INSERT INTO t (id) VALUES (1)")
        self.assertIn("cannot be NULL", str(ctx.exception))

    def test_update_delete(self):
        self.run_sql("CREATE TABLE t (id INT PRIMARY KEY, v INT)")
        self.run_sql("INSERT INTO t VALUES (1, 10), (2, 20)")
        self.assertEqual(self.run_sql("UPDATE t SET v = 99 WHERE id = 1")["affected"], 1)
        self.assertEqual(self.run_sql("SELECT * FROM t WHERE id = 1")["rows"][0]["v"], 99)
        self.assertEqual(self.run_sql("DELETE FROM t WHERE id = 2")["affected"], 1)
        self.assertEqual(self.run_sql("SELECT * FROM t")["affected"], 1)

    def test_transaction_rollback(self):
        self.run_sql("CREATE TABLE t (id INT PRIMARY KEY, v INT)")
        self.run_sql("BEGIN")
        self.run_sql("INSERT INTO t VALUES (1, 100)")
        self.run_sql("ROLLBACK")
        self.assertEqual(self.run_sql("SELECT * FROM t")["affected"], 0)

    def test_transaction_commit_persists(self):
        self.run_sql("CREATE TABLE t (id INT PRIMARY KEY, v INT)")
        self.run_sql("BEGIN")
        self.run_sql("INSERT INTO t VALUES (1, 100)")
        self.run_sql("COMMIT")
        db2 = Database(self.dir)
        res = Session(db2).execute("SELECT * FROM t")
        self.assertEqual(res["affected"], 1)

    def test_wal_crash_recovery(self):
        """写 WAL 后模拟崩溃（不落盘），重新打开数据库时应通过 WAL 重放恢复数据。"""
        self.run_sql("CREATE TABLE t (id INT PRIMARY KEY, v INT)")
        self.run_sql("INSERT INTO t VALUES (1, 7)")
        txn = self.db.begin()
        self.db._execute_direct("INSERT INTO t VALUES (2, 8)")
        txn.log("INSERT INTO t VALUES (2, 8)")
        with self.assertRaises(MiniDBError):
            txn.commit(crash_after_wal=True)
        # 模拟进程崩溃后重启：新的 Database 实例应重放已提交事务
        db2 = Database(self.dir)
        res = Session(db2).execute("SELECT * FROM t")
        self.assertEqual(res["affected"], 2)
        self.assertEqual(sorted(r["id"] for r in res["rows"]), [1, 2])

    def test_index_lookup(self):
        self.run_sql("CREATE TABLE t (id INT PRIMARY KEY, name VARCHAR(20))")
        for i in range(50):
            self.run_sql("INSERT INTO t VALUES (%d, 'n%d')" % (i, i))
        self.run_sql("CREATE INDEX idx_name ON t (name)")
        table = self.db.tables["t"]
        self.assertIn("idx_name", table.indexes)
        self.assertEqual(len(table.index_data["idx_name"]["n7"]), 1)
        res = self.run_sql("SELECT * FROM t WHERE name = 'n7'")
        self.assertEqual(res["rows"][0]["id"], 7)

    def test_format_result(self):
        self.run_sql("CREATE TABLE t (id INT, v INT)")
        res = self.run_sql("INSERT INTO t VALUES (1, 2)")
        self.assertEqual(format_result(res), "INSERT 0 1")


if __name__ == "__main__":
    unittest.main(verbosity=2)
