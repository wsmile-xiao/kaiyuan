# 导入 JSON 响应工具。
import json
# 导入路径处理模块。
from pathlib import Path
# 导入 FastAPI 框架和请求对象。
from fastapi import FastAPI, Header, Request
# 导入统一错误响应类型。
from fastapi.responses import JSONResponse
# 导入请求数据校验错误类型。
from fastapi.exceptions import RequestValidationError
# 导入 Pydantic 字段约束。
from pydantic import BaseModel, Field
# 导入 YAML 配置解析模块。
import yaml
# 导入 Harness 执行器。
from .harness import execute

# 定位项目根目录。
ROOT = Path(__file__).resolve().parents[1]
# 读取统一 YAML 配置。
CONFIG = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
# 创建 FastAPI 应用实例。
app = FastAPI(title=CONFIG["app_name"])

# 定义统一成功响应。
def ok(data):
    """构造成功响应；入参为业务数据；出参为统一结构字典；序列化错误由框架处理。"""
    return {"ok": True, "data": data, "error": {"code": "", "msg": ""}}

# 定义统一失败响应。
def fail(code, msg):
    """构造失败响应；入参为错误码与错误消息；出参为统一结构字典；不抛出业务异常。"""
    return {"ok": False, "data": None, "error": {"code": code, "msg": msg}}

# 定义智能体请求模型。
class AgentRequest(BaseModel):
    """校验 Agent 请求；入参为 JSON 的 question/project；出参为已校验模型；字段不合法时交由统一校验异常处理。"""
    question: str = Field(min_length=1, max_length=2000)
    project: str = "central-kitchen"

# 将输入校验错误转换为统一响应结构。
@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, error: RequestValidationError):
    """统一处理请求校验错误；入参为 HTTP 请求和校验异常；出参为 422 JSON 响应；错误详情不包含敏感请求值。"""
    return JSONResponse(status_code=422, content=fail("VALIDATION_ERROR", "请求字段不合法，请检查必填项和长度限制"))

# 提供健康检查接口。
@app.get("/health")
def health():
    """返回服务健康状态；无业务入参；出参为统一健康响应；配置加载异常时应用无法启动。"""
    return ok({"service": CONFIG["app_name"], "status": "ready"})

# 提供智能体执行接口。
@app.post("/agent/run")
def agent_run(request: AgentRequest, x_role: str = Header(default="user")):
    """执行 Agent MVP；入参为问题、项目字段和 X-Role；出参为统一响应字典；角色校验或模型调用失败时返回明确错误结构。"""
    # 角色头仅用于本地演示，不能替代部署环境的身份认证。
    return execute(request.question, x_role, CONFIG)
