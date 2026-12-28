# DCMS · 触觉数据采集综合运营管理平台

> **公开演示分支 · 2026-12-28**
> 对齐新版运营界面、报名、培训、排班和计薪功能。学习内容及测验是虚构的「星桥图书馆」示例，仅供演示和自动化测试。项目介绍与工资试算用于界面演示，不构成招募或薪酬承诺。
>
> 本分支不包含生产库、人员记录、真实考试题目和答案、媒体文件、群二维码、凭据或交接材料。不要用本分支覆盖生产环境。请在隔离目录使用空白数据库或合成样例验证，切勿接入现场数据与外部业务服务。

面向洛阳采集现场，围绕严格通过时长和每严格小时人力成本管理报名、培训、排班、设备、成绩、工资和复盘。中文界面，上海业务日。只接收业务事件、培训素材和统计文件，原始采集视频留在原采集系统。

## XData 云端数据

本机已启用云端工作库时，双击 `start.cmd` 直接打开服务，访问[运营总览](http://127.0.0.1:8000/#overview)。总览、分析、生产、质检和报告按已核对的 XData 采集日快照在本地计算。新拉取的采集日数据按日更新。原演示库、云端快照和本机管理数据分别保存。使用与回退步骤见[云端工作库](docs/xdata.md)。

### 独立演示环境

在演示版打开[登录云平台 · 拉取与导出](http://127.0.0.1:8000/#xdata?cloud)，用 XData 预发布账号登录，选择场景和日期。可以直接下载合并 CSV、按日 ZIP，或点击「拉取并分析」后在每日汇总中勾选部分日期导出。预发布数据按场景独立保存，不参与演示工资。

已有预发布统计账号可双击 [test-xdata.cmd](test-xdata.cmd) 测试一天的授权数据。工具自动列出可读场景，不写入 DCMS 数据库。

登录后打开[云端数据](http://127.0.0.1:8000/#xdata)。演示库可同步 `analytic-site` 提供的两天合成数据，查看设备人员贡献、任务、采集员、筛选员、试算及原表下载。正式库支持授权后从云平台只读拉取。核实人员、设备和任务映射并确认后，可将采集日成绩交给原工资流程。详见[接入配置与复核步骤](docs/xdata.md)。

## 本机快速开始

使用 Python 3.12。在当前 Windows 工作区直接双击 `start.cmd`，或执行下方命令。若端口已有本次启动的演示服务，直接访问即可。

~~~powershell
.\start.cmd
~~~

首次安装需要可访问 Python 包源。Linux 可运行 `sh start.sh`。手动安装方式如下，Windows 将 `.venv/bin/python` 换为 `.venv\Scripts\python.exe`。

~~~sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python scripts/start.py
~~~

- 前端和后端同源 [http://127.0.0.1:8000](http://127.0.0.1:8000)，[报名页](http://127.0.0.1:8000/#apply)，[公开试算](http://127.0.0.1:8000/#simulator)。
- [交互式接口文档](http://127.0.0.1:8000/docs) 及 [OpenAPI JSON](http://127.0.0.1:8000/openapi.json)。Swagger 界面资源可能需外网，业务页面无需 CDN。接口前缀 `/api/v1`。
- 检测到本机云端工作库时默认打开该工作库，否则初始化 `data/demo.db`，演示只绑定回环地址。在手机打开回环地址会指向手机自己。请按[部署手册](docs/deploy.md)建立独立内网正式库与 HTTPS 入口。
- 停服用 Ctrl+C。重启保留数据。**只在确定丢弃演示数据时**，停服后运行 `python scripts/start.py --clear-demo`，再次启动重建。若无活跃环境，使用虚拟环境中的 python。
- 端口被占用可指定 `python scripts/start.py --port 8080`。

### 演示账号与工作路径

用 `python scripts/start.py --demo` 启动隔离演示库。新建演示库的演示密码为 `Demo12345`，请勿录入真实资料。现场账号使用各自的密码。

| 演示入口 | 用途 |
|---|---|
| 未登录的访客 | 看项目、试算报酬，开放报名后看视频、答题、联系领班 |
| s01 至 s30 | 采集员，建议先用 s01 |
| lead / lead2 | 领班，默认仅 lead 可以排班 |
| owner | 只读系统管理员 |
| admin | 原始系统管理员，管理全站、报名及账号 |

独立设备上报服务使用技术账号 collector，不能作为人员身份开通。河南云端工作库使用已同步的真实数据，空演示库不包含这些数据。现场的开通账号、七天选班、排班授权与计薪流程见[河南现场使用指南](docs/field-guide.md)、[采集员手机说明](docs/student.md)和[设备更换与寿命](docs/device-life.md)。

## 架构与目录

模块化单体，FastAPI + SQLite WAL + 浏览器原生 ES 模块、CSS、SVG。页面按角色路由，单进程同源托管。没有 Node 构建和 Redis 运行依赖。`backend/core.py` 负责认证、事务、权限和文件访问，`*.sql` 为首次建库迁移，`people/training` 管理人员，`plan*` 使用 OR-Tools CP-SAT，`ops*` 处理设备与事件，`pay*` 使用 Decimal，`analytics/insights/integrations` 负责统计与报告。`frontend/` 保持对应模块边界，`collector/` 可单独运行，`scripts/` 提供启动、备份、离线构建和浏览器验收。详见[数据库设计与 ER 图](docs/database.md)、[接口说明](docs/api.md)和[验收记录与限制](docs/acceptance.md)。

## 正式库、部署与备份

正式模式用 `python scripts/start.py --live`，首次启动前通过进程环境设置 `ADMIN_PASSWORD`（至少 12 位）、`SITE_NAME`、`PROJECT_NAME`。默认 `data/live.db`。默认关闭报名，由原始 admin 在报名设置中配置视频和联系方式后开启。首次启动后移除初始化密码环境变量。正式模式不启用演示账号。可用不同的 ADMIN_USER、项目名、场地名、强密码运行 `python -m backend.bootstrap --new-site` 增加独立项目及场地。账号全库唯一，报名链接需带 `#apply?site=场地编号`。

Linux 服务器复制 `.env.example` 为 `.env` 并配置，执行 `docker compose up -d --build`，使用 `deployment/dcms.conf` 配置 HTTPS 反代。默认绑定回环，禁止以项目根目录作为网站目录。备份用 `python scripts/backup.py backup data/live.db backups/live.db`，恢复到新文件用 `python scripts/backup.py restore backups/live.db data/restored.db`，停服后将 DCMS_DB 指向验证后的副本。容器数据卷、环境隔离与恢复见[详细步骤](docs/deploy.md)。

飞书默认模拟。正式服务用环境变量 `FEISHU_LIVE=1`、`FEISHU_APP_ID`、`FEISHU_APP_SECRET`，按需设置 `FEISHU_SPACE`、`FEISHU_PARENT`。模型填写 OpenAI 兼容的完整 chat completions 地址 `LLM_ENDPOINT`、`LLM_KEY` 和 `LLM_MODEL`。模型只在点击分析建议时接收汇总，不生成工资或指标。无模型时使用确定性模板。未启用真实群通知。

## 测试

在 Python 3.12 虚拟环境执行。无 Edge 时设 `DCMS_BROWSER` 为兼容 Chromium 可执行文件路径。在线联测会临时启动仅本机可见的隔离服务，不访问现有库。

~~~sh
python -m pip install -r requirements-dev.txt
python -m pytest -q
python scripts/browser.py
python scripts/check_static.py
python -m tests.ops_browser
python -m collector.stereo --frames 30 --calibration collector/calibration.example.json
docker compose config --quiet
~~~
