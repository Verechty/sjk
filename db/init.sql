-- 实验34 三层架构 Web 应用 数据库初始化脚本（openGauss 6.0.2）
-- 数据库：appdb  用户：app / app@ustb2020
DROP TABLE IF EXISTS score;
DROP TABLE IF EXISTS course;
DROP TABLE IF EXISTS student;

CREATE TABLE student (
    sno   CHAR(8)      PRIMARY KEY,
    sname VARCHAR(60)  NOT NULL,
    sex   VARCHAR(6)    CHECK (sex IN ('男','女')),
    age   INT          CHECK (age BETWEEN 15 AND 60),
    dept  VARCHAR(60)  NOT NULL
);

CREATE TABLE course (
    cno    CHAR(4)       PRIMARY KEY,
    cname  VARCHAR(120)  NOT NULL,
    credit NUMERIC(3,1)  CHECK (credit > 0)
);

CREATE TABLE score (
    sno   CHAR(8)      NOT NULL REFERENCES student(sno) ON DELETE CASCADE,
    cno   CHAR(4)      NOT NULL REFERENCES course(cno)  ON DELETE CASCADE,
    grade NUMERIC(5,1) NOT NULL CHECK (grade BETWEEN 0 AND 100),
    PRIMARY KEY (sno, cno)
);

INSERT INTO student VALUES
 ('20240101','张伟','男',19,'计算机科学与技术'),
 ('20240102','李娜','女',18,'计算机科学与技术'),
 ('20240103','王强','男',20,'软件工程'),
 ('20240104','赵敏','女',19,'软件工程'),
 ('20240105','刘洋','男',18,'人工智能'),
 ('20240106','陈静','女',20,'人工智能'),
 ('20240107','孙磊','男',19,'网络工程'),
 ('20240108','周雯','女',18,'网络工程');

INSERT INTO course VALUES
 ('C001','数据库系统原理',4.0),
 ('C002','数据结构',4.0),
 ('C003','操作系统',3.5),
 ('C004','计算机网络',3.0),
 ('C005','软件工程',2.5);

INSERT INTO score VALUES
 ('20240101','C001',92.0), ('20240101','C002',88.0), ('20240101','C003',85.0),
 ('20240102','C001',95.0), ('20240102','C002',91.0), ('20240102','C004',89.0),
 ('20240103','C001',78.0), ('20240103','C003',72.0), ('20240103','C005',80.0),
 ('20240104','C001',86.0), ('20240104','C002',84.0), ('20240104','C005',90.0),
 ('20240105','C001',66.0), ('20240105','C002',58.0), ('20240105','C004',75.0),
 ('20240106','C001',88.0), ('20240106','C003',82.0), ('20240106','C004',79.0),
 ('20240107','C001',74.0), ('20240107','C002',81.0), ('20240107','C005',77.0),
 ('20240108','C001',90.0), ('20240108','C002',87.0), ('20240108','C004',85.0);


