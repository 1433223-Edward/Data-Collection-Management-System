# 数据库与业务规则

SQLite WAL，schema 版本 1。`backend/bootstrap.py` 的 migrate 按文件名运行 `backend/*.sql` 幂等建表与索引，拒绝更高版本数据库。首次初始化与演示数据在一个事务中。每个连接启用外键；变更以 BEGIN IMMEDIATE 串行化，异常回滚。操作记录与业务提交同事务。时间戳使用 ISO 8601 上海时区，登录到期用 Unix 秒。写入前核对当前场地，用户、设备等使用全库整数主键。重复运行启动脚本不重复造数。备份恢复见 deploy.md。

~~~mermaid
erDiagram
 projects ||--o{ sites : owns
 sites ||--o{ users : scopes
 sites ||--o{ devices : hosts
 sites ||--o{ tasks : assigns
 users ||--o| applications : applies
 users ||--o{ progress : learns
 courses ||--o{ progress : version
 users ||--o{ exams : attempts
 users ||--o{ practical : assessment
 users ||--o| referrals : referred
 users ||--o{ rewards : receives
 users ||--o{ availability : offers
 users ||--o{ shifts : scheduled
 devices ||--o{ shifts : reserves
 tasks ||--o{ shifts : requests
 shifts ||--o| attendance : confirms
 devices ||--o{ events : records
 devices ||--o{ maintenance : blocked
 devices ||--o{ assets : pairs
 assets ||--o{ asset_movements : traces
 import_batches ||--o{ import_entries : archives
 users ||--o{ quality : produces
 users ||--o{ payroll : earns
 payroll ||--o| payroll_settlements : locks
 payroll ||--o{ payroll_adjustments : adjusts
 feedback ||--o{ replies : responds
 sites ||--o{ documents : stores
 sites ||--o{ reports : archives
~~~

## 字典与约束

| 模块 | 数据字典 |
|---|---|
| core.sql | projects、sites 为隔离边界。users 存角色、资格、技能、唯一推荐码、带教关联和 scrypt 密码散列。settings 以场地与 key 为联合主键，保存授权、业务参数与品牌。sessions 仅存令牌摘要和失效秒数。attempts 为限流窗口。audit 为操作流水，notifications 为站内信，files 保存受控内容 |
| people.sql | applications 扩展报名资料。history 追踪状态、操作人、原因。referrals 每位新人一个推荐人。rewards 按新人、阶段和受益人唯一。courses 为独立可排序章节，progress 按人员、章节、版本唯一。questions 保存题库，exams 记录随机题面、作答快照和成绩，practical 为验收清单。feedback、replies 为问题与回复，versions 保存修改前内容 |
| plan.sql | plan_days 为单日模板及默认值。availability 为分钟区间和偏好。shifts 同时保存人员、主机、任务、物料、锁定、紧缺快照和确认。attendance 以 shift_id 唯一。plan_requests、plan_offers 为请假、调班和补位。plan_runs 保留优化状态和方案 |
| ops.sql | devices、maintenance 为主机与维护时间，assets 统一管理手套和可复用套件，asset_movements 记录流向与库存增减，glove_history 为换件双人确认，inventory_checks 保存盘点快照。tasks 包含场景、设备、技能及套件需求。task_assignments 为个人任务。events 按场地和 event_id 唯一，按 session_id 与时间还原录制和上传 |
| pay.sql | import_batches 保留文件摘要和原件，import_entries 为人日分组，device_imports 为主机对照。quality 保存成绩与精确字符串。payroll_rules 保存制度和生效日。payroll 每人每日一行，snapshot 保存来源、规则和计算结果。payroll_history、payroll_adjustments、payroll_settlements 为历史版本、调整和不可重复的结算 |
| insights.sql | documents 存目录、权限、关联课程及发布状态。reports 以场地、类型和截止日唯一，snapshot 存当期与上期指标、任务及问题来源 |
| xdata.sql | xdata_batches 按场地、源、场景隔离，保存截止时间、报表、校验值、前批次和导入关联。xdata_pages 留存每次统计查询的参数、响应字节和摘要。xdata_links 保存人员、任务、设备映射的有效期与撤销时间。云端外部编号为文本，quality.precise.ms 保存原始整数毫秒，按人日合计后换算小时 |

业务字段使用小时、分钟、秒三种单位，分别对应成绩、排班、生产事件区间，切勿直接相加。实际计薪读取精确十进制字符串，分析图表可用浮点聚合。角色权限为配置映射，试卷、规则和历史版本使用 JSON 快照。没有独立微服务、外部缓存或数据库服务器。表结构逐字段清单见 [schema.md](schema.md)。

