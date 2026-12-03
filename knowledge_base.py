# 导入正则表达式工具。
import re
# 导入路径处理工具。
from pathlib import Path

# 定位资料根目录。
ROOT = Path(__file__).resolve().parents[1]

# 定义本地知识资料检索函数。
def search_documents(query, limit=3):
    """检索本地 Markdown 资料段落；入参为查询文本和最多返回条数；出参为带来源和相关度的列表；资料不可读时跳过并返回空列表。"""
    # 过滤空查询，避免将空字符串误判为命中全部段落。
    if not query.strip():
        return []
    # 将连续中文和英文数字分别转换为检索词。
    terms = re.findall(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]{2,}", query.lower())
    # 为中文短语增加相邻双字词，改善没有分词库时的召回。
    terms.extend([word[index:index + 2] for word in terms if re.fullmatch(r"[\u4e00-\u9fff]+", word) for index in range(len(word) - 1)])
    # 初始化候选段落列表。
    matches = []
    # 按文件名稳定扫描本地 Markdown 资料。
    for path in sorted(ROOT.glob("*.md")):
        # 遇到单个文件读取错误时继续检索其他资料。
        try:
            content = path.read_text(encoding="utf-8")
        except OSError:
            continue
        # 按空行切分文档，减少无关上下文进入模型。
        for paragraph in re.split(r"\n\s*\n", content):
            # 清理段落首尾空白并忽略空段落。
            snippet = paragraph.strip()
            if not snippet:
                continue
            # 按查询词在段落中的出现次数计算简单相关度。
            score = sum(snippet.lower().count(term) for term in set(terms))
            if score:
                matches.append({"source": path.name, "snippet": snippet[:1200], "score": score})
    # 优先返回相关度更高的段落，来源名用于稳定排序。
    matches.sort(key=lambda item: (-item["score"], item["source"]))
    # 限制传入模型的证据数量。
    return matches[:max(0, limit)]
