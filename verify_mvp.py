# 导入 JSON 输出模块。
import json
# 导入临时目录工具。
import tempfile
# 导入路径处理工具。
from pathlib import Path
# 导入 FastAPI 测试客户端。
from fastapi.testclient import TestClient
# 导入服务应用实例。
from src import app as app_module
# 绑定应用对象。
app = app_module.app
# 将验证用数据库放在临时目录，避免把验证记录留在日常本地数据中。
temporary_storage = tempfile.TemporaryDirectory(prefix=".verify-review-", dir=Path(__file__).resolve().parent)
# 使用独立临时 SQLite 文件验证审核状态流。
app_module.REVIEW_DB = Path(temporary_storage.name) / "reviews.sqlite3"
# 初始化临时审核数据库表结构。
app_module.initialize_review_store(app_module.REVIEW_DB)
# 禁用外部模型访问，让验证脚本可离线、快速、稳定地运行。
app_module.CONFIG["llm"]["base_url"] = ""
# 同时清空模型名，确保进入明确的检索降级路径。
app_module.CONFIG["llm"]["model"] = ""

# 创建不启动外部服务的本地 HTTP 测试客户端。
client = TestClient(app)
# 检查健康接口和统一响应结构。
health = client.get("/health")
assert health.status_code == 200 and health.json()["ok"] is True
assert set(health.json()) == {"ok", "data", "error"}
# 检查有效用户请求可得到证据并创建待审记录。
agent = client.post("/agent/run", headers={"X-Role": "user"}, json={"question": "备料损耗分析"})
assert agent.status_code == 200 and agent.json()["ok"] is True
assert "evidence" in agent.json()["data"]
assert "人工确认" in agent.json()["data"]["next_step"]
# 获取待审核编号供后续状态流验证。
review_id = agent.json()["data"]["review_id"]
# 确认接口标记了人工审核且没有执行任何业务写操作。
assert agent.json()["data"]["review_status"] == "pending"
assert agent.json()["data"]["business_write_executed"] is False
# 检查普通用户不能读取审核记录。
review_forbidden = client.get(f"/agent/reviews/{review_id}", headers={"X-Role": "user"})
assert review_forbidden.status_code == 403 and review_forbidden.json()["error"]["code"] == "FORBIDDEN"
# 检查管理员可以查询待审核记录。
review_pending = client.get(f"/agent/reviews/{review_id}", headers={"X-Role": "admin"})
assert review_pending.status_code == 200 and review_pending.json()["data"]["status"] == "pending"
# 检查管理员可提交明确的人工通过结论。
review_approved = client.post(f"/agent/reviews/{review_id}/decision", headers={"X-Role": "admin"}, json={"decision": "approved", "note": "验证流程通过"})
assert review_approved.status_code == 200 and review_approved.json()["data"]["status"] == "approved"
# 检查既有结论不能被第二次决策覆盖。
review_conflict = client.post(f"/agent/reviews/{review_id}/decision", headers={"X-Role": "admin"}, json={"decision": "rejected", "note": "重复提交应冲突"})
assert review_conflict.status_code == 409 and review_conflict.json()["error"]["code"] == "REVIEW_ALREADY_DECIDED"
# 检查未知角色被拒绝且仍返回统一结构。
forbidden = client.post("/agent/run", headers={"X-Role": "guest"}, json={"question": "查看备料"})
assert forbidden.status_code == 200 and forbidden.json()["error"]["code"] == "FORBIDDEN"
# 检查无效输入使用统一错误响应。
invalid = client.post("/agent/run", json={"question": ""})
assert invalid.status_code == 422 and invalid.json()["error"]["code"] == "VALIDATION_ERROR"
# 输出可复制的验证汇总。
print(json.dumps({"health": health.json(), "agent": agent.json(), "review_status": review_approved.json()["data"]["status"], "review_forbidden": review_forbidden.json(), "review_conflict": review_conflict.json(), "forbidden": forbidden.json(), "invalid": invalid.json(), "result": "PASS"}, ensure_ascii=False, indent=2))
