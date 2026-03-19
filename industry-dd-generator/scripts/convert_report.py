#!/usr/bin/env python3
import argparse
import re
import shutil
import subprocess
import sys
from datetime import date
from copy import deepcopy
from pathlib import Path

from docx import Document
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt


MARKDOWN_EXTENSIONS = "markdown+pipe_tables+grid_tables+table_captions+raw_html+smart"


def run(cmd):
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(
            f"command failed: {' '.join(cmd)}\nSTDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"
        )
    return result


def ensure_exists(path: Path, label: str):
    if not path.exists():
        raise FileNotFoundError(f"{label} not found: {path}")


def ensure_generation_date_line(md_path: Path) -> Path:
    text = md_path.read_text(encoding="utf-8")
    today = date.today().isoformat()
    pattern = re.compile(r"报告生成日期：\d{4}-\d{2}-\d{2}(?:[^\n]*)")
    if pattern.search(text):
        updated = pattern.sub(f"报告生成日期：{today}", text)
    else:
        updated = text.rstrip() + f"\n\n---\n\n报告生成日期：{today}\n"
    temp_path = md_path.with_name(md_path.stem + "__dated" + md_path.suffix)
    temp_path.write_text(updated, encoding="utf-8")
    return temp_path


def set_cell_shading(cell, fill: str):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)
    shd.set(qn("w:val"), "clear")


def set_cell_margins(cell, top=80, start=110, bottom=80, end=110):
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = tc_pr.find(qn("w:tcMar"))
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for tag, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{tag}"))
        if node is None:
            node = OxmlElement(f"w:{tag}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def remove_element(el):
    parent = el.getparent()
    if parent is not None:
        parent.remove(el)


def paragraph_text(paragraph):
    return paragraph.text.strip().replace("\u00a0", " ")


def is_blank_paragraph(paragraph):
    return not paragraph_text(paragraph)


def is_table_separator_row(table):
    if len(table.rows) != 1:
        return False
    for cell in table.rows[0].cells:
        txt = cell.text.strip()
        if not txt or not re.fullmatch(r"[-: ]{3,}", txt):
            return False
    return True


def append_table_row(dst_table, src_row):
    new_tr = deepcopy(src_row._tr)
    dst_table._tbl.append(new_tr)


def iter_block_items(parent):
    from docx.document import Document as _Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    if isinstance(parent, _Document):
        parent_elm = parent.element.body
    else:
        parent_elm = parent._element
    for child in parent_elm.iterchildren():
        if child.tag == qn("w:p"):
            yield Paragraph(child, parent)
        elif child.tag == qn("w:tbl"):
            yield Table(child, parent)


def merge_fragmented_tables(doc: Document):
    blocks = list(iter_block_items(doc))
    kept_tables = []
    idx = 0
    while idx < len(blocks):
        block = blocks[idx]
        from docx.table import Table
        from docx.text.paragraph import Paragraph
        if isinstance(block, Table):
            base = block
            col_count = len(base.columns)
            idx += 1
            while idx < len(blocks):
                probe = blocks[idx]
                if isinstance(probe, Paragraph) and is_blank_paragraph(probe):
                    idx += 1
                    continue
                if not isinstance(probe, Table) or len(probe.columns) != col_count:
                    break
                if is_table_separator_row(probe):
                    remove_element(probe._tbl)
                    idx += 1
                    continue
                for row in probe.rows:
                    append_table_row(base, row)
                remove_element(probe._tbl)
                idx += 1
            kept_tables.append(base)
        else:
            idx += 1
    return kept_tables


def find_toc_paragraph(doc: Document):
    patterns = {
        "table of contents",
        "contents",
    }
    for p in doc.paragraphs:
        txt = paragraph_text(p).lower()
        if txt in patterns:
            return p
    return None



def set_table_borders(table, color="B7C9D6", size=8):
    tbl_pr = table._tbl.tblPr
    tbl_borders = tbl_pr.find(qn("w:tblBorders"))
    if tbl_borders is None:
        tbl_borders = OxmlElement("w:tblBorders")
        tbl_pr.append(tbl_borders)
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = tbl_borders.find(qn(f"w:{edge}"))
        if el is None:
            el = OxmlElement(f"w:{edge}")
            tbl_borders.append(el)
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), str(size))
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), color)


def set_table_layout(table, widths):
    tbl_pr = table._tbl.tblPr
    layout = tbl_pr.find(qn("w:tblLayout"))
    if layout is None:
        layout = OxmlElement("w:tblLayout")
        tbl_pr.append(layout)
    layout.set(qn("w:type"), "fixed")
    tbl_w = tbl_pr.find(qn("w:tblW"))
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:type"), "dxa")
    tbl_w.set(qn("w:w"), str(sum(int(w.twips) for w in widths)))
    grid = table._tbl.tblGrid
    for child in list(grid):
        grid.remove(child)
    for width in widths:
        col = OxmlElement("w:gridCol")
        col.set(qn("w:w"), str(int(width.twips)))
        grid.append(col)

def rebuild_table_native(doc: Document, old_table):
    data = [[cell.text for cell in row.cells] for row in old_table.rows]
    new_table = doc.add_table(rows=len(data), cols=len(data[0]) if data else len(old_table.columns))
    for r_idx, row in enumerate(data):
        for c_idx, value in enumerate(row):
            new_table.cell(r_idx, c_idx).text = value
    old_table._tbl.addnext(new_table._tbl)
    remove_element(old_table._tbl)
    style_table(new_table)
    return new_table


def style_table(table):
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    try:
        table.allow_autofit = False
    except Exception:
        pass

    if len(table.columns) == 3:
        widths = [Cm(3.5), Cm(7.0), Cm(6.0)]
    elif len(table.columns) == 4:
        widths = [Cm(3.0), Cm(4.6), Cm(5.5), Cm(4.4)]
    else:
        widths = None

    set_table_layout(table, widths if widths else [Cm(16.8 / max(len(table.columns), 1))] * len(table.columns))
    set_table_borders(table)

    for r_idx, row in enumerate(table.rows):
        for c_idx, cell in enumerate(row.cells):
            if widths and c_idx < len(widths):
                cell.width = widths[c_idx]
            set_cell_margins(cell)
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            if r_idx == 0:
                set_cell_shading(cell, "D9EAF7")
            for paragraph in cell.paragraphs:
                paragraph.paragraph_format.space_before = Pt(0)
                paragraph.paragraph_format.space_after = Pt(0)
                paragraph.paragraph_format.line_spacing = 1.15
                txt = paragraph_text(paragraph)
                if txt and (len(txt) <= 14 or re.fullmatch(r"[A-Za-z0-9 ./%+-]+", txt)):
                    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
                else:
                    paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
                for run in paragraph.runs:
                    run.font.size = Pt(10.5)
                    if r_idx == 0:
                        run.bold = True


def style_generation_date_paragraph(doc: Document):
    for p in reversed(doc.paragraphs):
        txt = paragraph_text(p)
        if txt.startswith("报告生成日期："):
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            pf = p.paragraph_format
            pf.space_before = Pt(12)
            pf.space_after = Pt(0)
            for run in p.runs:
                run.font.size = Pt(10)
            break


def style_paragraphs(doc: Document):
    for p in doc.paragraphs:
        txt = paragraph_text(p)
        pf = p.paragraph_format
        if not txt:
            pf.space_before = Pt(0)
            pf.space_after = Pt(0)
            continue
        pf.line_spacing = 1.3
        if p.style and p.style.name == "Title":
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            pf.space_after = Pt(16)
            continue
        if p.style and p.style.name.startswith("Heading"):
            pf.space_before = Pt(10)
            pf.space_after = Pt(5)
            continue
        if txt == "目录":
            p.style = doc.styles["Heading 1"]
            pf.space_before = Pt(12)
            pf.space_after = Pt(8)
            continue
        if txt.startswith(("- ", "• ")) or txt.startswith(tuple(f"{i}." for i in range(1, 10))):
            pf.space_before = Pt(0)
            pf.space_after = Pt(3)
        else:
            pf.space_before = Pt(0)
            pf.space_after = Pt(4)


def add_page_numbers(doc: Document):
    for section in doc.sections:
        footer = section.footer
        p = footer.paragraphs[0] if footer.paragraphs else footer.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        if p.text.strip():
            continue
        run = p.add_run()
        fld_begin = OxmlElement("w:fldChar")
        fld_begin.set(qn("w:fldCharType"), "begin")
        instr = OxmlElement("w:instrText")
        instr.set(qn("xml:space"), "preserve")
        instr.text = " PAGE "
        fld_sep = OxmlElement("w:fldChar")
        fld_sep.set(qn("w:fldCharType"), "separate")
        fld_end = OxmlElement("w:fldChar")
        fld_end.set(qn("w:fldCharType"), "end")
        run._r.extend([fld_begin, instr, fld_sep, fld_end])


def improve_docx_layout(docx_path: Path):
    doc = Document(str(docx_path))
    section = doc.sections[0]
    section.top_margin = Cm(2.2)
    section.bottom_margin = Cm(2.2)
    section.left_margin = Cm(2.3)
    section.right_margin = Cm(2.3)

    toc_p = find_toc_paragraph(doc)
    if toc_p is not None:
        toc_p.text = "目录"

    tables = merge_fragmented_tables(doc)
    rebuilt_tables = []
    for table in tables:
        rebuilt_tables.append(rebuild_table_native(doc, table))

    style_paragraphs(doc)
    style_generation_date_paragraph(doc)
    add_page_numbers(doc)
    doc.save(str(docx_path))




def validate_markdown(md_path: Path, validator_script: Path):
    ensure_exists(validator_script, "validator script")
    python_cmd = sys.executable if sys.executable else "python"
    run([python_cmd, str(validator_script), str(md_path)])

def convert_to_docx(md_path: Path, out_docx: Path, reference_docx: Path):
    cmd = [
        "pandoc",
        str(md_path),
        "-o",
        str(out_docx),
        "--from",
        MARKDOWN_EXTENSIONS,
        "--reference-doc",
        str(reference_docx),
        "--number-sections",
        "--wrap=none",
    ]
    run(cmd)
    improve_docx_layout(out_docx)


def convert_to_pdf(md_path: Path, out_pdf: Path, css_path: Path):
    html_path = out_pdf.with_suffix(".html")
    try:
        # 读取 Markdown 内容
        md_text = md_path.read_text(encoding="utf-8")
        
        # 保留目录章节，不删除，确保与 Markdown 格式一致
        # 将 Markdown 内容写入临时文件
        temp_md_path = md_path.with_name(md_path.stem + "_temp" + md_path.suffix)
        temp_md_path.write_text(md_text, encoding="utf-8")
        
        # 读取 CSS 内容
        css_content = css_path.read_text(encoding="utf-8")
        
        # 生成 HTML（不使用 --toc，避免 Pandoc 自动生成目录）
        # Markdown 中的目录章节会被保留，确保与 Markdown 格式一致
        run([
            "pandoc",
            str(temp_md_path),
            "-o",
            str(html_path),
            "--standalone",
            "--from",
            MARKDOWN_EXTENSIONS,
            "--metadata",
            "title=行业尽调报告",
            "--wrap=none",
        ])
        
        # 将 CSS 内容内嵌到 HTML 中
        html_content = html_path.read_text(encoding="utf-8")
        # 在 </head> 之前插入 CSS
        css_insert = f'<style type="text/css">\n{css_content}\n</style>'
        html_content = html_content.replace('</head>', f'{css_insert}\n</head>')
        # 移除可能存在的外部 CSS 链接
        html_content = re.sub(r'<link rel="stylesheet" href="[^"]*" />', '', html_content)
        html_path.write_text(html_content, encoding="utf-8")
        
        from weasyprint import HTML
        HTML(filename=str(html_path)).write_pdf(str(out_pdf))
    finally:
        # 清理临时文件
        if html_path.exists():
            html_path.unlink()
        if 'temp_md_path' in locals() and temp_md_path.exists():
            temp_md_path.unlink()


def main():
    parser = argparse.ArgumentParser(description="Convert industry DD markdown report to DOCX and PDF")
    parser.add_argument("markdown_path", help="Path to markdown report")
    parser.add_argument("--company", required=True, help="Company name for output filenames")
    parser.add_argument("--output-dir", default=None, help="Optional output directory")
    parser.add_argument("--reference-doc", default=None, help="Optional reference docx path")
    parser.add_argument("--css", default=None, help="Optional css path for pdf")
    args = parser.parse_args()

    md_path = Path(args.markdown_path).resolve()
    ensure_exists(md_path, "markdown file")
    dated_md_path = ensure_generation_date_line(md_path)

    script_dir = Path(__file__).resolve().parent
    skill_root = script_dir.parent
    reference_docx = Path(args.reference_doc).resolve() if args.reference_doc else skill_root / "assets" / "reference.docx"
    css_path = Path(args.css).resolve() if args.css else skill_root / "assets" / "report.css"
    validator_script = skill_root / "scripts" / "validate_report.py"
    ensure_exists(reference_docx, "reference docx")
    ensure_exists(css_path, "css file")
    ensure_exists(validator_script, "validator script")

    output_dir = Path(args.output_dir).resolve() if args.output_dir else md_path.parent
    output_dir.mkdir(parents=True, exist_ok=True)

    base_name = f"{args.company}行业尽调报告"
    out_docx = output_dir / f"{base_name}.docx"
    out_pdf = output_dir / f"{base_name}.pdf"

    if shutil.which("pandoc") is None:
        raise EnvironmentError("pandoc is required but not found in PATH")

    # 先校验报告，未通过则终止转换，避免交付不合规文件
    try:
        validate_markdown(dated_md_path, validator_script)
        print("[INFO] 校验通过")
    except RuntimeError as e:
        raise RuntimeError(
            f"报告校验未通过，请先修复 Markdown 后再转换：{e}"
        )

    try:
        convert_to_docx(dated_md_path, out_docx, reference_docx)
        print(f"[OK] docx: {out_docx}")
    except Exception as e:
        print(f"[ERROR] Word 转换失败: {e}", file=sys.stderr)
        out_docx = None

    try:
        convert_to_pdf(dated_md_path, out_pdf, css_path)
        print(f"[OK] pdf: {out_pdf}")
    except Exception as e:
        print(f"[ERROR] PDF 转换失败: {e}", file=sys.stderr)
        out_pdf = None

    print(f"[OK] markdown: {md_path}")
    
    # 输出最终状态
    if out_docx is None:
        print("[SUMMARY] Word 文件生成失败", file=sys.stderr)
    if out_pdf is None:
        print("[SUMMARY] PDF 文件生成失败", file=sys.stderr)
    
    # 清理临时文件
    if dated_md_path.exists():
        dated_md_path.unlink()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        sys.exit(1)
