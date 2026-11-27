# MiniDB —— 简易数据库管理系统（实验报告2 任务二）

纯 Python 实现的教学用单机 DBMS，无第三方依赖。

## 功能
- 4KB 页式堆表存储（`PageStore`），catalog.json 元数据持久化，原子写盘
- WAL 预写日志（begin/stmt/commit）+ 崩溃重放恢复
- 事务 BEGIN / COMMIT / ROLLBACK（快照隔离）
- 约束：主键、NOT NULL、唯一性
- 哈希索引（CREATE INDEX）与索引查询
- SQL 支持：CREATE TABLE / INSERT / SELECT（列投影、WHERE 等值/大于/小于）/ UPDATE / DELETE / CREATE INDEX / DROP TABLE / SHOW TABLES
- REPL 交互与脚本模式

## 运行
```bash
python -m unittest discover -s tests -v        # 9 个单元测试
python -m minidb.cli --db demo_db --script demo/session.sql
python demo/wal_recovery_demo.py                # WAL 崩溃恢复演示
```

## 目录
- `minidb/engine.py` 存储引擎、WAL、事务、约束、索引
- `minidb/sqlparser.py` SQL 解析
- `minidb/cli.py` REPL / 脚本
- `tests/test_minidb.py` 单元测试
- `demo/` 演示脚本
