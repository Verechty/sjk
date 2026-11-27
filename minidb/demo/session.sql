-- MiniDB 演示脚本：覆盖建表、插入、查询、更新、删除、索引与事务回滚
CREATE TABLE student (sno CHAR(8) PRIMARY KEY, sname VARCHAR(20) NOT NULL, age INT, dept VARCHAR(30));
INSERT INTO student (sno, sname, age, dept) VALUES ('20240101', '张伟', 19, '计算机科学与技术'), ('20240102', '李娜', 18, '计算机科学与技术'), ('20240103', '王强', 20, '软件工程');
SELECT * FROM student;
SELECT sname, age FROM student WHERE dept = '计算机科学与技术';
UPDATE student SET age = 20 WHERE sno = '20240101';
SELECT sno, sname, age FROM student WHERE sno = '20240101';
CREATE INDEX idx_student_dept ON student (dept);
SELECT sno, sname FROM student WHERE dept = '软件工程';
BEGIN;
DELETE FROM student WHERE sno = '20240102';
SELECT * FROM student;
ROLLBACK;
SELECT * FROM student;
INSERT INTO student (sno, sname, age, dept) VALUES ('20240101', '重复学号', 19, '软件工程');
SHOW TABLES;
