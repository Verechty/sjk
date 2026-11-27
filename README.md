# 大学教务管理系统 —— 三层架构 Web 应用（Docker 封装 + openGauss）

数据库系统原理课程 实验34 小组项目源码。

- 表现层：nginx（静态页面 + `/api` 反向代理，端口 8080）
- 业务逻辑层：Flask + psycopg2（REST API，容器内 5000 端口）
- 数据层：国产数据库 openGauss 6.0.2（数据库 `appdb`，表 student / course / score）
- 部署：docker-compose 一键启动两个容器，后台访问 openGauss

## 目录结构

```
.
├── docker-compose.yml       # 编排：web(nginx) + app(flask)
├── app/
│   ├── app.py               # 业务逻辑层：REST API + DAO（psycopg2）
│   ├── Dockerfile           # python:3.11-slim 镜像
│   └── requirements.txt     # flask==2.3.3, psycopg2-binary==2.9.9
├── web/
│   ├── index.html           # 表现层页面
│   ├── style.css
│   ├── app.js               # 前端逻辑（fetch /api）
│   └── default.conf         # nginx 配置（静态 + 反向代理）
├── db/
│   └── init.sql             # openGauss 建表与初始化数据（8 学生 / 5 课程 / 24 成绩）
└── docs/                    # 运行截图
```

## 快速启动

前置条件：已安装 Docker 与 docker-compose，且可访问一台 openGauss 6.0.2 服务器。

1. 初始化数据库（在 openGauss 上执行）：

```bash
gsql -d postgres -p 26000 -c "CREATE USER app IDENTIFIED BY 'app@ustb2020';"
gsql -d postgres -p 26000 -c "CREATE DATABASE appdb OWNER app;"
gsql -d appdb -p 26000 -U app -W 'app@ustb2020' -f db/init.sql
```

如需兼容 psycopg2（openGauss 默认 sha256 认证），可改用 md5：

```bash
su - omm -c "gs_guc set -N all -I all -c 'password_encryption_type=1' && gs_om -t restart"
```

2. 修改 `docker-compose.yml` 中 `app` 服务的 `DB_HOST` 为实际 openGauss 服务器 IP。

3. 构建并启动：

```bash
docker-compose build
docker-compose up -d
```

4. 浏览器访问 `http://<服务器IP>:8080`。

## 接口清单

| 方法 | 路径 | 说明 |
| ---- | ---- | ---- |
| GET | /api/health | 数据库连接与版本 |
| GET | /api/students | 学生列表（含选课数、平均分） |
| GET | /api/students/&lt;sno&gt; | 学生成绩单（GPA、学分、各课成绩） |
| GET | /api/courses/stats | 课程成绩统计 |
| POST | /api/students | 新增学生 |

## 运行截图

![首页](docs/exp34_01_frontend_home.png)
![成绩单](docs/exp34_05_frontend_detail.png)
![Docker 容器](docs/exp34_02_docker_containers.png)

## 小组分工

| 角色 | 负责模块 |
| ---- | ---- |
| 组长 | 业务逻辑层与后端 REST API、整体联调 |
| 组员A | 表示层（页面/样式/交互）与 nginx 反向代理 |
| 组员B | 数据库设计、Docker 镜像与编排部署 |

课程实验34 小组项目