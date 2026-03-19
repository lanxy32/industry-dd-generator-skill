#!/usr/bin/env python3
"""
最终验证脚本：确保 Word 和 PDF 转换后的报告框架和内容与 Markdown 一致
"""
import re
from docx import Document
import PyPDF2

def validate_conversion(md_path, word_path, pdf_path):
    """验证转换质量"""
    
    print("=" * 80)
    print("转换质量验证报告")
    print("=" * 80)
    
    # 读取文件
    with open(md_path, 'r', encoding='utf-8') as f:
        md_text = f.read()
    
    doc = Document(word_path)
    word_text = "\n".join([para.text for para in doc.paragraphs])
    
    with open(pdf_path, 'rb') as f:
        pdf_reader = PyPDF2.PdfReader(f)
        pdf_text = "\n".join([page.extract_text() for page in pdf_reader.pages])
    
    # 检查项
    checks = []
    
    # 1. 必需章节检查
    required_sections = [
        "释义", "摘要", "企业信息", "行业分析", "市场规模与增速",
        "风险预警", "核心投资判断", "AI 总结结论", 
        "投决要点与后续尽调计划", "附录：信息信源"
    ]
    
    missing_sections = []
    for section in required_sections:
        md_has = section in md_text
        word_has = section in word_text
        pdf_has = section in pdf_text
        
        if not (md_has and word_has and pdf_has):
            missing_sections.append(section)
    
    checks.append(("必需章节完整性", len(missing_sections) == 0, f"缺失: {missing_sections}" if missing_sections else "全部存在"))
    
    # 2. 来源标注检查
    md_sources = len(re.findall(r'\[来源：[^\]]+\]', md_text))
    word_sources = len(re.findall(r'\[来源：[^\]]+\]', word_text))
    pdf_sources = len(re.findall(r'\[来源：[^\]]+\]', pdf_text))
    
    sources_match = md_sources == word_sources == pdf_sources
    checks.append(("来源标注数量", sources_match, f"MD:{md_sources} Word:{word_sources} PDF:{pdf_sources}"))
    
    # 3. 表格检查
    md_tables = md_text.count('|---') // 2
    word_tables = len(doc.tables)
    
    tables_ok = md_tables == word_tables
    checks.append(("表格数量", tables_ok, f"MD:{md_tables} Word:{word_tables}"))
    
    # 4. 关键内容检查
    key_contents = [
        "公司官网", "行业报告", "市场规模", "有条件值得继续深入",
        "技术壁垒", "客户集中度", "后续尽调建议"
    ]
    
    missing_contents = []
    for content in key_contents:
        if not (content in md_text and content in word_text and content in pdf_text):
            missing_contents.append(content)
    
    checks.append(("关键内容", len(missing_contents) == 0, f"缺失: {missing_contents}" if missing_contents else "全部存在"))
    
    # 5. 标题层级检查
    md_headings = len(re.findall(r'^##\s+', md_text, re.MULTILINE))
    word_headings = len([para for para in doc.paragraphs if para.style and para.style.name.startswith('Heading')])
    
    headings_ok = md_headings > 0 and word_headings > 0
    checks.append(("标题层级", headings_ok, f"MD:{md_headings} Word:{word_headings}"))
    
    # 6. 报告生成日期检查
    date_pattern = r'报告生成日期：\d{4}-\d{2}-\d{2}'
    md_has_date = bool(re.search(date_pattern, md_text))
    word_has_date = bool(re.search(date_pattern, word_text))
    pdf_has_date = bool(re.search(date_pattern, pdf_text))
    
    date_ok = md_has_date and word_has_date and pdf_has_date
    checks.append(("报告生成日期", date_ok, f"MD:{md_has_date} Word:{word_has_date} PDF:{pdf_has_date}"))
    
    # 输出结果
    print("\n【验证结果】")
    print(f"{'检查项':<20} {'状态':<10} {'详情'}")
    print("-" * 80)
    
    all_pass = True
    for check_name, passed, detail in checks:
        status = "✓ 通过" if passed else "✗ 失败"
        if not passed:
            all_pass = False
        print(f"{check_name:<20} {status:<10} {detail}")
    
    print(f"\n【总结】")
    if all_pass:
        print("✓ 所有检查项通过，转换质量良好")
        return True
    else:
        print("✗ 部分检查项未通过，需要改进")
        return False

if __name__ == "__main__":
    import sys
    
    if len(sys.argv) != 4:
        print("用法: python validate_conversion.py <md路径> <word路径> <pdf路径>")
        sys.exit(1)
    
    md_path = sys.argv[1]
    word_path = sys.argv[2]
    pdf_path = sys.argv[3]
    
    result = validate_conversion(md_path, word_path, pdf_path)
    sys.exit(0 if result else 1)
