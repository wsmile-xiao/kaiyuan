# 导入 JSON 输出模块。
import json
# 导入 FastAPI 测试客户端。
from fastapi.testclient import TestClient
# 导入服务应用实例。
from src.app import app

# 创建不启动外部服务的本地 HTTP 测试客户端。
client = TestClient(app)
# 检查健康接口和统一响应结构。
health = client.get("/health")
assert health.status_code == 200 and health.json()["ok"] is True
assert set(health.json()) == {"ok", "data", "error"}
# 检查有效用户请求可得到证据并提醒人工确认。
agent = client.post("/agent/run", headers={"X-Role": "user"}, json={"question": "备料损耗分析"})
assert agent.status_code == 200 and agent.json()["ok"] is True
assert "evidence" in agent.json()["data"]
assert "人工确认" in agent.json()["data"]["next_step"]
# 检查未知角色被拒绝且仍返回统一结构。
forbidden = client.post("/agent/run", headers={"X-Role": "guest"}, json={"question": "查看备料"})
assert forbidden.status_code == 200 and forbidden.json()["error"]["code"] == "FORBIDDEN"
# 检查无效输入使用统一错误响应。
invalid = client.post("/agent/run", json={"question": ""})
assert invalid.status_code == 422 and invalid.json()["error"]["code"] == "VALIDATION_ERROR"
# 输出可复制的验证汇总。
print(json.dumps({"health": health.json(), "agent": agent.json(), "forbidden": forbidden.json(), "invalid": invalid.json(), "result": "PASS"}, ensure_ascii=False, indent=2))
