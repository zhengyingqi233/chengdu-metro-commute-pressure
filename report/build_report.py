# -*- coding: utf-8 -*-
"""按《个人项目报告写作》规范生成个人项目报告 docx。

输出：report/成都地铁通勤压力_个人项目报告.docx
后续由 Word COM 更新目录并导出 PDF。
"""
from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
import docx.opc.constants

BASE = Path(__file__).resolve().parents[1]
FIG = BASE / "eval" / "figures"
OUT_DIR = Path(__file__).resolve().parent
OUT_DOCX = OUT_DIR / "数据分析与可视化个人项目报告-42513092-郑滢琪.docx"

STUDENT_ID = "42513092"
STUDENT_NAME = "郑滢琪"
COURSE = "数据分析与可视化"
DATE_CN = "2026 年 12 月 23 日"
REPO = "https://github.com/zhengyingqi233/chengdu-metro-commute-pressure"
APP_URL = "https://chengdu-metro-commute-pressure-dkuknnajcpayxhytzt9ktx.streamlit.app/"

TITLE = "成都地铁线网布局与通勤压力可视化分析"
SUBTITLE = "——基于公开线网数据与分线客流的 A→B 通勤压力指数"


# ---------------- 基础样式工具 ----------------
def set_run_font(run, east="宋体", ascii_="Times New Roman", size=10.5, bold=None, color=None):
    run.font.name = ascii_
    run.font.size = Pt(size)
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:eastAsia"), east)
    rfonts.set(qn("w:ascii"), ascii_)
    rfonts.set(qn("w:hAnsi"), ascii_)
    if bold is not None:
        run.font.bold = bold
    if color is not None:
        run.font.color.rgb = RGBColor(*color)


def style_font(style, east, ascii_, size, bold=False, color=(0, 0, 0)):
    style.font.name = ascii_
    style.font.size = Pt(size)
    style.font.bold = bold
    style.font.color.rgb = RGBColor(*color)
    rpr = style.element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:eastAsia"), east)
    rfonts.set(qn("w:ascii"), ascii_)
    rfonts.set(qn("w:hAnsi"), ascii_)


def add_rich(paragraph, text, east="宋体", ascii_="Times New Roman", size=10.5, base_bold=False):
    """解析 **加粗** 标记并写入多个 run。"""
    parts = text.split("**")
    for i, seg in enumerate(parts):
        if not seg:
            continue
        run = paragraph.add_run(seg)
        bold = True if (i % 2 == 1) else base_bold
        set_run_font(run, east=east, ascii_=ascii_, size=size, bold=bold)


def add_hyperlink(paragraph, url, text, size=9.5, east="宋体"):
    r_id = paragraph.part.relate_to(
        url, docx.opc.constants.RELATIONSHIP_TYPE.HYPERLINK, is_external=True
    )
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), r_id)
    new_run = OxmlElement("w:r")
    rpr = OxmlElement("w:rPr")
    rfonts = OxmlElement("w:rFonts")
    rfonts.set(qn("w:eastAsia"), east)
    rfonts.set(qn("w:ascii"), "Times New Roman")
    rfonts.set(qn("w:hAnsi"), "Times New Roman")
    rpr.append(rfonts)
    color = OxmlElement("w:color")
    color.set(qn("w:val"), "1F4E79")
    rpr.append(color)
    u = OxmlElement("w:u")
    u.set(qn("w:val"), "single")
    rpr.append(u)
    sz = OxmlElement("w:sz")
    sz.set(qn("w:val"), str(int(size * 2)))
    rpr.append(sz)
    new_run.append(rpr)
    t = OxmlElement("w:t")
    t.text = text
    new_run.append(t)
    hyperlink.append(new_run)
    paragraph._p.append(hyperlink)


def shade_cell(cell, hex_color):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_color)
    tcPr.append(shd)


def set_cell_margins(table, top=40, bottom=40, left=80, right=80):
    tblPr = table._tbl.tblPr
    mar = OxmlElement("w:tblCellMar")
    for tag, val in (("top", top), ("left", left), ("bottom", bottom), ("right", right)):
        node = OxmlElement(f"w:{tag}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        mar.append(node)
    tblPr.append(mar)


def repeat_header(row):
    trPr = row._tr.get_or_add_trPr()
    header = OxmlElement("w:tblHeader")
    header.set(qn("w:val"), "true")
    trPr.append(header)


def cant_split(row):
    trPr = row._tr.get_or_add_trPr()
    cs = OxmlElement("w:cantSplit")
    cs.set(qn("w:val"), "true")
    trPr.append(cs)


def add_page_field(paragraph):
    run = paragraph.add_run("第 ")
    set_run_font(run, size=9)
    fld = OxmlElement("w:fldSimple")
    fld.set(qn("w:instr"), " PAGE ")
    r = OxmlElement("w:r")
    rpr = OxmlElement("w:rPr")
    sz = OxmlElement("w:sz")
    sz.set(qn("w:val"), "18")
    rpr.append(sz)
    r.append(rpr)
    t = OxmlElement("w:t")
    t.text = "1"
    r.append(t)
    fld.append(r)
    paragraph._p.append(fld)
    run2 = paragraph.add_run(" 页")
    set_run_font(run2, size=9)


def add_toc(doc):
    para = doc.add_paragraph()
    para.paragraph_format.line_spacing = 1.5
    run = para.add_run()
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    fld_begin.set(qn("w:dirty"), "true")
    run._r.append(fld_begin)
    run2 = para.add_run()
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = r'TOC \o "1-2" \h \z \u'
    run2._r.append(instr)
    run3 = para.add_run()
    sep = OxmlElement("w:fldChar")
    sep.set(qn("w:fldCharType"), "separate")
    run3._r.append(sep)
    run4 = para.add_run("打开文档后目录会自动更新；若未更新，可右键选择“更新域”。")
    set_run_font(run4, size=9, color=(0x80, 0x80, 0x80))
    run5 = para.add_run()
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run5._r.append(end)


# ---------------- 文档与样式 ----------------
doc = Document()

sec1 = doc.sections[0]
sec1.page_width = Cm(21.0)
sec1.page_height = Cm(29.7)
sec1.top_margin = Cm(2.5)
sec1.bottom_margin = Cm(2.4)
sec1.left_margin = Cm(2.6)
sec1.right_margin = Cm(2.6)
sec1.header_distance = Cm(1.4)
sec1.footer_distance = Cm(1.4)

normal = doc.styles["Normal"]
style_font(normal, "宋体", "Times New Roman", 10.5)
pf = normal.paragraph_format
pf.line_spacing = 1.4
pf.space_before = Pt(0)
pf.space_after = Pt(2)
pf.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY

h1 = doc.styles["Heading 1"]
style_font(h1, "黑体", "Times New Roman", 15.5, bold=True)
h1.paragraph_format.space_before = Pt(18)
h1.paragraph_format.space_after = Pt(8)
h1.paragraph_format.line_spacing = 1.25
h1.paragraph_format.keep_with_next = True
h1.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT

h2 = doc.styles["Heading 2"]
style_font(h2, "黑体", "Times New Roman", 12, bold=True)
h2.paragraph_format.space_before = Pt(12)
h2.paragraph_format.space_after = Pt(5)
h2.paragraph_format.line_spacing = 1.25
h2.paragraph_format.keep_with_next = True
h2.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT


# ---------------- 结构 helpers ----------------
def h1_(text, toc=True):
    p = doc.add_heading(text, level=1)
    return p


def h2_(text):
    p = doc.add_heading(text, level=2)
    return p


def p_(text, indent=True, size=10.5, align=None, space_after=3, color=None):
    para = doc.add_paragraph()
    para.paragraph_format.first_line_indent = Cm(0.74) if indent else Cm(0)
    para.paragraph_format.space_after = Pt(space_after)
    para.paragraph_format.line_spacing = 1.4
    if align == "center":
        para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    elif align == "left":
        para.alignment = WD_ALIGN_PARAGRAPH.LEFT
    add_rich(para, text, size=size)
    if color:
        for run in para.runs:
            run.font.color.rgb = RGBColor(*color)
    return para


def li_(text):
    para = doc.add_paragraph()
    para.paragraph_format.left_indent = Cm(0.74)
    para.paragraph_format.first_line_indent = Cm(-0.37)
    para.paragraph_format.space_after = Pt(2)
    para.paragraph_format.line_spacing = 1.4
    add_rich(para, "· " + text)
    return para


def caption_(text, before=True):
    para = doc.add_paragraph()
    para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    para.paragraph_format.space_before = Pt(6 if before else 4)
    para.paragraph_format.space_after = Pt(3 if before else 8)
    para.paragraph_format.keep_with_next = before
    para.paragraph_format.first_line_indent = Cm(0)
    run = para.add_run(text)
    set_run_font(run, east="黑体", ascii_="Times New Roman", size=9.2, bold=True, color=(0x22, 0x22, 0x22))
    return para


def table_(caption, headers, rows, widths, note=None, font_size=9.0, keep=False):
    caption_(caption, before=True)
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    set_cell_margins(table)
    hdr = table.rows[0]
    repeat_header(hdr)
    for i, text in enumerate(headers):
        cell = hdr.cells[i]
        cell.width = Cm(widths[i])
        cell.text = ""
        para = cell.paragraphs[0]
        para.paragraph_format.first_line_indent = Cm(0)
        para.paragraph_format.space_after = Pt(0)
        para.paragraph_format.line_spacing = 1.15
        para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = para.add_run(text)
        set_run_font(run, east="黑体", ascii_="Times New Roman", size=font_size, bold=True, color=(0x1F, 0x2A, 0x44))
        shade_cell(cell, "E6EDF6")
    for r_idx, row in enumerate(rows):
        tr = table.add_row()
        cant_split(tr)
        for i, text in enumerate(row):
            cell = tr.cells[i]
            cell.width = Cm(widths[i])
            cell.text = ""
            para = cell.paragraphs[0]
            para.paragraph_format.first_line_indent = Cm(0)
            para.paragraph_format.space_after = Pt(0)
            para.paragraph_format.line_spacing = 1.15
            if i > 0 and len(str(text)) <= 14:
                para.alignment = WD_ALIGN_PARAGRAPH.CENTER
            add_rich(para, str(text), size=font_size)
            if r_idx % 2 == 1:
                shade_cell(cell, "F7F9FC")
    if keep:
        for row in table.rows[:-1]:
            for cell in row.cells:
                for para in cell.paragraphs:
                    para.paragraph_format.keep_with_next = True
    if note:
        para = doc.add_paragraph()
        para.paragraph_format.first_line_indent = Cm(0)
        para.paragraph_format.space_before = Pt(2)
        para.paragraph_format.space_after = Pt(8)
        para.paragraph_format.line_spacing = 1.2
        run = para.add_run(note)
        set_run_font(run, east="宋体", ascii_="Times New Roman", size=8.3, color=(0x55, 0x55, 0x55))
    else:
        doc.add_paragraph().paragraph_format.space_after = Pt(2)
    return table


def figure_(filename, caption, width_cm=14.6, note=None):
    para = doc.add_paragraph()
    para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    para.paragraph_format.first_line_indent = Cm(0)
    para.paragraph_format.space_before = Pt(6)
    para.paragraph_format.space_after = Pt(2)
    para.paragraph_format.keep_with_next = True
    run = para.add_run()
    run.add_picture(str(FIG / filename), width=Cm(width_cm))
    cap_para = caption_(caption, before=False)
    if note:
        cap_para.paragraph_format.keep_with_next = True
        np = doc.add_paragraph()
        np.paragraph_format.first_line_indent = Cm(0)
        np.paragraph_format.space_after = Pt(8)
        np.paragraph_format.line_spacing = 1.2
        r = np.add_run(note)
        set_run_font(r, size=8.3, color=(0x55, 0x55, 0x55))


# ================= 封面 =================
for _ in range(3):
    blank = doc.add_paragraph()
    blank.paragraph_format.space_after = Pt(0)

p_course = doc.add_paragraph()
p_course.alignment = WD_ALIGN_PARAGRAPH.CENTER
r = p_course.add_run(f"《{COURSE}》个人项目报告")
set_run_font(r, east="黑体", ascii_="Times New Roman", size=14, bold=False, color=(0x40, 0x40, 0x40))

for _ in range(2):
    blank = doc.add_paragraph()
    blank.paragraph_format.space_after = Pt(0)

p_title = doc.add_paragraph()
p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
p_title.paragraph_format.space_after = Pt(6)
r = p_title.add_run(TITLE)
set_run_font(r, east="黑体", ascii_="Times New Roman", size=24, bold=True, color=(0x14, 0x2A, 0x4B))

p_sub = doc.add_paragraph()
p_sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
p_sub.paragraph_format.space_after = Pt(10)
r = p_sub.add_run(SUBTITLE)
set_run_font(r, east="楷体", ascii_="Times New Roman", size=13, color=(0x33, 0x33, 0x33))

line = doc.add_paragraph()
line.alignment = WD_ALIGN_PARAGRAPH.CENTER
pPr = line._p.get_or_add_pPr()
pBdr = OxmlElement("w:pBdr")
bottom = OxmlElement("w:bottom")
bottom.set(qn("w:val"), "single")
bottom.set(qn("w:sz"), "8")
bottom.set(qn("w:space"), "1")
bottom.set(qn("w:color"), "1F4E79")
pBdr.append(bottom)
pPr.append(pBdr)
line.paragraph_format.space_after = Pt(26)

for text in [f"学    号：{STUDENT_ID}", f"姓    名：{STUDENT_NAME}", f"课    程：{COURSE}", f"日    期：{DATE_CN}"]:
    para = doc.add_paragraph()
    para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    para.paragraph_format.space_after = Pt(8)
    r = para.add_run(text)
    set_run_font(r, east="宋体", ascii_="Times New Roman", size=12)

for _ in range(2):
    blank = doc.add_paragraph()
    blank.paragraph_format.space_after = Pt(0)

para = doc.add_paragraph()
para.alignment = WD_ALIGN_PARAGRAPH.CENTER
para.paragraph_format.space_after = Pt(3)
r = para.add_run("产品地址：")
set_run_font(r, size=9.5, color=(0x55, 0x55, 0x55))
add_hyperlink(para, APP_URL, APP_URL, size=9.2)

para = doc.add_paragraph()
para.alignment = WD_ALIGN_PARAGRAPH.CENTER
para.paragraph_format.space_after = Pt(0)
r = para.add_run("代码仓库：")
set_run_font(r, size=9.5, color=(0x55, 0x55, 0x55))
add_hyperlink(para, REPO, REPO, size=9.2)

# ================= 第二节：目录 / 摘要 / 正文 =================
sec2 = doc.add_section(WD_SECTION.NEW_PAGE)
sec2.page_width = Cm(21.0)
sec2.page_height = Cm(29.7)
sec2.top_margin = Cm(2.5)
sec2.bottom_margin = Cm(2.4)
sec2.left_margin = Cm(2.6)
sec2.right_margin = Cm(2.6)
sec2.header_distance = Cm(1.4)
sec2.footer_distance = Cm(1.4)

# 页码从 1 开始
pgNum = OxmlElement("w:pgNumType")
pgNum.set(qn("w:start"), "1")
sec2._sectPr.append(pgNum)

sec2.header.is_linked_to_previous = False
hp = sec2.header.paragraphs[0]
hp.alignment = WD_ALIGN_PARAGRAPH.CENTER
hp.paragraph_format.space_after = Pt(0)
hr = hp.add_run(TITLE)
set_run_font(hr, size=8.5, color=(0x7F, 0x7F, 0x7F))

sec2.footer.is_linked_to_previous = False
fp = sec2.footer.paragraphs[0]
fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
fp.paragraph_format.space_after = Pt(0)
add_page_field(fp)

# 目录
p_toc = doc.add_paragraph()
p_toc.alignment = WD_ALIGN_PARAGRAPH.CENTER
p_toc.paragraph_format.space_before = Pt(6)
p_toc.paragraph_format.space_after = Pt(10)
r = p_toc.add_run("目  录")
set_run_font(r, east="黑体", ascii_="Times New Roman", size=16, bold=True)
add_toc(doc)

doc.add_page_break()

# ================= 摘要 =================
h1_("摘  要")
p_(
    "成都地铁已进入网络化运营阶段。截至 2026 年 10 月，成都轨道交通运营里程 758 公里、累计客运量 180 亿人次、日均客运量近 650 万人次（成都轨道集团，2026）。线网变密之后，通勤者的体感差异越来越多地落在“从 A 到 B 要不要换乘、绕不绕、车上挤不挤”，但公开渠道只有线网每日总量，没有分线、分时的负荷数据，地图产品也只给路径和时长。"
)
p_(
    "本项目用可复现的公开数据做一个回答“成都地铁哪里不方便、从 A 到 B 这一趟压力大不大”的可视化产品。线网数据通过爬虫从高德公开线网回退获取，官方每日客流来自成都轨道集团官网与官方微博（6 天），分线客流采用第三方整理的 2024 年 1–4 月月报（13 条线）。页面用 Streamlit 组织为线网几何、换乘可达性、需求负荷和 A→B 通勤压力指数四个模块；压力指数由车上负荷（60%）、换乘负担（25%）、绕行（15%）合成为 0–100 分，并以全量 132,860 个有向站对得分的第 40/70/90 百分位（48.2/60.7/69.9）定级。"
)
p_(
    "评估结果：四个月分线月报的加总与月报自身线网日均偏差 0.00%，线网口径为 17 条线、365 站、82 座换乘站、431 段物理区间、平均站距 1.55 公里，站距 ≥2 公里的区段 61 段；13 条线的客流强度与平均站距的 Spearman 相关为 −0.53，说明“站距大不等于压力大”。压力指数与只看车上负荷、只看换乘、只看绕行、只看总耗时四个单指标基线的排名相关分别为 0.85、0.33、0.33、−0.07；五组权重扰动下与基准的排名相关为 0.97–0.98（等权 0.84）；四个示例站对的 4 个月得分 95% 置信半宽在 0.35–2.1 分之间。"
)
p_(
    "结论：该产品能在公开数据约束下稳定给出站对之间的相对压力排序并解释构成，适合课堂演示与出行比较；它依赖线级月均客流，不能替代断面满载率，也无法回答“今天早高峰这一班挤不挤”。"
)
p_("**关键词：**城市轨道交通；通勤压力；换乘系数；复合指标；数据可视化", indent=False)

doc.add_page_break()

# ================= 1 引言 =================
h1_("1 引言")
p_(
    "成都轨道交通的规模已经进入全国前列。官网公开数据显示，截至 2026 年 10 月，运营里程 758 公里、累计客运量 180 亿人次、日均客运量近 650 万人次，2025 年 12 月 31 日单日线网客运量峰值达到 1003.09 万人次；同一时期公布的“800 米覆盖通勤比重”为 35%（成都轨道集团，2026）。这些数字说明地铁已经是成都通勤的骨架，但也提示另一个问题：线网规模指标回答不了“对某个具体的人、某一段具体的通勤，到底方不方便”。"
)
p_(
    "乘客的感受差异，往往不在“附近有没有地铁站”，而在三件更细的事：家到车站要走多远、路上要不要换乘、换乘和车厢里挤不挤。公开数据恰好在这三件事上是缺位的：官网和官方微博每天只公布线网总客流；高德、百度地图的公交路径能给出时间和换乘次数，但没有客流负荷；学术研究和行业标准里更细的指标，例如断面满载率、换乘站运力匹配度，依赖运营企业的闸机、列车定员和开行数据（GB/T 38374—2019；樊茜琪，2022），个人无法获得。于是出现了一个空档：**公开数据能画出线网，也能给出总量，但回答不了“从 A 到 B 这一趟挤不挤”。**"
)
p_(
    "本项目的目标用户有三类：准备在成都通勤或搬家的普通乘客，需要在两条可选路径之间做比较；交通管理、规划课程的教师与同学，需要一个可讲清口径、可当场演示的案例；以及数据可视化课程的学习者，需要一条从“抓数据”到“做产品”再到“评估指标”的完整链路。产品的价值主张是：**用公开数据把“通勤不方便”拆成可计算、可解释、可复算的指标，并在页面上把指标的边界一并交代清楚。**"
)
p_(
    "项目的创新点集中在三处。第一，把线网几何（站距、换乘、绕行）和需求侧的客流强度放进同一套可比较口径，并用第三方 2024 年月报的 13 条线分线数据补上“哪条线负荷重”这一层。第二，针对课堂追问提出 A→B 通勤压力指数：60% 车上负荷、25% 换乘负担、15% 绕行，分级不用拍定的分数，而是对全量 132,860 个有向站对算一遍后取 P40/P70/P90 三个分位点；同时做了权重扰动、单指标基线对照、四个月分线数据的置信区间，回答“这个指数靠不靠谱”。第三，得到一个和直觉相反、但有数据支持的结论：站距大的市域快线并不等于通勤压力大，13 条线中平均站距与客流强度的 Spearman 相关为 −0.53，客流集中在站距反而更密的 1、2、3、7 号线上。"
)
p_(
    "报告余下部分安排如下：第 2 章从文献、竞品和用户三方面说明调研依据；第 3 章给出需求定义、数据方案、技术选择与评估设计；第 4 章说明数据采集预处理、模型选择和迭代取舍；第 5 章报告技术评估与用户评估结果；第 6 章总结结论、不足与改进计划。"
)

# ================= 2 调研 =================
h1_("2 调研")
h2_("2.1 文献调研")
p_(
    "**官方指标体系提供了术语和维度。**GB/T 38374—2019《城市轨道交通运营指标体系》把客流指标分为基础客流、拥挤情况、出行特征、强度和客流不均衡五类，其中拥挤情况用“断面满载率”和“高峰小时站台单位面积服务人次”度量，出行特征包含平均运距、线网换乘系数与换乘比例，强度包含客运强度与客流密度。断面满载率的定义是单位时间内运营线路单向断面客流量与相应断面运力的比值，也称断面拥挤度。这组指标是“挤不挤”的官方口径，也决定了本项目的取舍：**没有断面客流和列车定员，就不能声称测的是拥挤度，只能做相对比较。**"
)
p_(
    "**换乘系数说明“换一次”是什么水平。**GB/T 51150—2016《城市轨道交通客流预测规范》把换乘系数定义为线网客流量与进站客流量之比；季登极、顾保南（2019）统计 2015–2017 年中国内地城市的运营线网，发现换乘系数随线路条数增加而上升：2 条线线网均值 1.17，3 条线 1.35，4–9 条线 1.43，10 条及以上 1.78。成都现有 17 条线，属于“10 条以上”一档，这意味着平均每位进站乘客约换乘 0.78 次，**换 1 次是常态，换 2 次才明显高于平均**。这是压力指数里“换 0 次 0 分、换 1 次 40 分、换 2 次 70 分”分段的锚点。"
)
p_(
    "**换乘站研究说明更细的指标需要哪些数据。**樊茜琪（2022）针对换乘站客流匹配，引入进站断面满载率、换乘满载率、离站断面满载率，并参照服务质量评估给出分级：满载率低于 80% 为良好，80%–100% 为一般，100%–130% 为较差，130% 及以上为差。该研究同时指出，三线及以上换乘站和分级阈值的划定仍有局限。这提示本项目两个问题：一是分级阈值要有来源或检验，不能只凭主观；二是公开数据无法复现这类指标，只能用代理变量。"
)
p_(
    "**复合指标的方法论提供了检验清单。**OECD 与欧盟联合研究中心（2008）在《构建复合指标手册》中给出十步流程：理论框架、指标选择、缺失值处理、多变量分析、归一化、加权、聚合、稳健性与敏感性分析、回到原始数据、展示与说明。该手册强调权重不可避免带有规范性，关键不是假装客观，而是把权重来源写清楚、做敏感性分析并公开结果。本项目借鉴这一思路：先搭“负荷—换乘—绕行”框架，再做 min-max 归一化与加权聚合，最后用权重扰动和分位定级做稳健性检查。"
)
p_(
    "**可视化与路径算法**方面，Vega-Lite 用声明式语法把交互图表编码成 JSON（Satyanarayan et al.，2017），本项目的图表用其 Python 接口 Altair 生成；最短路采用 Dijkstra（1959）的标号法，页面把“站点 + 线路”作为状态并把换乘时间折入边权。"
)
p_(
    "综合来看，现有研究在运营侧指标上做得很细，但要么依赖企业内部数据，要么停留在全网平均；面向普通乘客、只用公开数据、能对任意 A→B 给出可解释相对评分的指标仍然缺位。本项目不试图超越官方满载率，而是补这个空档：给出站对之间的相对比较，并把不确定性讲清楚。"
)

h2_("2.2 业界对标产品调研").paragraph_format.page_break_before = True
p_(
    "为了确定产品边界，调研了 2026 年 12 月可公开访问的五类产品或工具，比较它们的数据、视角与能否回答“A→B 这一趟挤不挤”，结果见表 1。"
)
table_(
    "表 1  对标产品与工具矩阵",
    ["产品 / 工具", "数据与视角", "能否回答 A→B 挤不挤", "局限与可借鉴之处"],
    [
        ["成都地铁 App、官方微博", "官方每日线网客流、运营公告、线路图", "否", "只有总量和公告，没有分线、区间负荷；可借鉴其数据权威性"],
        ["高德 / 百度地图公交", "全网路径规划，输出时间、换乘次数、票价", "否", "没有客流负荷维度；“起终点”交互和路径表可直接借鉴"],
        ["北京地铁应急指挥中心满载率监测（公开报道）", "5 分钟 / 小时断面满载率，绿、黄、棕、红分级预警", "运营侧可判断区间拥挤，但不是个体站对查询", "给出“满载率”官方口径和分级颜色；公开端拿不到明细数据"],
        ["GTFS 可达性工具（如等时圈分析）", "站点可达性、换乘次数", "部分：只有结构可达性", "不含需求强度；本项目在其上补客流强度与绕行"],
        ["本项目", "公开线网 + 官方每日总量 + 第三方 2024 分线月报", "是（相对比较）", "线级月均、非分时断面；定位为教学与出行比较，不替代官方拥挤度"],
    ],
    widths=[3.5, 4.5, 3.6, 4.0],
    note="注：表中产品信息来自公开页面与公开报道（学习强国，2020；成都轨道集团，2026），检索时间为 2026-12-23。",
    keep=True,
)
p_(
    "对比后的差异化定位是：**运营侧产品掌握实时满载率，但只对内部或大屏开放；地图产品掌握路径，但没有负荷维度；本项目在公开数据约束下补“相对压力评分 + 三项可解释分 + 分位定级”这一层**。它不是官方拥挤度的替代品，而是把“这一趟大概有多折腾”变成可比较、可复算的数字。"
)

h2_("2.3 用户调研")
p_(
    "在 2026 年 12 月 22 日的课堂演示中，产品以约 6 分钟的讲解加现场操作呈现，对象为任课教师与同班同学。演示后的问答和非正式交流集中暴露了三点：一是线网几何、站距、换乘结构都容易看懂，但**“到底怎么判断 A 到 B 挤不挤”没有落点**，教师直接追问需要一个衡量指标；二是现场对第三方分线月报的来源有疑问，需要说明“非官方接口、2024 年、13 条线”的口径；三是希望“自己选两个站，马上得到一个数”，而不是只看全网的静态图。"
)
p_(
    "这三条需求被归纳为：一个可比较的单一数值、能拆开解释的构成、以及可信的数据边界。第 3 章的需求映射和第 4 章的指标迭代都是围绕这三条展开的。需要说明的是，课堂问答属于开放式的非结构化反馈，样本只有教师和少量同学，不能当作统计意义上的用户研究；因此 5.2 节另行设计了结构化问卷，用于正式的用户评估。"
)

# ================= 3 设计 =================
h1_("3 数据分析产品设计")
h2_("3.1 需求定义")
p_(
    "把调研得到的问题逐条映射到页面功能与计算口径，形成表 2。映射的原则是：每一个可视化模块都要对应一个明确的问题和一套可复算的口径，宁可少画一张图，也不放没有结论的装饰性图表。"
)
table_(
    "表 2  问题—功能映射",
    ["要回答的问题", "页面功能", "关键口径 / 说明", "对应章节"],
    [
        ["哪些地方站点稀、站距大？", "全网站点地图、缺口阈值滑块、超距区段表", "阈值默认 2000 米、可调；相邻站按物理区间去重", "4.1"],
        ["换乘压力集中在哪？", "换乘站识别、最少换乘次数可达性、900 米内异名站对", "站名并集判定换乘站；0-1 BFS 算最少换乘", "4.1"],
        ["哪条线负荷重？", "官方每日客流、分线月报柱图、站距—强度散点", "线网合计与地铁口径分开；客流强度 = 月日均 ÷ 官方里程", "4.1"],
        ["从 A 到 B 挤不挤、折腾不折腾？", "起终点选择、压力指数、三项得分、路径与分段强度表", "60% 负荷 + 25% 换乘 + 15% 绕行；P40/P70/P90 分位定级", "3.4、5.1"],
        ["数据能不能信？", "来源标注、口径差异与边界说明（折叠面板）", "抓取时间写入 CSV；第三方来源显式标注", "4.1、6.2"],
    ],
    widths=[3.6, 4.8, 5.4, 1.8],
)
p_(
    "此外还有一条隐性需求来自页面本身：内容要控制在一屏之内讲完。早期版本把校核表、参考客流、第三方数据都铺在主页面，演示时滚动多次才能到重点，因此后续把次要内容折叠为“附：”面板，表格只展示前 12 行，完整数据保留在 CSV 中（见 4.3 节）。"
)

h2_("3.2 数据方案")
p_(
    "数据分三层：描述几何的线网表、描述总量的官方客流、描述分线的第三方月报。三层的来源、粒度与用途见表 3。选择“CSV 文件 + 爬虫脚本”而不是数据库，是因为数据规模小（431 段物理区间、13 条线 52 行月报），CSV 可以直接进版本库、便于课堂审计，也便于把抓取时间（fetched_at）作为证据保留。"
)
table_(
    "表 3  数据方案",
    ["数据集", "来源与获取", "粒度 / 范围", "用途", "局限"],
    [
        ["stops / routes / segments", "spider.py：高德公开线网（GTFS 目录无成都记录后的回退）", "365 站、431 段物理区间；2026-12-22 抓取", "地图、站距、换乘判定、路径图", "只有已开通站；站间距离为弦长而非轨道里程；不含客流"],
        ["daily_ridership.csv", "demand_spider.py：官网首页 + 官方微博镜像", "6 天（2026-12-16 至 12-21）", "线网日均、工作日 / 周末对比", "只有总量，不能拆到线路"],
        ["official_reference.csv", "官网文章、公开报道、历史帖", "16 条均值 / 峰值指标", "量级对照（2025 日均 615 万、峰值 1003.09 万）", "统计期不同，不能直接与 6 天样本相减"],
        ["line_ridership_monthly.csv", "thirdparty_ridership.py：微信公众号月报", "2024 年 1–4 月 × 13 条线，共 52 行", "分线客流强度、站距—强度对照、压力指数负荷分", "第三方整理、非官方接口；当年只有 13 条线；无分时断面与满载率"],
        ["line_meta.csv", "官网首页线路概览", "16 条线（未列 S3 线）", "官方里程（强度分母）、开通年、官方站数", "与线网表的站数、换乘数口径不同（见 4.1）"],
    ],
    widths=[3.2, 3.9, 3.2, 3.0, 3.1],
    font_size=8.6,
)
p_(
    "口径统一有三条规则。第一，所有“强度”类指标的分母都用官网当前里程，并在页面注明这是 2026 年口径、因此 2024 年的强度会被略微低估。第二，官方每日客流同时保留“地铁客运量”和“线网合计（含市域铁路、有轨电车）”，页面主指标用线网合计，避免与官网“每日客流”对不上。第三，第三方分线月报与官方总量不做直接拼接，只在“强度”这一相对量上使用，并在所有出现位置标注来源与年份。"
)

h2_("3.3 架构与技术选择")
p_(
    "产品是一套四层的单机 Web 应用：数据层是 data/ 下的 CSV；采集层是三个独立爬虫（spider.py、demand_spider.py、thirdparty_ridership.py）；处理层在 app.py 内用 pandas 完成清洗、图构建、Dijkstra 与指数计算，并用 Streamlit 的 cache_data 缓存重复计算；展示层由 pydeck 地图、Altair 图表和 st.dataframe 表格组成；最后通过 GitHub 仓库连接 Streamlit Community Cloud 部署，形成公网可访问的演示地址。"
)
p_(
    "技术选择主要基于四点理由。**Streamlit** 能用纯 Python 把表格、图表、地图和下拉框串成一个可交互页面，不需要写前端，适合课程周期内快速迭代，也便于把口径文字直接放在图旁。**pydeck** 基于 deck.gl，几十到几百个站点、几百条区段的渲染和悬停都比较流畅，且不需要申请地图密钥。**Altair** 的声明式语法让“维度—度量—颜色”一目了然，也方便在报告中复现同一张图。**缓存**方面，全量站对的分位阈值和线网二部图都是按数据快照固定的，用 st.cache_data 缓存后，用户切换起终点只重算一条路径。"
)

h2_("3.4 产品评估方法与指标")
p_(
    "评估分技术评估与用户评估两部分，设计在此定义，结果统一在第 5 章报告。"
)
li_(
    "**T1 数据一致性**：用分线月报加总与月报自身线网日均的偏差、官方两来源在 12-21 的交叉校验、线网统计与官方口径的差异，衡量数据是否处理正确。"
)
li_(
    "**T2 指数稳健性**：把权重在 50/30/20、70/20/10、50/35/15、70/15/15 和等权之间扰动，并把换乘分段换成 0/50/100 的线性方案，计算与基准权重的 Spearman 排名相关和前 10% 站对重合率。对照基准是 60/25/15 的基准权重。"
)
li_(
    "**T3 相对单指标基线的增量**：分别用只看车上负荷、只看换乘次数、只看绕行、只看总耗时四个单指标基线，计算与综合指数的 Spearman 相关和前 10% 重合率，检验综合指数是否只是某个单指标的复述。"
)
li_(
    "**T4 不确定性**：用 2024 年 1–4 月四份月报分别计算分线强度，对每个站对得到 4 个指数值，按 t 分布（自由度 3，t=3.182）给出 95% 置信区间，报告示例站对与 16 个随机站对的区间宽度。"
)
li_(
    "**T5 运行性能**：记录全量 132,860 个有向站对的 Dijkstra 耗时，以及页面冷启动（含阈值计算）时间。"
)
li_(
    "**U1 用户评估**：招募 8–12 名同学或朋友，在公网页面完成 3 个站对查询（犀浦→金融城、龙泉驿→金融城、双流机场2航站楼→天府广场），再用 5 点 Likert 量表评价“是否看懂指数”“三项分能否解释原因”“结果是否符合日常体验”“路径是否合理”“是否愿意再次使用”“数据来源与边界是否讲清楚”。同时记录任务完成率和开放式反馈，反馈按“指标理解、数据信任、视觉交互、功能需求”四类归并，并挂钩到迭代计划。"
)

# ================= 4 开发 =================
h1_("4 数据分析产品开发")
h2_("4.1 数据采集与预处理")
p_(
    "**线网数据**由 spider.py 按“TransitFeeds → Mobility Database → 高德公开线网”的顺序尝试获取。前两个 GTFS 目录因站点停止更新或没有成都记录而失败，最终使用高德的城市线网接口，并对返回的 GCJ-02 坐标做 WGS84 转换。原始数据在进入页面之前做了四处修正，每一处都对应一个具体的错误："
)
li_(
    "**物理区间去重。**同一段区间会在上下行和不同交路里重复出现，因此用两端站名排序后拼接的 pair_key 去重；去重后得到 431 段物理区间，平均站间距 1.547 公里，中位数 1.231 公里，最大 18.2 公里，超过 2000 米的断面 61 段、超过 3000 米的 26 段。"
)
li_(
    "**换乘站判定。**不读高德源数据的 t 标志，改为按站名是否出现在两条以上线路名称里判定，得到 82 座换乘站（官方 80 座）。差出的 2 座来自 18 号线与 19 号线共线的 5 座车站被同名合并后又同时计为换乘；这一点在广州、成都等共线运营线网中都会遇到，属于口径差而非抓取出错。"
)
li_(
    "**异常重复与支线。**4 号线源数据里出现连续两个“凤溪河”，解析时相邻同名站只保留一个；1 号线在四河分为主线和支线，高德给四河的 t=1 只写入 amap_transfer_flag，不计为换乘站。"
)
li_(
    "**站间距是弦长不是里程。**站点间用球面弦长计算，17 条线物理区间合计 666.9 公里；官网 16 条线官方里程合计 714.0 公里，对应弦长 631.0 公里，整体低约 11.6%，单线低 4.4%–10.0%。因此页面上 2000 米的阈值大约相当于 2.1–2.2 公里轨道，这一点在 README 和页面口径说明里都写明。"
)
p_(
    "**官方客流与线路元数据**由 demand_spider.py 抓取。官网首页只给出当日值，两个新浪镜像页只保留最近约 100 条帖文且没有翻页接口，所以逐日样本从两账号合并后回溯到 6 天（2026-12-16 至 12-21）。脚本每次运行按日期合并写入，不会覆盖已有日期；同时用 12-21 的官网“每日客流”678.11 万 = 地铁 671.66 万 + 市域铁路 2.99 万 + 有轨电车 3.46 万 做了两来源交叉校验。此外从官网文章和公开报道中解析出 16 条官方均值与峰值指标，只作量级对照。"
)
p_(
    "**分线客流**由 thirdparty_ridership.py 从微信公众号“轨行川渝Metro Basin”的 2024 年 1–4 月月报中解析，得到 13 条线 × 4 个月共 52 行，每行保留文章标题、发布日期和原文链接。预处理包括：把月日均客流除以官网里程得到客流强度；把四个月分别留存以支持第 5 章的置信区间；对当时尚未开通的 13、27、30 号线和 S3 线，路径经过时用有数据线路的中位数 1.13 万人次/公里·日暂代，并在页面给出黄色提示。校验结果是四个月分线加总与月报自身线网日均的偏差均为 0.00%（例如 2024-01 线网日均 600.36 万，13 线合计 600.38 万）。"
)
p_(
    "**需求侧的结论先于指数出现。**分线强度显示，1、2、3、7 号线四条线承担了四个月平均分线客流的 51.5%（1 号线 78.7 万/日，占 13.4% 最高），它们的平均站间距只有 1.15–1.30 公里；而站距 ≥2 公里的 18、19、10 号线（平均站距 4.08、3.25、2.23 公里）合计只承担 7.7% 的分线客流，客流强度 0.12–0.34 万人次/公里·日，排在末尾。13 条线的平均站距与客流强度秩相关 ρ=−0.53（图 2）。这条证据直接改变了演示的叙事：不能把“站距大”当成“压力大”。"
)
figure_("fig1_spacing_hist.png", "图 1  相邻站间距分布（物理区间 431 段，阈值 2 公里以上 61 段）", width_cm=13.6,
        note="数据来源：data/segments.csv（按 pair_key 去重后的 431 段物理区间），2026-12-22 抓取。")
figure_("fig2_load_vs_spacing.png", "图 2  13 条线路客流强度与平均站间距（Spearman ρ = −0.53）", width_cm=13.6,
        note="数据来源：data/line_ridership_monthly.csv（2024 年 1–4 月月均）与 data/line_meta.csv 官方里程；13、27、30 号线与 S3 线无当年分线数据，未纳入。")
p_(
    "**官方每日客流**的 6 天样本显示，线网合计日均 636.18 万，工作日日均 694.45 万、周末日均 519.63 万；最高为 12-18（周五）752.73 万，最低为 12-20（周日）492.48 万（图 3）。它与官方公开的 2025 年日均 615 万、2026 年暑运日均 644.25 万、国庆假期日均 586.45 万量级一致，但统计期不同，页面只把它当量级参照而不做同比。"
)
figure_("fig3_daily.png", "图 3  官方每日线网客流（2026-12-16 至 12-21，线网合计口径）", width_cm=13.8,
        note="数据来源：data/daily_ridership.csv（成都轨道集团官网与官方微博 @成都地铁、@成都地铁运营 新浪镜像页）。")

h2_("4.2 关键 AI 能力与模型")
p_(
    "需要先说明边界：**本项目没有在产品里引入生成式 AI 功能，也不包含机器学习模型。**课程报告框架里的“AI 能力与模型”一节，在本项目中对应的是两样东西——路线搜索模型和压力指数模型，以及开发过程中对 AI 工具的使用。"
)
p_(
    "**模型选择：规则型可解释模型而不是机器学习。**压力指数没有训练标签：公开渠道拿不到断面满载率，也没有逐条路径的乘客满意度或拥挤感知打分；可用的分线样本只有 13 条线 × 4 个月，站对样本虽有 13 万个但特征只有三个，做监督学习既没有标签，也容易把“看起来复杂”误当成“更准确”。因此选择“Dijkstra 最短路 + 线性加权复合指标”的透明模型：每个输入都能在页面上查到，每个分值都能手算复现。**价值**在于可解释、可审计、可在课堂上当场拆解；**可信度**由三件事支撑：口径来源（国标与行业标准）、权重扰动检验、以及与四个单指标基线的对照。"
)
p_(
    "**路径模型**把“站点 + 所在线路”作为状态，同线乘车按 35 公里/小时计时，同站换线加 6 分钟；这比“站点”作为状态更接近真实出行，因为它能表达“在同一个站换一次线”的时间成本。35 公里/小时是包含停站的城市轨道旅行速度经验值，6 分钟来自多数换乘站的步行加候车时间；两者都是可调的假设，在页面说明中明确列出。"
)
p_(
    "**AI 工具的使用**集中在开发过程：用编程助手辅助写爬虫解析、排查端口与部署问题、生成测试脚本、校对文档文字。经验是：AI 适合做“查错和打草稿”，但不适合替人定指标——它给出的权重和话术往往显得专业却缺少依据，必须追问来源并用代码复算。本报告中的所有数字都由 eval/eval_metrics.py 与 eval/make_figures.py 从 data/ 的 CSV 重新计算得到，不是从 AI 回答里摘抄的。"
)

h2_("4.3 迭代路径与关键取舍")
p_(
    "项目从最初“把线网画出来”到“能回答 A→B 挤不挤”，跨了 8 个有明确触发原因的版本（表 4）。"
)
table_(
    "表 4  版本迭代与决策依据",
    ["阶段 / 提交", "主要改动", "触发原因与决策依据"],
    [
        ["初始化与线网抓取（a90b3b0、96ede9f）", "接入高德线网，导出 stops / routes / segments / stop_times", "GTFS 目录无成都记录，确定回退方案；先把地图跑通"],
        ["去重与口径修正（e94e083）", "物理区间 pair_key 去重、换乘站按站名并集、处理凤溪河与四河", "发现重复区间导致站距与缺口数虚高、换乘数 82 与官方 80 对不上；口径比图形优先"],
        ["官方客流与换乘可达性（45590a1、5f87c3a、069a8cf、492d96e）", "增加官网与微博客流、线路元数据、参考均值、0-1 BFS 换乘可达性", "只有几何不够，“换乘压力”需要结构代理；官方总量补上需求侧锚点"],
        ["第三方分线客流（333663e、1216522）", "分线月报、客流强度、站距—强度散点；改写模块措辞", "发现“站距大等于压力大”方向会讲反，引入需求侧校准；区分结构代理与实测拥挤"],
        ["页面精简（de332db）", "次要模块折叠、长表截断、每日客流改并排柱图", "课堂 6 分钟讲不完；减少滚动与堆叠误读"],
        ["A→B 通勤压力指数（09c1892）", "起终点选择、三项分、路径表、边界说明", "课堂汇报后教师追问“到底怎么判断 A 到 B 挤不挤”，缺一个可比较的衡量指标"],
        ["分位定级与评估复算（b69fb34）", "分级改用全站对 P40/P70/P90；补 eval 脚本与敏感性、置信区间", "固定阈值 35/55/70 只是经验值，与站对分布不一致（仅 57.3% 站对分类一致）；改为数据驱动的分位切点"],
    ],
    widths=[3.7, 6.1, 5.9],
    font_size=8.6,
)
p_(
    "几个关键取舍值得说明。**路径选择按总时间最短而不是换乘最少**：换乘最少的路线可能绕行很远，时间最短更贴近乘客实际选择；换乘成本已经通过 6 分钟惩罚进入路径权重，并在指数里单独计分，不会重复放大。**分线数据用 2024 年月报而不是 2026 年实时数据**：官方没有分线接口，2024 年 13 条线的月报是唯一可得、且内部加总可校验的分线来源；代价是 13、27、30 号线和 S3 线缺数据，只能用中位数暂代并在页面提示。**页面保留原始三项分和边界说明**：即使指数本身被质疑，读者仍能看到负荷、换乘、绕行各自是多少，可以自行换权重重算；这比只给一个“黑箱总分”更适合教学场景。"
)

# ================= 5 评估 =================
h1_("5 数据分析产品评估")
h2_("5.1 技术评估")
p_(
    "**（1）数据一致性与口径校验。**如表 5 所示，第三方分线月报四个月的分线加总与月报自身线网日均偏差均为 0.00%；官方 12-21 的“每日客流”可由地铁、市域铁路、有轨电车三项加总复现；线网统计与官方口径的差异都能定位到具体原因（共线车站、弦长与里程、已开通站范围）。这些校验说明后续指标建立在可解释的数据之上，而不是“能跑就行”。"
)
table_(
    "表 5  数据口径校验结果",
    ["检查项", "本项目结果", "官方 / 参照口径", "差异原因与处理"],
    [
        ["分线月报 4 个月加总 vs 月报线网日均", "偏差 0.00%（4 / 4 个月）", "月报自身给出的线网日均", "通过校验，说明解析与加总无误"],
        ["官方日客流（2026-12-21）", "678.11 万 = 671.66 + 2.99 + 3.46", "官网每日客流 678.11 万", "两来源一致；页面区分地铁与线网合计口径"],
        ["站点数", "365 座", "官方 489 座（2026-10 报道）", "高德只返回已开通运营站，不含暂缓开通、预留站与有轨电车"],
        ["换乘站数", "82 座", "官方 80 座", "18 / 19 号线共线的 5 站同名合并后重复计为换乘，差 2 座"],
        ["平均站间距 / 物理区间", "1.547 公里；431 段，弦长合计 666.9 公里", "官网 16 条线官方里程合计 714.0 公里", "站间为球面弦长，较轨道里程低约 11.6%；2000 米阈值约合 2.1–2.2 公里轨道"],
        ["超距区段（≥2000 米）", "61 段（≥3000 米 26 段）", "阈值可调", "按物理区间去重后的统计，非按线路展开的 65 行"],
    ],
    widths=[4.2, 4.4, 3.4, 3.9],
    font_size=8.6,
)
p_(
    "**（2）指数分布与分级。**对全量 132,860 个有向站对计算指数（剔除起点终点相同与不可达对），得分均值 51.8 分、标准差 15.0 分；57.1% 的站对分布在 40–65 分之间。换乘次数的分布是：0 次 13,498 对（10.2%）、1 次 66,306 对（49.9%）、2 次 44,690 对（33.6%）、3 次 7,826 对（5.9%）、4 次 540 对（0.4%）——这是等权站对统计，不等于客流加权。按 P40 / P70 / P90（48.2 / 60.7 / 69.9）定级后，低、中等、较高、高四档分别占 40.0%、30.0%、20.0% 和 10.0%，与设计一致；若仍用最初的固定切点 35 / 55 / 70，只有 57.3% 的站对与分位定级落在同一档，说明固定切点会把大量站对错放到相邻档位，这也是 4.3 节把分级改为分位的原因（图 5）。"
)
figure_("fig4_examples.png", "图 4  四个示例站对的三项得分与总分（总分按 60/25/15 合成）", width_cm=14.6,
        note="数据来源：eval/eval_results.json；分级按全站对 P40 / P70 / P90 分位切点（低 < 48.2，中等 48.2–60.7，较高 60.7–69.9，高 ≥ 69.9）。")
figure_("fig5_distribution.png", "图 5  全量站对压力指数分布与分位阈值（抽样 4,000 对展示）", width_cm=14.2,
        note="全量 132,860 个有向站对的均值为 51.83、标准差 15.02；P40 = 48.19、P70 = 60.68、P90 = 69.89。")
p_(
    "**（3）权重与分段敏感性。**表 6 显示，五组权重扰动下与基准权重的 Spearman 排名相关均在 0.97 以上（等权为 0.838），前 10% 高压力站对的重合率为 75.3%–84.4%。把换乘分段从 0/40/70/100 改为 0/50/100 的线性方案，排名相关 0.984，但会有 21.6% 的站对发生等级变化。这说明**排序结论对权重不敏感，但“等级标签”对分段敏感**；前者支撑“高压力站对稳定”，后者提示需要把分段规则和分位切点一起写清楚，不能把等级当作精确测量。"
)
table_(
    "表 6  权重扰动与换乘分段的敏感性",
    ["方案", "权重 / 分段", "与基准的 Spearman 相关", "前 10% 站对重合率"],
    [
        ["基准方案", "0.60 / 0.25 / 0.15", "1.000", "100.0%"],
        ["加权方案 A", "0.50 / 0.30 / 0.20", "0.977", "82.5%"],
        ["加权方案 B", "0.70 / 0.20 / 0.10", "0.983", "76.3%"],
        ["加权方案 C", "0.50 / 0.35 / 0.15", "0.970", "84.4%"],
        ["加权方案 D", "0.70 / 0.15 / 0.15", "0.978", "75.3%"],
        ["等权方案", "1/3 / 1/3 / 1/3", "0.838", "59.4%"],
        ["换乘分段替代", "分段 0 / 50 / 100（基准权重）", "0.984", "—（等级变化率 21.6%）"],
    ],
    widths=[3.2, 4.6, 4.2, 3.6],
    font_size=8.8,
    note="注：相关为全量 132,860 个有向站对上的 Spearman 秩相关；前 10% 重合率以基准方案得分最高的 13,286 个站对为参照集。",
)
p_(
    "**（4）与单指标基线的对照。**表 7 是更能回答“综合指数有没有必要”的证据。只看车上负荷与综合指数的排名相关最高（0.85），但前 10% 重合率只有 35.0%；只看换乘、只看绕行分别只有 0.33，只看总耗时甚至为 −0.07。换言之，任何单一指标都无法复原综合指数的高压力站对，**指数不是把某个单指标换了个说法**。这也解释了示例中的分离现象：双流机场2航站楼→天府广场 40.6 分（低），因为 10、3 号线负荷仅 35.5，虽然要换乘 2 次；火车北站→天府广场 60.0 分（中等），1 号线直达、车上负荷 100，但并不需要换乘；犀浦→金融城 68.7 分（较高），负荷 96.9、换 1 次；龙泉驿→金融城 78.8 分（高），换乘 2 次叠加高负荷。"
)
table_(
    "表 7  单指标基线对照",
    ["基线", "与综合指数的 Spearman 相关", "前 10% 站对重合率", "解读"],
    [
        ["只看车上负荷", "0.8505", "35.0%", "相关最高，但高压力站对重合仅约三分之一"],
        ["只看换乘次数", "0.3347", "29.2%", "单独看换乘无法反映线路负荷"],
        ["只看绕行", "0.3281", "37.0%", "绕行只解释空间曲折，不解释拥挤"],
        ["只看总耗时", "−0.0721", "5.7%", "时间最短与压力大小几乎无关，不能用时间当替代"],
    ],
    widths=[3.2, 4.4, 3.4, 4.6],
    font_size=8.8,
)
p_(
    "**（5）不确定性与置信区间。**用 2024 年 1–4 月四份月报分别计算分线强度，得到每个站对的 4 个指数值。表 8 给出四个示例站对的结果：犀浦→金融城 68.7 分（95% CI 66.8–70.6，半宽 1.9 分）、龙泉驿→金融城 78.8 分（76.7–80.9，半宽 2.1 分）、火车北站→天府广场 60.0 分（59.5–60.5，半宽 0.5 分）、双流机场2航站楼→天府广场 40.6 分（40.2–40.9，半宽 0.35 分）。另外 16 个随机站对的 95% 置信半宽中位数为 1.26 分、最大 6.99 分；半宽较大的站对多经过低负荷或客流月度波动大的线路。需要强调的是，火车北站→天府广场的区间 59.5–60.5 横跨 P70（60.7）附近，犀浦→金融城的上界 70.6 略高于 P90（69.9），**靠近分位切点的站对，等级标签应看作“在边界附近”，而不是确定结论**。"
)
table_(
    "表 8  示例站对指数、线路构成与 4 个月分线数据的 95% 置信区间",
    ["站对", "路径构成", "换乘", "指数", "等级", "4 个月得分 / 95% CI"],
    [
        ["犀浦→金融城", "2 号线 16.0 km + 1 号线 8.3 km，天府广场换乘", "1 次", "68.7", "较高", "67.7 / 70.3 / 67.9 / 68.7；[66.8, 70.6]"],
        ["龙泉驿→金融城", "2 号线 15.5 km + 7 号线 7.9 km + 1 号线 2.6 km，换 2 次", "2 次", "78.8", "高", "77.6 / 80.5 / 77.9 / 79.1；[76.7, 80.9]"],
        ["火车北站→天府广场", "1 号线 4.4 km，全程不用换乘", "0 次", "60.0", "中等", "60.0 / 59.3 / 60.0 / 60.0；[59.5, 60.5]"],
        ["双流机场2航站楼→天府广场", "10 号线 + 3 号线，共 17.2 km，换 2 次", "2 次", "40.6", "低", "40.2 / 40.8 / 40.6 / 40.5；[40.2, 40.9]"],
    ],
    widths=[2.6, 4.5, 1.4, 1.5, 1.4, 4.2],
    font_size=8.5,
    note="注：4 个月得分按 2024-01 至 2024-04 各月分线强度分别计算；95% CI = 均值 ± t(0.975,3) × 标准差 / √4，t = 3.182；等级按全站对 P40/P70/P90 分位。",
)
p_(
    "**（6）运行性能与可用性。**在普通笔记本环境下，全量 132,860 个有向站对的最短路与指数计算约需 2.4 秒（脚本单进程）；页面冷启动（含读取 CSV、计算全站对分位阈值）在 Streamlit 测试框架中约 12.6 秒，阈值与图结构经缓存后，用户切换起终点只需计算一条路径。全量阈值计算是页面首屏最重的一步，若未来站点数明显增加，可以把结果离线算好写入 CSV。"
)
p_(
    "需要提醒的是，以上评估衡量的是“数据是否算对、结论是否稳健”，不是“官方拥挤度是否准确”。指数使用的分线客流来自 2024 年 13 条线的月均，与 2026 年 17 条线的现状存在年份和覆盖面差异；13、27、30 号线与 S3 线用中位数暂代，会让经过这些线的站对在负荷维度上趋近中性。这些都属于口径边界，已在页面的折叠说明和 README 中标注。"
)

figure_("fig6_sensitivity.png", "图 6  权重扰动（左）与单指标基线（右）的 Spearman 排名相关", width_cm=14.8,
        note="数据来源：eval/eval_results.json；左图基准为 0.60/0.25/0.15，右图比较对象为综合指数。")

h2_("5.2 用户评估")
p_(
    "用户评估按 3.4 节的 U1 设计执行，计划招募 8–12 名同学或朋友，通过公网地址在浏览器中完成三个站对的查询，再填写 5 点 Likert 问卷与开放式问题。评估的重点不是“界面好不好看”，而是三件事：用户能否在 1 分钟内看懂 0–100 的指数和三项分；指数与用户日常通勤体验是否大致一致；用户是否知道这个数字不能代表官方满载率。正式问卷回收前，先用 3 个身边真实通勤样本做场景校验，再给出问卷结果模板。问卷全文随交付单独提供（《成都地铁通勤压力_用户体验问卷.docx》）。"
)
p_(
    "**（1）真实通勤样本。**样本 A 为本人返校（踏水桥→成都行政学院），样本 B 为同学返校（踏水桥→万盛），样本 C 为母亲早高峰上班（成渝立交→南熏大道）。三人在公网页面输入起终点，页面结果与同一口径脚本复算一致（表 9、图 7）。这不是概率抽样，只有 3 例，不能代表成都通勤总体；它的作用是检查指数在真实站对上能否给出可解释的差异，以及路径和三项分是否对得上日常感受。"
)
table_(
    "表 9  三个真实通勤样本的路径、距离与压力指数",
    ["样本 / 场景", "站对", "路径构成（公里）", "换乘", "实乘 / 直线，耗时", "指数（等级）"],
    [
        ["A 本人·返校", "踏水桥→成都行政学院", "17号线 1.83 + 7号线 6.32 + 2号线 4.84", "2 次", "13.0 / 10.5 km，约 34 分钟", "69.6（较高）"],
        ["B 同学·返校", "踏水桥→万盛", "17号线 1.77 + 3号线 1.32 + 4号线 27.15", "2 次", "30.2 / 27.6 km，约 64 分钟", "62.0（较高）"],
        ["C 母亲·早高峰", "成渝立交→南熏大道", "2号线 11.47 + 4号线 19.34", "1 次", "30.8 / 29.2 km，约 59 分钟", "60.9（较高）"],
    ],
    widths=[2.4, 3.1, 4.2, 1.2, 2.4, 2.3],
    font_size=8.4,
    note="注：路径按总时间最短；换乘站为 A 二仙桥、成都东客站，B 红星桥、市二医院，C 中医大·省医院。4 个月分线数据下 A 的 95% CI 为 [67.9, 71.1]、B 为 [61.1, 62.7]、C 为 [59.2, 62.4]；A、C 的区间分别跨过 P90、P70 切点，等级标签只作参考。数据来源：公网页面实测与 eval/case_samples.py 复算。",
)
figure_("fig7_real_cases.png", "图 7  三个真实通勤样本的路径分段（左）与三项加权贡献（右）", width_cm=15.6,
        note="数据来源：eval/case_samples.json；分级按全站对 P70 = 60.7、P90 = 69.9。三例均为“较高”，样本 A 距 P90 仅 0.3 分，样本 C 距 P70 仅 0.2 分。")
p_(
    "三个样本的排序与路径构成一致：样本 A 的乘距最短（13.0 公里）、耗时最少（34 分钟），但 17 号线接入 7 号线（1.85 万人次/公里·日）和 2 号线（1.83）两段高负荷线路、换乘 2 次，且实乘比直线多 23%，指数 69.6 反而最高；样本 C 单程 30.8 公里、车上负荷分最高（84.8），但 2 号线与 4 号线只需在中医大·省医院换 1 次、几乎不绕行（1.06 倍），指数 60.9 最低；样本 B 换乘 2 次，绕行仅 1.09 倍，4 号线负荷 1.51 处于中游，得分 62.0 居中。也就是说，指数既不是“距离越远越挤”，也不是“换乘越多越挤”：短距离加两次换乘可以比长距离直达更折腾，长距离但只换一次、线路负荷高也会被拉上来。需要提醒的是，三例都落在“较高”档，且 A、C 的 4 个月区间跨过 P90、P70 切点，不宜把“较高”当作确定的档位结论；更稳的读法是看分数与三项构成的组合，这与 5.1 节对边界站对的提醒一致。"
)
p_(
    "**（2）正式问卷评估。**以下为评估结果模板，数据回收后按空填写。问卷回收 n = 【待填：回收份数】。"
)
table_(
    "表 10  用户评估结果（待填）",
    ["维度", "题项", "结果", "备注"],
    [
        ["任务完成", "独立完成 3 个站对查询的比例", "【待填：完成率】", "记录卡壳位置"],
        ["可理解性", "看懂 0–100 指数含义（1–5）", "【待填：均值】", "对应用户评估 Q1"],
        ["可解释性", "三项分能解释“为什么挤”（1–5）", "【待填：均值】", "Q2"],
        ["效度", "指数与日常体验一致（1–5）", "【待填：均值】", "Q3，需请用户举例"],
        ["路径合理性", "推荐路径是否合理（1–5）", "【待填：均值】", "Q4"],
        ["使用意愿", "会再次使用或推荐给同学（1–5）", "【待填：均值】", "Q5；可换算 0–10 推荐度"],
        ["边界认知", "知道指数不是官方满载率（1–5）", "【待填：均值】", "Q6"],
        ["开放反馈", "最易误解之处 / 最想要的功能", "【待填：归类摘要】", "按指标理解、数据信任、视觉交互、功能需求四类归并"],
    ],
    widths=[2.4, 5.4, 3.0, 4.8],
    font_size=8.8,
)
p_(
    "反馈分类将与迭代计划直接挂钩：若集中在“看不懂为什么这样算”，优先把三项分与公式做成可展开的算例；若集中在“数据是不是 2026 年的”，在页面显著位置标注数据年份与第三方来源；若集中在“想查不带换乘的路线”，再评估在路径选择里加入“最少换乘”偏好；若集中在“速度慢”，把全站对阈值改为离线文件预计算。"
)

# ================= 6 总结 =================
h1_("6 总结")
h2_("6.1 主要结论")
p_(
    "第一，公开数据足以支撑一个可复现的通勤压力分析产品。线网几何（365 站、431 段、61 段超距）解释了“哪里站点稀、哪里换乘密”；官方每日客流（6 天、工作日 694.45 万 vs 周末 519.63 万）提供了需求总量的锚点；第三方分线月报补上了“哪条线负荷重”，四个月加总校验偏差 0.00%。"
)
p_(
    "第二，**站距大不等于压力大**。13 条线平均站距与客流强度秩相关 −0.53，1、2、3、7 号线以 1.15–1.30 公里的密站距承担了 51.5% 的分线客流，18、19、10 号线只占 7.7%。这一点直接修正了“用最长的站距代表最挤的通勤”的想当然做法。"
)
p_(
    "第三，A→B 通勤压力指数能稳定给出相对排序并解释构成。权重扰动下排名相关 0.97–0.98，与四个单指标基线的排名相关仅 0.85 / 0.33 / 0.33 / −0.07，前 10% 重合率不超过 37%，说明综合指数确实提供了单指标之外的信息；分位定级（P40 / P70 / P90）替代了拍定的 35/55/70，分级规则来自数据本身。四个示例中，龙泉驿→金融城 78.8 分（高）、犀浦→金融城 68.7 分（较高）、火车北站→天府广场 60.0 分（中等）、双流机场2航站楼→天府广场 40.6 分（低），与线路负荷、换乘次数的组合一致。"
)
p_(
    "第四，产品的边界与结论同样重要。指数依赖 2024 年线级月均客流，没有分时断面与满载率；它回答的是“哪条路径相对更挤、更折腾”，不能回答“今天早高峰这一班挤不挤”。把这一点写在页面上、也写进报告里，是产品可信度的一部分。"
)

h2_("6.2 产品不足之处")
li_(
    "**数据时间与覆盖面错位。**分线客流是 2024 年 1–4 月的 13 条线月均，而线网与官方每日客流是 2026 年口径（17 条线），13、27、30 号线和 S3 线在指数中只能用中位数暂代；这会让经过新线的站对负荷分趋近中间值，不能反映新线真实负荷。"
)
li_(
    "**缺少断面与满载率。**没有 5 分钟断面客流、列车定员和开行对数，无法计算官方定义的断面满载率；指数是“线级强度”的加权，不能反映同一条线不同区段、不同时段的差别。"
)
li_(
    "**第三方数据依赖。**分线月报来自爱好者对官方逐日数据的整理，不是官方接口，虽然四个月加总校验通过，但长期可维护性、更新频率和未来可得性都不由本项目控制。"
)
li_(
    "**权重与分段仍是规范性的。**60/25/15 和 0/40/70/100 是自定义规则；敏感性分析证明排序稳健，但等级标签对分段敏感（21.6% 站对变档），换一套分段仍会改变标签。"
)
li_(
    "**用户评估样本尚未回收。**目前只有课堂演示的非结构化反馈（教师 1 名、同学若干）和 3 个身边真实通勤样本（本人、同学、母亲各 1 例）；3 例样本量小、不是概率抽样，5.2 节的 Likert 问卷结果仍是待填模板，用户评估的统计结论要等回收后才能给出。"
)
li_(
    "**站间距离为弦长而非轨道里程。**整体比官方里程对应弦长短 11.6%，阈值 2000 米只是近似，且换乘步行、候车时间没有按车站实测，统一用 6 分钟代替。"
)

h2_("6.3 后续改进计划")
li_(
    "**接入更细的数据**：优先寻找官方或公开的断面满载率、列车拥挤度数据（如成都地铁 App 的实时拥挤度、交通运输部或其委托机构发布的月度运营指标），哪怕只到线路或区段粒度，也能把“车上负荷”从线级强度升级为区段满载率。"
)
li_(
    "**扩展评估**：完成 8–12 人的正式问卷，给出均值、完成率与反馈归类；对靠近分位切点的站对（如火车北站→天府广场）在页面上加“临界”提示，避免把边界值当成确定结论。"
)
li_(
    "**把阈值与权重的复算做成离线文件**：将全量站对的 P40/P70/P90 与 Top10% 名单写入 CSV，页面直接读取，首屏更快，也便于复查版本之间的阈值变化。"
)
li_(
    "**增加交互能力**：在路径选择中提供“时间最短 / 最少换乘”切换，给出同一起终点的备选路径压力对比；对缺数据的线路用更合理的替代规则（按线路类型或相邻线路均值），并在页面允许用户自己选择替代值。"
)
li_(
    "**补齐数据来源与更新机制**：给 daily_ridership.csv 与 line_ridership_monthly.csv 增加定期更新脚本与缺失告警；在页面上显示“数据截至日期”，减少“拿 2024 年数据说 2026 年”的误解。"
)

# ================= 7 参考文献 =================
h1_("7 参考文献")
refs = [
    "[1] 中华人民共和国国家市场监督管理总局, 中国国家标准化管理委员会. 城市轨道交通运营指标体系: GB/T 38374—2019[S]. 北京: 中国标准出版社, 2019.",
    "[2] 中华人民共和国交通运输部. 城市轨道交通运力负荷评估规范: JT/T 1469—2023[S]. 北京: 人民交通出版社, 2023.",
    "[3] 中华人民共和国住房和城乡建设部. 城市轨道交通客流预测规范: GB/T 51150—2016[S]. 北京: 中国建筑工业出版社, 2016.",
    "[4] 季登极, 顾保南. 中国内地城市快速轨道交通线网换乘系数分析[J]. 城市轨道交通研究, 2019, 22(4). DOI: 10.16037/j.1007-869x.2019.04.001.",
    "[5] 樊茜琪. 城市轨道交通换乘站客流匹配评估指标研究[J]. 城市轨道交通研究, 2022, 25(7). DOI: 10.16037/j.1007-869x.2022.07.029.",
    "[6] OECD, JRC. Handbook on Constructing Composite Indicators: Methodology and User Guide[M]. Paris: OECD Publishing, 2008.",
    "[7] Satyanarayan A, Moritz D, Wongsuphasawat K, et al. Vega-Lite: A Grammar of Interactive Graphics[J]. IEEE Transactions on Visualization and Computer Graphics, 2017, 23(1): 341-350.",
    "[8] Dijkstra E W. A note on two problems in connexion with graphs[J]. Numerische Mathematik, 1959, 1: 269-271.",
    "[9] 成都轨道集团. 成都轨道交通官网（每日客流、线路概览、运营里程）[EB/OL]. https://www.chengdurail.com/, 2026-12-22.",
    "[10] 轨行川渝Metro Basin. 成都轨道交通客流月报（2024 年 1–4 月）[EB/OL]. 微信公众平台, 2024. 原文链接见 data/line_ridership_monthly.csv 的 source_url 字段.",
    "[11] 学习强国. 北京地铁应急指挥中心“最强大脑”助力控制地铁满载率[EB/OL]. (2020-04-03). https://article.xuexi.cn/articles/index.html?art_id=3120790058008082935.",
    "[12] Streamlit. Streamlit Documentation[EB/OL]. https://docs.streamlit.io, 2026-12-23.",
]
for ref in refs:
    para = doc.add_paragraph()
    para.paragraph_format.left_indent = Cm(0.74)
    para.paragraph_format.first_line_indent = Cm(-0.74)
    para.paragraph_format.space_after = Pt(3)
    para.paragraph_format.line_spacing = 1.3
    para.alignment = WD_ALIGN_PARAGRAPH.LEFT
    run = para.add_run(ref)
    set_run_font(run, size=9.8)

# ================= 附录 A =================
h1_("附录 A  仓库与产品访问地址")
p_(
    "**产品（公网）地址**："
)
p0 = doc.add_paragraph()
p0.paragraph_format.first_line_indent = Cm(0.74)
p0.paragraph_format.space_after = Pt(4)
add_hyperlink(p0, APP_URL, APP_URL, size=10)

p_(
    "**代码仓库**："
)
p1 = doc.add_paragraph()
p1.paragraph_format.first_line_indent = Cm(0.74)
p1.paragraph_format.space_after = Pt(4)
add_hyperlink(p1, REPO, REPO, size=10)

p_(
    f"访问说明：产品部署在 Streamlit Community Cloud，免费实例 10–15 分钟无访问会休眠，打开若显示“Zzzz”，点击“Yes, get this app back up!”等待约 30–60 秒即可恢复；建议展示前提前打开并保持标签页。仓库为公开仓库，根目录 README.md 写有完整口径、数据文件说明与运行步骤。"
)
p_(
    "本地复现：需要 Python 3.10 及以上。依次执行 `pip install -r requirements.txt` 与 `streamlit run app.py`；数据抓取脚本为 `spider.py`（线网）、`demand_spider.py`（官方客流与线路元数据）、`thirdparty_ridership.py`（第三方分线月报）；评估复算脚本为 `eval/eval_metrics.py`，生成图表为 `eval/make_figures.py`，结果在 `eval/eval_results.json`；3 个真实通勤样本的复算与图 7 由 `eval/case_samples.py` 生成（输出 `eval/case_samples.csv`、`eval/case_samples.json`）。"
)
p_(
    "提交前核验：本报告中的链接于 2026-12-23 整理；提交前请在无痕窗口分别打开产品地址与仓库地址确认可访问。若 Streamlit 实例休眠，按上一段操作唤醒后再确认。"
)

# ================= 附录 B =================
h1_("附录 B  课程学习经验总结")
p_(
    "**课程学习收获。**这门课最大的收获不是学会某个图表库，而是形成了“从问题到证据”的习惯。项目开始时我以为把线网画到地图上、把站距和换乘标出来就完成了；真正做下去才发现，视觉化只是最后一公里，前面还有数据来源是否可靠、口径是否一致、指标能否复算、结论有没有对照基准这几道关。老师追问“到底怎么判断 A 到 B 挤不挤”时，我意识到“画了很多图”不等于“回答了问题”，后来补的压力指数、权重敏感性和分位定级，反而是整个项目里最有价值的部分。"
)
p_(
    "**遇到的挑战与解决方法。**第一个挑战是数据源不稳定：TransitFeeds 停更、返回 401/403，Mobility Database 没有成都记录，最后用高德公开线网作回退，并处理了坐标转换、物理区间重复、同名站合并、换乘站误判等问题；第二个挑战是官方数据不完整：逐日客流只能从两个微博镜像合并回溯 6 天，分线客流只能靠第三方月报，我用加总偏差、两来源交叉校验和页面显式标注来补齐可信度；第三个挑战是页面越做越长，课堂 6 分钟讲不完，于是把校核表、参考客流折叠起来，只留主链路；第四个挑战是被质疑指标“是不是自己定的”，我的解决方式不是辩解，而是把权重做扰动、和单指标基线对照、把固定阈值改为全量站对的分位切点，并写脚本公开复算。"
)
p_(
    "**AI 工具使用经验。**我在写爬虫、排查端口、生成测试、整理文档时用了 AI 编程助手，效率提升明显，但也踩过坑：AI 很容易给出“看起来很专业”的权重和解释，如果直接搬进报告会站不住脚；它也可能把没核实的标准条款写得像真的一样。我的经验是三点：一是让 AI 干“查错、补全、改写”的活，指标定义、数据口径和最终数字必须自己跑代码确认；二是追问依据，凡是权重、阈值、分级都要问“为什么是这个数”，找不到依据就老老实实写“自定义规则 + 敏感性检验”；三是把 AI 生成的表格、文献和链接逐条核对，报告里只保留真正读过、能用代码复现的内容。"
)
p_(
    "**后续学习规划。**短期想把用户问卷收完，把 5.2 节的评估补成有统计结论的一节，并尝试找一找公开的断面满载率或列车拥挤度数据，把指数从“线级强度”往“区段满载率”推进；中期想系统学习交通数据分析和空间统计（可达性、等时圈、OD 矩阵），并补上 Python 数据管道与自动化测试；长期希望做“可复现、可审计”的公共数据产品，而不是一次性作业。"
)
p_(
    "**给学弟学妹的建议。**第一，选题时先看数据能不能拿到、口径能不能对齐，再决定做什么图，否则后面会被数据卡住；第二，把抓取时间、来源链接、口径差异写进数据文件和页面，这会在答辩时救你；第三，尽早找一个“对照组”或“基线”，不管是单指标还是旧阈值，有比较才能说“更好”；第四，报告里不要只写“我做了什么功能”，要写“我根据什么证据做了什么决策”；第五，AI 可以当帮手，但别让它替你思考指标为什么合理。"
)

# 保存
OUT_DIR.mkdir(parents=True, exist_ok=True)
doc.save(str(OUT_DOCX))
print("saved", OUT_DOCX)
