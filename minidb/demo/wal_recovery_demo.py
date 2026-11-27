"""MiniDB WAL 崩溃恢复演示。

流程：
    1) 新建数据库，建表并写入 1 行（自动提交，已落盘）；
    2) 开启事务写入第 2 行，WAL 中已有 begin/stmt/commit 记录，但故意不把数据页落盘（模拟写 WAL 后进程崩溃）；
    3) 重新打开数据库，引擎在启动时重放 WAL 中「已提交」的事务，第 2 行被恢复。
"""
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from minidb.cli import Session, format_result  # noqa: E402
from minidb.engine import Database, MiniDBError  # noqa: E402

DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_wal_demo_data")


def show(title, res):
    print("==", title)
    out = format_result(res)
    if out:
        print(out)


def main():
    shutil.rmtree(DIR, ignore_errors=True)
    db = Database(DIR)
    s = Session(db)
    s.execute("CREATE TABLE account (id INT PRIMARY KEY, name VARCHAR(20), balance INT)")
    s.execute("INSERT INTO account VALUES (1, 'Alice', 1000)")
    show("初始数据（自动提交，已落盘）", s.execute("SELECT * FROM account"))

    txn = db.begin()
    try:
        db._execute_direct("INSERT INTO account VALUES (2, 'Bob', 500)")
        txn.log("INSERT INTO account VALUES (2, 'Bob', 500)")
        # 模拟：WAL 已写入并 fsync，但数据页尚未落盘时进程崩溃
        txn.commit(crash_after_wal=True)
    except MiniDBError as exc:
        print("== 模拟崩溃：%s（WAL 中 commit 记录已持久化，数据页未落盘）" % exc)

    print("== 重新打开数据库（启动时重放 WAL）")
    db2 = Database(DIR)
    s2 = Session(db2)
    show("恢复后的数据", s2.execute("SELECT * FROM account"))
    wal = os.path.join(DIR, "wal.log")
    print("== WAL 文件在恢复后已清空：", not os.path.exists(wal))


if __name__ == "__main__":
    main()
