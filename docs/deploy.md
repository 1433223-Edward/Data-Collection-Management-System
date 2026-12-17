# 部署、备份与恢复

## 选择环境

单场地低成本方案是在已有的授权内网电脑运行一个 Uvicorn 进程，SQLite 放本机磁盘，学生通过可信 HTTPS 入口访问。2 核 2 GB 可从单进程、小批量导入开始，监测实际峰值，错开批量计算、备份和排班。演示与正式库必须分别初始化。不要将有真实数据的工作目录整体传到服务器，生产部署文件包括 backend、frontend、requirements.txt、Dockerfile、.dockerignore、docker-compose.yml、deployment、scripts/backup.py。不要对工作区根目录启用静态服务器。

## Windows 或 Linux 直接运行

使用 Python 3.12 新建虚拟环境，激活后在项目根目录执行以下命令。

```sh
python -m pip install -r requirements.txt
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --workers 1 --no-access-log
```

第一次启动前先设置环境变量。PowerShell 使用 `$env:ADMIN_PASSWORD = Read-Host -MaskInput`（PowerShell 7），Linux Bash 使用 `read -rsp 'Admin password: ' ADMIN_PASSWORD; export ADMIN_PASSWORD`。初始密码至少 12 位，使用独立强密码。设置 INVITE_CODE、PROJECT_NAME、SITE_NAME，正式环境关闭 DCMS_DEMO，DCMS_DB 默认为 data/live.db。直接启动由进程环境传入配置；Compose 会读取根目录 .env。首次启动完成后清掉初始化密码变量，不影响已有账号。若需内网访问，优先将 HTTPS 反代绑定在指定内网地址，防火墙只放行已授权来源。

## Docker Compose

安装 Linux 容器运行时与 Compose，在项目根目录复制 .env.example 为 .env，仅授予管理员读写权限。在 .env 设置 ADMIN_PASSWORD 和 INVITE_CODE，保持 DCMS_BIND=127.0.0.1、DCMS_PORT=8000。若使用其他端口，同步修改反代上游地址。Compose 固定正式模式，数据在独立命名卷 dcms_live。应用进程 UID/GID 10001，需要卷内 /app/data 可写，不需要 root 权限。新部署执行

```sh
docker compose config --quiet
docker compose up --build -d
docker compose ps
docker compose logs --tail=60 app
curl --fail http://127.0.0.1:8000/
```

浏览器登录后核对场地与角色。初始化密码不会在后续启动时重置账号。升级前备份，保留正在使用的镜像版本与配置。停止用 docker compose stop，保留命名卷，避免使用带 -v 的 down。单进程避免报告任务重复调度及 SQLite 多写入者争用。切换应用版本时保留原库，先在恢复出的副本上验证迁移。当前未做 PostgreSQL 集群适配。

## HTTPS 和前端分离

deployment/dcms.conf 是主机 Nginx 示例，替换域名、证书及私钥路径，检查 nginx -t 后再由管理员重载。证书须受访问设备信任。外部访问只通过受控入口或 VPN，默认无公网暴露。反代转发 HTTP 到本机 8000，关闭包含查询参数的访问日志。客户端只需同一域名，培训视频可用经授权的 HTTPS 地址。真实使用前核实来源域名、访问控制及移动端兼容性。不要将健康检查通过视为权限验证通过。

若单独托管静态前端，复制 frontend 内容到独立目录，在示例配置将 location / 的代理规则改成 location /api/，另设 location / 指向静态目录，使用 index index.html 和 try_files $uri $uri/ /index.html。保留同源 /api/v1/ 前缀。静态目录设置与 backend/main.py 相同的 CSP、X-Frame-Options、Referrer-Policy、nosniff 及 no-store，避免缓存旧的客户端脚本。API 文档另按需在受控内网反代 /docs、/openapi.json。

## SQLite 在线备份与离线恢复

脚本通过 SQLite backup API 读取已提交状态，包括 WAL。输出为独立、已校验完整性与外键的库文件。脚本只创建新文件，不覆盖已有文件，不把附件或工资明文另行导出。快照仍含登录会话、个人数据、工资与库内附件，须按正式数据库保护。外部视频、服务配置及密钥另行安全保管。建议每天备份，异机加密保存，每月用独立环境演练恢复。恢复旧快照前评估回滚期间新增数据，禁止新旧库同时对外写入。

本机示例，日期请换为实际唯一时间戳。

```sh
python scripts/backup.py backup data/live.db backups/live-20261216.db
python scripts/backup.py restore backups/live-20261216.db data/restored.db
```

切换前停止服务。将 DCMS_DB 设为 data/restored.db，启动后核对数据日期、用户、已结算工资和附件；失败则停服切回原路径。正式使用前在隔离状态下清空恢复库 sessions 表，使旧令牌失效。

容器示例使用 Bash，从宿主机标准输入传入备份脚本，镜像中不需要额外工具。切换前用唯一文件名。下面的恢复命令使用宿主机上的备份，因此也可用于新服务器。

```sh
umask 077
mkdir -p backups
docker compose exec -T app python - backup /app/data/live.db /app/data/snapshot-20261216.db < scripts/backup.py
docker compose cp app:/app/data/snapshot-20261216.db backups/live-20261216.db
docker compose stop app
docker compose run --rm -T -v "$PWD/backups:/restore:ro" app python - restore /restore/live-20261216.db /app/data/restored-20261216.db < scripts/backup.py
```

确保容器用户 10001 对待恢复文件与父目录有只读访问权。若需授权，使用受限 ACL，避免改为全员可读。核对后向 .env 写入 DCMS_DB_FILE=restored-20261216.db，执行 docker compose up -d app。后续备份的源路径改为 /app/data/restored-20261216.db。确认异机备份成功后由管理员按保留策略清理卷内历史快照。

## 验证边界

本机 docker compose config --quiet 通过。Docker Desktop 的 Linux 引擎管道当前不可用，未启动引擎，未实测镜像构建、容器健康检查、卷权限、Nginx 配置或证书。tests/test_backup.py 在本机 SQLite 上实测在线 WAL 快照、恢复、目标防覆盖、损坏输入拒绝。生产部署前请在目标环境验证上述流程。

