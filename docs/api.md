# 接口说明

## 工作库组合筛选

`POST /api/v1/analytics/filter` 读取云端采集日的本地快照。请求体包含日期范围 `start`、`end`。可选的 `task_id`、`device_id`、`user_id` 和 `day` 均为字符串数组，空数组表示本栏不限。日期必须在范围内。各栏内部取并集，跨栏在同一行任务贡献上取交集。人员条件需 pay 权限。结果内 `choices` 和 `syncedDates` 表示全区间可选项，`matchedRows` 表示匹配贡献行数，其余汇总均按已选条件重算。

## 本机预发布连接

以下路径相对 `/api/v1/cloud`。须同时满足本机演示模式和 DCMS 的 `xdata` 权限。每个 DCMS 会话单独绑定上游会话，HTTP 428 时需重新登录 XData。浏览器不能指定上游地址。

|方法与路径|用途|
|---|---|
|POST /login|传 username、password，返回可读 scenes，不返回上游 Cookie|
|GET /status、POST /logout|查询授权场景或解除当前连接|
|GET /{scene}/history、GET /{scene}/batch/{bid}|查看独立归档最近 100 条记录、明细、对账变化及请求摘要|
|POST /{scene}/sync|传 start、end、basis，支持可选 cutoff，按天拉取并保存对账批次|
|POST /{scene}/export|传 start、end、basis、kind、daily，选传 batch 锁定截止时间。daily 为 true 时返回每日一个 CSV 的 ZIP，否则返回区间 CSV|

## XData 接口

以下均相对 `/api/v1`，使用 DCMS 登录令牌。所有操作检查场地和 `xdata` 权限，绑定、撤回、试算和导入还检查 `pay`。参阅[接入说明](xdata.md)。

|方法与路径|参数与结果|
|---|---|
|GET /xdata|返回 mode（off、sample 或 live），启用后返回授权场景和最近 100 批|
|POST /xdata/sync|start、end、basis（captured 或 uploaded）、可选 cutoff。成功返回批次 id，重复时返回 duplicate。拉取对账失败可返回带 error 的留档批次，须检查该字段|
|GET /xdata/{bid}|报表、合计、任务拆分、请求摘要和变化。有工资权限时附映射及未导入批次的 review|
|POST /xdata/{bid}/links|kind（collectors、tasks 或 collection-clients）、external 字符串、local_id 整数、start 和 end|
|POST /xdata/links/{lid}/revoke|撤回映射，保留已导入批次快照|
|POST /xdata/{bid}/trial|对象键为任务 ID，值为每小时整数分，返回按身份汇总的舍入前分子、分值、明细和异常|
|POST /xdata/{bid}/import|confirm 为 true，token 取最新 review.token。若有未归属需 exclude_orphans 为 true，覆盖时需 replace 为 true。返回成绩批次|
|POST /xdata/{bid}/export/{kind}|kind 取 tasks、collectors、collection-clients、contributions、screeners。默认 CSV，查询参数 daily=true 返回按日 ZIP|

## 通用约定与业务接口

服务入口 `/api/v1`，同源调用。`/docs` 提供交互操作，`/openapi.json` 为实际运行契约。默认 GET 读取、POST 提交。JSON 成功响应为业务对象或列表，失败返回 `{"detail":"中文说明"}`。401 表示会话失效，403 表示权限不足，409 表示唯一性或并发冲突，422 表示字段错误，429 表示限流。日期为上海业务日 YYYY-MM-DD，排班分钟从 0 开始，结束不含端点。工资为元字符串。

~~~powershell
$base = 'http://127.0.0.1:8000/api/v1'
$session = Invoke-RestMethod "$base/auth/login" -Method Post -ContentType application/json -Body '{"username":"admin","password":"Demo12345"}'
$headers = @{Authorization="Bearer $($session.token)"}
Invoke-RestMethod "$base/auth/me" -Headers $headers
Invoke-RestMethod "$base/schedules?day=2026-12-17" -Headers $headers
~~~

在 Swagger 点 Authorize 只填 token。认证以账号所属场地为准，不接受客户端切换项目。以下路径省略统一前缀。

| 资源 | 读写约定 |
|---|---|
| auth/login、auth/me、auth/password、auth/logout | 登录、读取身份与权限、修改密码、注销，登录频率按来源限制 |
| applications/public、applications | GET 公开信息。旧 POST /applications 已停用并返回 410 |
| recruit、recruit/register | GET 当前介绍和开放标志。新版 POST 注册带 site_id 查询参数，正文含 username、name、password、contact，可附 school、availability。返回仅供本人登录的 token |
| recruit/state、recruit/visit | 本人 GET 最新进度、未交试卷与历史成绩，当前轮次通过后才返回联络方式和有效群码。POST 记录访问 |
| recruit/exams、recruit/exams/{id} | POST 确认学习 watched=true 领取或续答，POST 按题号提交选项原文数组，重复提交同一试卷仅返回状态 |
| recruit/roster、recruit/roster/{uid} | GET 本场地名单。POST 确认入群、安排实操或实操通过，最后一步仅原始管理员可按 checks 逐项验收 |
| recruit/onboarding | GET 读取当前配置及修订号，POST 带 revision 保存。首次启用、考核规则、重训和开关限原始管理员。领班可维护资料和群码。expires 是北京时间当日零点失效 |
| users、users/{id} | 管理员建档需 role 和 reason。POST 单人审核可传 status、mentor、skills、reason。改推荐关系传 referrer 和 reason |
| training、training/{id}/progress、training/practical | 课程读写、版本进度、实操验收。进度传 version、seconds、done。验收传 user_id、八个中文检查项布尔值和 note |
| files、files/{key} | multipart 字段 file，scope 为 training、knowledge 或 private。取回需带身份 |
| exams、exams/questions、exams/{id} | POST 生成试卷，维护题目，按题号提交选项原文数组。GET 已交卷考试错题 |
| referrals、referrals/{id} | GET 关系与奖励，POST 奖励状态 |
| availability、schedules、attendance | 按 day 读工作台和周意愿，POST 意愿 slots，生成、手排、发布、确认、审批、到场见排班手册 |
| devices、tasks、assets、inventory | 主机、维护、任务、分配、资产流转和盘点，具体 Pydantic 字段见 OpenAPI |
| events、production、uploads | POST 单事件或最多 200 条，GET 主机事件、当日状态、上传回执，样例见 collector/example.jsonl |
| quality、imports、imports/devices | 查询成绩与批次。POST multipart 传 file、mapping（JSON 字符串）、commit（默认 false 预览），撤销用 imports/{id}/revoke |
| payroll、payroll/export、payroll/history/{id} | 可按 user_id、start、end 查询；导出 XLSX 在 content 的 Base64 中，普通用户只能查本人 |
| payroll/public、payroll/simulate、payroll/curve | 学生页在 public 使用 student=true，只取费率。试算传 kind、holiday 布尔值。按分钟传 uploaded_minutes、rate 或 passed_minutes 二选一、可选 gap_minutes。多段另传 minutes。兼容旧小时字段 uploaded、rate、gap，禁止混用两套单位。curve 需薪资权限 |
| payroll/rules、payroll/replay、payroll/recalculate、payroll/action | 版本配置、回放、重算、事务确认与结算。action 传 ids 数组和 confirm 或 settle |
| analytics | start、end 必填。可选 user_id、device_id、glove、task_id、kind、version、review，多数数据按当前场地汇总 |
| reports、reports/{id} | 生成传 kind、end；列表支持 limit、offset。提交 body 更新，explain 或 publish 为显式动作 |
| knowledge、knowledge/preview、knowledge/sync | 文档读写、Markdown 安全预览、读取指定飞书链接到草稿 |
| feedback、notifications、settings | 工单、消息和设置。设置仅限授权账号，角色映射仅系统管理员可改 |

表格分页、排序和通用筛选在浏览器执行，部分查询额外按日期和人员在服务端过滤。避免一次读取超长时间范围。写入采用请求事务，业务幂等按事件编号、班次、奖励阶段、导入摘要、结算主单及报告周期控制。考勤、工资、库存和正式考试不依赖浏览器防重。

