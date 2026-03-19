#!/usr/bin/env python3
import argparse
import re
import sys
from pathlib import Path

SOURCE_INLINE_RE = re.compile(r"\[来源：[^\]]+\]")
URL_RE = re.compile(r"https?://\S+")
DIGIT_RE = re.compile(r"\d")

# 非真实来源模式（禁止使用的来源类型）
INVALID_SOURCE_PATTERNS = [
    re.compile(r"\[来源\s*[:：]\s*行业推断\]"),
    re.compile(r"\[来源\s*[:：]\s*综合判断\]"),
    re.compile(r"\[来源\s*[:：]\s*基于.*判断\]"),
    re.compile(r"\[来源\s*[:：]\s*推断\]"),
    re.compile(r"\[来源\s*[:：]\s*推测\]"),
    re.compile(r"\[来源\s*[:：]\s*估算\]"),
    re.compile(r"\[来源\s*[:：]\s*行业分析\]"),  # 新增：行业分析不是具体来源
    re.compile(r"\[来源\s*[:：]\s*市场分析\]"),  # 新增：市场分析不是具体来源
    re.compile(r"\[来源\s*[:：]\s*行业研究\]"),  # 新增：行业研究不是具体来源
    re.compile(r"\[来源\s*[:：]\s*市场研究\]"),  # 新增：市场研究不是具体来源
    re.compile(r"\[来源\s*[:：]\s*行业报告\]"),  # 新增：行业报告不是具体来源
    re.compile(r"\[来源\s*[:：]\s*行业调研\]"),  # 新增：行业调研不是具体来源
    re.compile(r"\[来源\s*[:：]\s*行业研究报告汇编\]"),  # 新增：行业研究报告汇编不是具体来源
    re.compile(r"\[来源\s*[:：]\s*政策文件汇编\]"),  # 新增：政策文件汇编不是具体来源
    re.compile(r"\[来源\s*[:：]\s*行业白皮书\]"),  # 新增：行业白皮书不是具体来源
    re.compile(r"\[来源\s*[:：]\s*招标公告整理\]"),  # 新增：招标公告整理不是具体来源
    re.compile(r"\[来源\s*[:：]\s*投资逻辑框架\]"),  # 新增：投资逻辑框架不是具体来源
    re.compile(r"\[来源\s*[:：]\s*技术竞争分析\]"),  # 新增：技术竞争分析不是具体来源
    re.compile(r"\[来源\s*[:：]\s*复制性判断标准\]"),  # 新增：复制性判断标准不是具体来源
    re.compile(r"\[来源\s*[:：]\s*基于.*分析\]"),  # 新增：基于XXX分析不是具体来源
    re.compile(r"\[来源\s*[:：]\s*基于.*判断\]"),  # 新增：基于XXX判断不是具体来源
]

NUMERIC_UNIT_RE = re.compile(
    r"[0-9][0-9,\.]*\s*(?:%|亿元|亿美元|万美元|万元|元|万家|家|万人|万口井|项|篇|个|套|台|倍|年)",
    re.IGNORECASE,
)

HIGH_RISK_KEYWORDS = [
    re.compile(p, re.IGNORECASE)
    for p in [
        r"\bCAGR\b",
        r"市场规模",
        r"市占率",
        r"增速",
        r"增长率",
        r"复合增长率",
        r"年复合增长率",
        r"毛利率",
        r"净利率",
        r"渗透率",
        r"融资额",
        r"合同额",
        r"订单金额",
        r"客户数量",
        r"产能利用率",
    ]
]

FUTURE_NUMERIC_HINTS = [
    re.compile(p, re.IGNORECASE)
    for p in [r"预计", r"预测", r"将达", r"达到", r"提升至", r"超过", r"同比"]
]

EXEMPT_PATTERNS = [
    re.compile(p) for p in [
        r"报告生成日期：\d{4}-\d{2}-\d{2}",
        r"15-20个",
        r"3-5条",
        r"3-5 年",
        r"2-3 年",
        r"6-10 条",
        r"一级|二级",
        r"第[一二三四五六七八九十]+",
        r"\|.*\|",
        r"证伪条件[:：]",  # 证伪条件是假设性的，不需要来源
        r"若.*则",  # 假设性语句
        r"\*\*.*\*\*",  # 标题行（Markdown加粗），不需要来源
        r"^#+\s+",  # Markdown标题行，不需要来源
    ]
]

RISKY_SOURCE_HINTS = [
    "豆丁", "搜狐", "网易", "知乎", "公众号", "百家号", "头条", "转载", "论坛", "博客"
]

# 章节名称列表（支持 Markdown 和 HTML 格式检测）
REQUIRED_SECTIONS_MARKDOWN = [
    "## 释义",
    "## 摘要",
    "## 目录",
    "## 一、企业信息",
    "## 二、行业分析",
    "## 三、市场规模与增速",
    "## 四、风险预警",
    "## 核心投资判断",
    "## 五、AI 总结结论",
    "## 六、投决要点与后续尽调计划",
    "## 附录：信息信源",
]

# HTML 格式的章节名称模式
REQUIRED_SECTIONS_HTML = {
    "释义": r"<h\d[^>]*>释义",
    "摘要": r"<h\d[^>]*>摘要",
    "目录": r"<h\d[^>]*>目录",
    "一、企业信息": r"<h\d[^>]*>\s*一、企业信息",
    "二、行业分析": r"<h\d[^>]*>\s*二、行业分析",
    "三、市场规模与增速": r"<h\d[^>]*>\s*三、市场规模与增速",
    "四、风险预警": r"<h\d[^>]*>\s*四、风险预警",
    "核心投资判断": r"<h\d[^>]*>核心投资判断",
    "五、AI 总结结论": r"<h\d[^>]*>\s*五、AI 总结结论",
    "六、投决要点与后续尽调计划": r"<h\d[^>]*>\s*六、投决要点与后续尽调计划",
    "附录：信息信源": r"<h\d[^>]*>\s*附录：信息信源",
}

DRIVER_KEYWORDS = ["驱动", "增长驱动", "资本开支", "预算", "招投标", "采购", "复购", "续费", "国产替代", "降本增效"]
CROSS_CHECK_KEYWORDS = ["交叉验证", "反向验证", "验证", "口径差异"]


def detect_file_format(md_path: Path):
    """检测文件格式：Markdown 或 HTML"""
    text = md_path.read_text(encoding='utf-8')
    # 检测是否为 HTML 格式
    if re.search(r'<h\d[^>]*>', text) or re.search(r'<!DOCTYPE|<html', text, re.IGNORECASE):
        return 'html'
    return 'markdown'


def normalize_html_to_text(text: str) -> str:
    """将 HTML 内容转换为纯文本，保留文本内容"""
    # 移除 HTML 标签，保留文本内容
    text = re.sub(r'<[^>]+>', ' ', text)
    # 替换多个空格为单个空格
    text = re.sub(r'\s+', ' ', text)
    return text.strip()


def has_source(text: str) -> bool:
    return bool(SOURCE_INLINE_RE.search(text) or URL_RE.search(text))


def is_exempt(text: str) -> bool:
    return any(p.search(text) for p in EXEMPT_PATTERNS)


def has_invalid_source(text: str) -> bool:
    """检查是否包含非真实来源标注"""
    return any(p.search(text) for p in INVALID_SOURCE_PATTERNS)


def has_incomplete_source_name(text: str) -> bool:
    """检查是否包含不完整的报告名称"""
    # 匹配所有 [来源：XXX，YYYY] 格式，但没有包含《完整报告名称》的情况
    # 完整的来源应该包含书名号《》内的完整报告名称
    source_matches = re.findall(r'\[来源\s*[:：]([^\]]+)\]', text)
    
    for source_content in source_matches:
        # 检查是否包含书名号《》
        if '《' not in source_content or '》' not in source_content:
            # 没有书名号，说明没有完整报告名称
            return True
    
    return False


def is_in_falsification_section(line: str, current_section: str) -> bool:
    """判断是否在证伪条件部分"""
    # 证伪条件通常以"- 证伪条件："或"- 证伪条件："开头
    if re.search(r'^[-\*]\s*证伪条件[:：]', line.strip()):
        return True
    # 如果当前行是"- 若...则..."格式，也认为是证伪条件
    if re.search(r'^[-\*]\s*若.*则', line.strip()):
        return True
    return False


def line_is_risky(text: str) -> bool:
    has_numeric_claim = bool(NUMERIC_UNIT_RE.search(text))
    has_keyword_claim = any(p.search(text) for p in HIGH_RISK_KEYWORDS)
    has_future_numeric = bool(DIGIT_RE.search(text)) and any(p.search(text) for p in FUTURE_NUMERIC_HINTS)
    return has_numeric_claim or has_keyword_claim or has_future_numeric


def validate(md_path: Path):
    text = md_path.read_text(encoding='utf-8')
    errors = []
    warnings = []

    # 检测文件格式
    file_format = detect_file_format(md_path)

    if file_format == 'html':
        print('[WARNING] 检测到 HTML 格式文件。校验脚本主要针对 Markdown 格式设计，HTML 格式可能导致误报。', file=sys.stderr)
        # 对于 HTML 格式，将内容转换为纯文本进行基础检查
        text_for_section_check = normalize_html_to_text(text)
    else:
        text_for_section_check = text

    # 检查非真实来源（适用于所有格式）
    lines = text.splitlines()
    for idx, raw in enumerate(lines, start=1):
        if has_invalid_source(raw):
            errors.append((idx, '使用了非真实可查的来源标注（如"行业推断"、"综合判断"、"行业分析"等），必须使用具体可查的数据来源（如：艾瑞咨询报告、国家统计局数据、公司招股书等）', raw))
        elif has_incomplete_source_name(raw):
            # 只对非"非真实来源"的标注检查报告名称完整性
            errors.append((idx, '报告名称不完整，禁止使用"报告"、"文档"等简写，必须包含完整的报告标题。正确示例：[来源：艾瑞咨询《2024年中国人工智能行业研究报告》]。错误示例：[来源：艾瑞咨询报告，2024]、[来源：原创力文档，2026]', raw))

    # 章节检查（根据格式选择不同的检测方式）
    if file_format == 'html':
        print('[INFO] HTML 格式文件跳过严格的章节结构检查，建议使用 Markdown 源文件进行完整校验。', file=sys.stderr)
        # 仅对 HTML 格式进行基础的文本级检查
        current_section = ''
        skip_source_check_prefixes = ('目录', '关键验证问题', '可能', '后续尽调')
        for idx, raw in enumerate(lines, start=1):
            line = raw.strip()
            if not line or is_exempt(line):
                continue
            # 简单的章节检测（移除 HTML 标签后检查）
            clean_line = re.sub(r'<[^>]+>', '', line)
            if clean_line.startswith(('##', '释义', '摘要', '目录', '一、', '二、', '三、', '四、', '五、', '六、')):
                current_section = clean_line
            # 检查是否在证伪条件部分
            if is_in_falsification_section(raw, current_section):
                continue
            if current_section and any(skip in current_section for skip in skip_source_check_prefixes):
                continue
            if line_is_risky(line) and not has_source(line):
                warnings.append((idx, '高风险数据/预测/量化表述缺少来源（HTML 格式，仅供参考）', raw))
    else:
        # Markdown 格式进行完整检查
        current_section = ''
        skip_source_check_prefixes = ('## 目录', '### 6.1 关键验证问题', '### 6.2 可能的误判来源', '### 6.3 后续尽调建议')
        in_falsification_line = False  # 标记是否在证伪条件行

        for idx, raw in enumerate(lines, start=1):
            line = raw.strip()
            if line.startswith('#'):
                current_section = line
                in_falsification_line = False  # 进入新章节，重置证伪标记
            if not line or is_exempt(line):
                continue
            if line.startswith('#'):
                continue
            # 检查是否在证伪条件部分
            if is_in_falsification_section(line, current_section):
                in_falsification_line = True
                continue
            # 如果上一行是证伪条件开头，这一行是证伪内容，也跳过
            if in_falsification_line and line.startswith(('- 若', '- 当', '若', '当')):
                continue
            # 重置证伪标记（遇到非证伪内容的行）
            in_falsification_line = False
            if current_section.startswith(skip_source_check_prefixes):
                continue
            if line_is_risky(line) and not has_source(line):
                errors.append((idx, '高风险数据/预测/量化表述缺少来源', raw))

        # 检查必需章节（仅 Markdown 格式）
        for section in REQUIRED_SECTIONS_MARKDOWN:
            if section not in text:
                errors.append((0, f'缺少必需章节：{section}', section))

        # 检查必需子章节
        REQUIRED_SUBSECTIONS = [
            "### 2.2 产业链概述",
            "### 2.6 公司卡位与竞争胜负手",
            "### 2.7 商业化质量与复制性",
            "### 6.1 关键验证问题",
            "### 6.2 可能的误判来源",
            "### 6.3 后续尽调建议",
        ]

        for subsection in REQUIRED_SUBSECTIONS:
            if subsection not in text:
                errors.append((0, f'缺少必需子章节：{subsection}', subsection))

        # 检查专业术语释义数量（必须 15-20 个）
        terms_match = re.search(r"### 专业术语释义\n(.*?)(?:\n## |\n### 摘要|\n### 目录|\n### 一、|\Z)", text, re.S)
        if terms_match:
            terms_body = terms_match.group(1)
            # 统计表格行数（排除表头）
            table_rows = re.findall(r'\n\|.*\|', terms_body)
            # 排除空行和分隔线
            content_rows = [row for row in table_rows if row.strip() and not re.match(r'^\|[-:|\s]+\|$', row)]
            term_count = max(0, len(content_rows) - 1)  # 减去表头
            if term_count < 15:
                errors.append((0, f'专业术语释义数量不足：当前 {term_count} 个，要求 15-20 个', '### 专业术语释义'))
            elif term_count > 20:
                warnings.append(f'专业术语释义数量较多：{term_count} 个，建议控制在 15-20 个')
        else:
            errors.append((0, '缺少专业术语释义章节', '### 专业术语释义'))

        chain_match = re.search(re.escape("### 2.2 产业链概述") + r"(.*?)(?:\n### |\n## |\Z)", text, re.S)
        if chain_match:
            chain_body = chain_match.group(1)
            for keyword in ["上游", "中游", "下游"]:
                if keyword not in chain_body:
                    errors.append((0, f'产业链概述缺少{keyword}分析', keyword))
            if not any(k in chain_body for k in DRIVER_KEYWORDS):
                errors.append((0, '产业链概述缺少下游增长驱动/采购预算/复购等驱动因素分析', '### 2.2 产业链概述'))
            if not any(k in chain_body for k in CROSS_CHECK_KEYWORDS):
                warnings.append('产业链概述建议显式加入反向验证/交叉验证/口径差异说明，增强投研可用性。')

        civ_match = re.search(r"## 核心投资判断(.*?)(?:\n## |\Z)", text, re.S)
        if civ_match:
            civ_body = civ_match.group(1)
            for keyword in ['证伪', '一级逻辑', '结论']:
                if keyword not in civ_body:
                    errors.append((0, f'核心投资判断缺少关键要素：{keyword}', keyword))
        else:
            errors.append((0, '缺少核心投资判断正文', '## 核心投资判断'))

        for sub, min_items in [('### 6.1 关键验证问题', 3), ('### 6.2 可能的误判来源', 2), ('### 6.3 后续尽调建议', 3)]:
            m = re.search(re.escape(sub) + r"(.*?)(?:\n### |\n## |\Z)", text, re.S)
            if not m:
                continue
            body = m.group(1)
            items = re.findall(r"(?:^|\n)\s*(?:[-*]|\d+\.)\s+", body)
            if len(items) < min_items:
                errors.append((0, f'{sub} 至少需要 {min_items} 条要点', sub))

    # 附录来源检查（适用于所有格式）
    in_appendix = False
    appendix_seen = False
    for idx, raw in enumerate(lines, start=1):
        line = raw.strip()
        # 支持 Markdown 和 HTML 格式的附录检测
        if re.search(r'##?\s*附录', line) or re.search(r'<h\d[^>]*>附录', line):
            in_appendix = True
            appendix_seen = True
            continue
        if in_appendix and (line.startswith('# ') and '附录' not in line):
            in_appendix = False
        if not in_appendix or not line:
            continue
        if 'http://' in line or 'https://' in line:
            continue
        if '官网：' in line or '网站：' in line or '来源名称：' in line:
            errors.append((idx, '附录来源提到官网/网站但未给完整URL', raw))

    if not appendix_seen:
        warnings.append('未检测到附录章节，请确认最终报告结构完整。')

    # 低可信度来源检查（适用于所有格式）
    for idx, raw in enumerate(lines, start=1):
        line = raw.strip()
        if '[来源：' in line and any(h in line for h in RISKY_SOURCE_HINTS):
            warnings.append(f'第{idx}行包含较低可信度来源，建议补充A/B级来源交叉验证：{line[:80]}')

    # 市场规模警告（适用于所有格式）
    joined = '\n'.join(lines)
    if ('市场规模' in joined or '年复合增长率' in joined or 'CAGR' in joined) and '公开信息不足' not in joined and '口径差异' not in joined:
        warnings.append('涉及市场规模/增速时，建议明确补充"公开信息不足"或"口径差异"说明，避免数字被误读为确定事实。')

    return errors, warnings


def main():
    parser = argparse.ArgumentParser(description='Validate markdown report to reduce fabricated data risk')
    parser.add_argument('markdown_path')
    args = parser.parse_args()
    md_path = Path(args.markdown_path).resolve()
    if not md_path.exists():
        print(f'[ERROR] markdown file not found: {md_path}', file=sys.stderr)
        sys.exit(2)

    errors, warnings = validate(md_path)

    if errors:
        print(f'[ERROR] Validation failed with {len(errors)} error(s):', file=sys.stderr)
        for line_no, msg, content in errors:
            if line_no > 0:
                print(f'  Line {line_no}: {msg}', file=sys.stderr)
            else:
                print(f'  {msg}: {content}', file=sys.stderr)
        sys.exit(1)

    if warnings:
        print(f'[WARNING] Validation passed with {len(warnings)} warning(s):')
        for w in warnings:
            print(f'  {w}')

    print('[SUCCESS] Report validation passed.')
    sys.exit(0)


if __name__ == '__main__':
    main()
