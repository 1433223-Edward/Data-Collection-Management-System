# 开发约定

## 服务端

Python 3.12，FastAPI 路由在 main.py 统一挂到 /api/v1。新模块独立维护 SQL、服务和测试。数据库结构由 bootstrap.migrate 加载，演示种子按人员、设备、排班、成绩顺序构建。

请求通过 Depends(ctx) 获取已认证上下文。仅公开页面使用 public_ctx。不要从客户端接收权限、项目归属或工资最终金额。权限通过 require 和 c.can 判断，按 c.site 和 c.uid 约束读写及所有关联 ID。rows 与 one 返回字典。变更使用当前请求的连接及事务，敏感操作以 audit 追加对象编号或原因，不记录密码及令牌。

业务日使用 core.today，事件保留时区。排班使用分钟半开区间，成绩使用小时，事件计时使用秒。金额计算集中在 pay_rules.py，持久化为十进制字符串；涉及工资的变更必须覆盖临界值、舍入和已结算快照测试。审核结果更新与事件重传保持幂等。

## 浏览器

app.js 定义菜单、模块和权限提示，业务模块导出 render(page, el)。ui.js 的 api 和 request 处理同源授权与错误。表格、表单和弹窗共享组件，写入用户数据使用 textContent 或 esc。HTML 内容仅通过受控模板或禁用原始 HTML 的 Markdown 渲染器生成。

运行测试见 README。每次发布前以开发环境运行 python scripts/release.py，重新生成字段字典、源代码归档和隔离解压测试。脚本按代码目录和扩展名筛选文件，交付前检查 ZIP 文件清单。严禁把真实资料、日志、凭据或数据库放入源码目录。

