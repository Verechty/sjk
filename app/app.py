# -*- coding: utf-8 -*-
"""业务逻辑层：Flask REST API + 数据访问层(DAO)。"""
import os
import psycopg2
import psycopg2.extras
from flask import Flask, jsonify, request

app = Flask(__name__)

DB_CONF = dict(
    host=os.environ.get("DB_HOST", "192.168.100.31"),
    port=int(os.environ.get("DB_PORT", "26000")),
    dbname=os.environ.get("DB_NAME", "appdb"),
    user=os.environ.get("DB_USER", "app"),
    password=os.environ.get("DB_PASS", "app@ustb2020"),
    connect_timeout=5,
)


def get_conn():
    conn = psycopg2.connect(**DB_CONF)
    conn.set_client_encoding("UTF8")
    return conn


def query(sql, args=None, one=False):
    conn = get_conn()
    try:
        cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        cur.execute(sql, args or ())
        rows = cur.fetchall()
        cur.close()
        return rows[0] if one and rows else (None if one else rows)
    finally:
        conn.close()


# ---------- 数据访问层(DAO) ----------
def dao_students():
    return query(
        """select s.sno, s.sname, s.sex, s.age, s.dept,
                  count(sc.cno)                        as course_cnt,
                  coalesce(round(avg(sc.grade), 1), 0) as avg_grade
             from student s left join score sc on sc.sno = s.sno
            group by s.sno, s.sname, s.sex, s.age, s.dept
            order by s.sno"""
    )


def dao_student_detail(sno):
    stu = query("select sno, sname, sex, age, dept from student where sno=%s", (sno,), one=True)
    if not stu:
        return None
    scores = query(
        """select sc.cno, c.cname, c.credit, sc.grade
             from score sc join course c on c.cno = sc.cno
            where sc.sno=%s order by sc.cno""",
        (sno,),
    )
    total_credit = sum(float(r["credit"]) for r in scores if float(r["grade"]) >= 60)
    total_grade = sum(float(r["credit"]) * float(r["grade"]) for r in scores)
    all_credit = sum(float(r["credit"]) for r in scores) or 1.0
    stu["scores"] = scores
    stu["gpa"] = round(total_grade / all_credit / 20.0, 3)  # 100 分制→4.0 制近似
    stu["passed_credit"] = round(total_credit, 1)
    return stu


def dao_course_stats():
    return query(
        """select c.cno, c.cname, c.credit,
                  count(sc.sno)             as stu_cnt,
                  round(avg(sc.grade), 1)   as avg_grade,
                  max(sc.grade)             as max_grade,
                  min(sc.grade)             as min_grade
             from course c left join score sc on sc.cno = c.cno
            group by c.cno, c.cname, c.credit
            order by c.cno"""
    )


# ---------- 业务逻辑层(接口) ----------
@app.get("/api/health")
def health():
    try:
        ver = query("select version() as v", one=True)["v"]
        # version() 形如 "(openGauss 6.0.2 build ...)"，取 "openGauss x.y.z"
        import re

        m = re.search(r"(openGauss)\s+([0-9][0-9.]*)", ver)
        db = ("%s %s" % (m.group(1), m.group(2))) if m else ver.split("(")[-1].split(" ")[0]
        return jsonify(status="ok", database=db)
    except Exception as e:  # pragma: no cover
        return jsonify(status="error", error=str(e)), 500


@app.get("/api/students")
def students():
    return jsonify(data=dao_students())


@app.get("/api/students/<sno>")
def student_detail(sno):
    data = dao_student_detail(sno)
    if data is None:
        return jsonify(error="student not found"), 404
    return jsonify(data=data)


@app.get("/api/courses/stats")
def course_stats():
    return jsonify(data=dao_course_stats())


@app.post("/api/students")
def add_student():
    body = request.get_json(silent=True) or {}
    for k in ("sno", "sname", "sex", "age", "dept"):
        if k not in body:
            return jsonify(error="missing field: %s" % k), 400
    conn = get_conn()
    try:
        cur = conn.cursor()
        cur.execute(
            "insert into student(sno,sname,sex,age,dept) values (%s,%s,%s,%s,%s)",
            (body["sno"], body["sname"], body["sex"], int(body["age"]), body["dept"]),
        )
        conn.commit()
        return jsonify(status="created", sno=body["sno"]), 201
    except Exception as e:
        conn.rollback()
        return jsonify(error=str(e)), 400
    finally:
        conn.close()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
