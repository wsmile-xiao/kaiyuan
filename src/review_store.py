# 导入 JSON 序列化工具。
import json
# 导入 SQLite 标准库。
import sqlite3
# 导入 UTC 时间工具。
from datetime import datetime, timezone
# 导入唯一编号工具。
from uuid import uuid4

# 初始化本地审核记录表。
def initialize_review_store(database_path):
    """创建审核表；入参为 SQLite 文件路径；出参为 None；目录或数据库不可用时抛出 sqlite3 错误供应用层统一处理。"""
    # 确保数据库父目录存在。
    database_path.parent.mkdir(parents=True, exist_ok=True)
    # 使用事务建立表结构。
    with sqlite3.connect(database_path) as connection:
        # 保存待审核问题、建议、证据及人工结论。
        connection.execute("CREATE TABLE IF NOT EXISTS reviews (review_id TEXT PRIMARY KEY, created_at TEXT NOT NULL, question TEXT NOT NULL, result_json TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('pending', 'approved', 'rejected')), decided_at TEXT, decision_note TEXT NOT NULL DEFAULT '')")

# 新建一条待审核记录。
def create_review(database_path, question, result):
    """保存待审核建议；入参为数据库路径、用户问题和 Agent 结果；出参为审核编号；SQLite 写入失败时抛出 sqlite3 错误且不返回成功编号。"""
    # 每条建议使用随机编号，避免以问题内容暴露业务信息。
    review_id = str(uuid4())
    # 使用带时区的 UTC 时间便于后续审计。
    created_at = datetime.now(timezone.utc).isoformat()
    # 序列化模型输出和证据，禁止存储任意对象表示。
    result_json = json.dumps(result, ensure_ascii=False)
    # 仅记录审核信息，不触发任何业务写操作。
    with sqlite3.connect(database_path) as connection:
        # 新记录固定进入待审核状态。
        connection.execute("INSERT INTO reviews (review_id, created_at, question, result_json, status) VALUES (?, ?, ?, ?, 'pending')", (review_id, created_at, question, result_json))
    # 返回新记录编号。
    return review_id

# 查询审核记录。
def get_review(database_path, review_id):
    """读取审核记录；入参为数据库路径和审核编号；出参为记录字典或 None；数据库异常时抛出 sqlite3 错误。"""
    # 使用参数化查询，避免把编号拼入 SQL。
    with sqlite3.connect(database_path) as connection:
        # 设置行名称以便稳定转换字段。
        connection.row_factory = sqlite3.Row
        # 读取指定记录。
        row = connection.execute("SELECT review_id, created_at, question, result_json, status, decided_at, decision_note FROM reviews WHERE review_id = ?", (review_id,)).fetchone()
    # 对不存在记录返回 None。
    if row is None:
        return None
    # 将 JSON 载荷还原为结构化字段。
    record = dict(row)
    record["result"] = json.loads(record.pop("result_json"))
    # 返回审核记录，不包含数据库内部对象。
    return record

# 提交人工审核结论。
def decide_review(database_path, review_id, decision, note):
    """更新待审记录；入参为数据库路径、编号、approved/rejected 决策和备注；出参为更新后的记录；不存在抛 KeyError，重复决策或非法值抛 ValueError，数据库故障抛 sqlite3 错误。"""
    # 严格限制状态值，防止调用方写入任意状态。
    if decision not in {"approved", "rejected"}:
        raise ValueError("invalid decision")
    # 记录决策时间，使用 UTC 标准时间。
    decided_at = datetime.now(timezone.utc).isoformat()
    # 在事务中只允许待审核状态转移一次。
    with sqlite3.connect(database_path) as connection:
        # 条件更新确保并发情况下不能覆盖已提交结论。
        cursor = connection.execute("UPDATE reviews SET status = ?, decided_at = ?, decision_note = ? WHERE review_id = ? AND status = 'pending'", (decision, decided_at, note, review_id))
        # 若未更新，区分不存在与已经决策。
        if cursor.rowcount == 0:
            exists = connection.execute("SELECT 1 FROM reviews WHERE review_id = ?", (review_id,)).fetchone()
            # 不存在记录使用 KeyError 表示。
            if exists is None:
                raise KeyError(review_id)
            # 已有结论不可静默覆盖。
            raise ValueError("review already decided")
    # 返回持久化后的记录。
    record = get_review(database_path, review_id)
    # 兜底保护理论上不应发生的并发删除情况。
    if record is None:
        raise KeyError(review_id)
    # 返回审核结果。
    return record
