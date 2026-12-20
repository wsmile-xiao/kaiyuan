# 导入 JSON 响应工具。
import json
# 导入路径处理模块。
from pathlib import Path
# 导入 FastAPI 框架和请求对象。
from fastapi import FastAPI, Header, Request
from fastapi.middleware.cors import CORSMiddleware
# 导入统一错误响应类型。
from fastapi.responses import JSONResponse
# 导入请求数据校验错误类型。
from fastapi.exceptions import RequestValidationError
# 导入 Pydantic 字段约束。
from pydantic import BaseModel, Field
# 导入决策字段的字面值校验。
from typing import Literal
# 导入 YAML 配置解析模块。
import yaml
# 导入 Harness 执行器。
from .harness import execute
# 导入本地人工审核记录存储。
from .review_store import create_review, decide_review, get_review, initialize_review_store

# 定位项目根目录。
ROOT = Path(__file__).resolve().parents[1]
# 读取统一 YAML 配置。
CONFIG = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
# 创建 FastAPI 应用实例。
app = FastAPI(title=CONFIG["app_name"])
# 允许 WorkBuddy 前端调用本 API；生产环境应把通配符收紧为实际部署域名。
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=False, allow_methods=["*"], allow_headers=["*"])
# 将审核数据库路径限定在项目目录中，避免配置把本地记录写到任意位置。
REVIEW_DB = (ROOT / CONFIG.get("review_store", {}).get("database", "data/reviews.sqlite3")).resolve()
# 安全边界：本地审核记录只保存在项目目录内，不允许配置路径逃逸。
if ROOT not in REVIEW_DB.parents:
    raise RuntimeError("审核数据库路径必须位于项目目录内")
# 初始化本地审核表；数据库不应提交到公开仓库。
initialize_review_store(REVIEW_DB)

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

# 定义人工审核决策请求。
class ReviewDecisionRequest(BaseModel):
    """校验人工审核决策；入参为 decision 和可选 note；出参为已校验模型；无效值由统一校验异常处理。"""
    decision: Literal["approved", "rejected"]
    note: str = Field(default="", max_length=1000)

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
    result = execute(request.question, x_role, CONFIG)
    # 失败请求不进入审核库，避免把未通过安全检查的输入误标为待审建议。
    if not result["ok"]:
        return result
    # 人工审核记录用于追踪建议状态，不代表执行了业务写入。
    try:
        review_id = create_review(REVIEW_DB, request.question, result["data"])
    except Exception:
        # 审核记录无法持久化时拒绝返回成功，确保调用方知道流程未完整留痕。
        return JSONResponse(status_code=503, content=fail("REVIEW_STORE_UNAVAILABLE", "人工审核记录暂不可用，请稍后重试"))
    # 返回审核编号和明确的未执行状态。
    result["data"].update({"review_id": review_id, "review_status": "pending", "manual_review_required": True, "business_write_executed": False})
    return result

# 提供人工审核记录查询接口。
@app.get("/agent/reviews/{review_id}")
def review_get(review_id: str, x_role: str = Header(default="user")):
    """查询单条审核记录；入参为审核编号和演示角色头；出参为统一响应；非管理员返回 403，记录不存在返回 404。"""
    # 角色头仅为演示门槛，不能作为真实身份认证或租户隔离。
    if x_role != "admin":
        return JSONResponse(status_code=403, content=fail("FORBIDDEN", "仅管理员可查看审核记录"))
    # 捕获存储故障，避免泄漏数据库异常细节。
    try:
        record = get_review(REVIEW_DB, review_id)
    except Exception:
        return JSONResponse(status_code=503, content=fail("REVIEW_STORE_UNAVAILABLE", "人工审核记录暂不可用"))
    # 不存在时返回稳定的统一错误结构。
    if record is None:
        return JSONResponse(status_code=404, content=fail("REVIEW_NOT_FOUND", "未找到该审核记录"))
    return ok(record)

# 提供人工审核决策接口。
@app.post("/agent/reviews/{review_id}/decision")
def review_decide(review_id: str, request: ReviewDecisionRequest, x_role: str = Header(default="user")):
    """记录人工审核结论；入参为审核编号、决策、备注和演示角色头；出参为审核状态；无权限、记录不存在或已决策时返回统一错误。"""
    # 人工确认由管理员显式提交；AI 输出自身不能批准或驳回。
    if x_role != "admin":
        return JSONResponse(status_code=403, content=fail("FORBIDDEN", "仅管理员可提交审核结论"))
    # 存储层只允许 pending 状态转移一次，避免覆盖既有人工决定。
    try:
        record = decide_review(REVIEW_DB, review_id, request.decision, request.note)
    except KeyError:
        return JSONResponse(status_code=404, content=fail("REVIEW_NOT_FOUND", "未找到该审核记录"))
    except ValueError:
        return JSONResponse(status_code=409, content=fail("REVIEW_ALREADY_DECIDED", "该记录已完成审核，不能覆盖原结论"))
    except Exception:
        return JSONResponse(status_code=503, content=fail("REVIEW_STORE_UNAVAILABLE", "人工审核记录暂不可用"))
    # 审核状态只记录意见，不触发采购、库存、备料或报损操作。
    return ok(record)
