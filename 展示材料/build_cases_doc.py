# -*- coding: utf-8 -*-
"""生成《成都地铁通勤压力：三个真实通勤案例》独立文档（文字 + 页面截图）。"""
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

HERE = Path(__file__).resolve().parent
SHOTS = HERE / "案例截图"
OUT = HERE / "成都地铁通勤压力_三个真实通勤案例.docx"

BODY = RGBColor(0x22, 0x22, 0x22)
GREY = RGBColor(0x66, 0x66, 0x66)
ACCENT = RGBColor(0x1F, 0x3B, 0x66)
LIGHT = RGBColor(0x55, 0x55, 0x55)

CASES = [
    {
        "title": "案例一　本人返校｜踏水桥 → 成都行政学院",
        "scene": "本人返校上大学；起点 踏水桥，终点 成都行政学院。",
        "path": "17 号线 踏水桥→二仙桥 1.83 公里 → 7 号线 二仙桥→成都东客站 6.32 公里"
                " → 2 号线 成都东客站→成都行政学院 4.84 公里，换乘 2 次。",
        "metric": "通勤压力指数 70 / 100（较高）；车上负荷分 83；换乘 2 次；"
                  "绕行系数 1.23×（实乘 13.0 公里 ÷ 直线 10.5 公里）；预计 34 分钟。",
        "note": "线路客流强度按乘距加权 1.59 万人次/公里·日，换乘负担分 70。"
                "路程最短、耗时最少，但换了 2 次线，且实乘比直线多 23%，指数在三例中最高。",
        "img": "case1_踏水桥_成都行政学院.png",
        "cap": "截图 1　踏水桥 → 成都行政学院（公网页面实测）",
    },
    {
        "title": "案例二　同学返校｜踏水桥 → 万盛",
        "scene": "同学返校上大学；起点 踏水桥，终点 万盛。",
        "path": "17 号线 踏水桥→红星桥 1.77 公里 → 3 号线 红星桥→市二医院 1.32 公里"
                " → 4 号线 市二医院→万盛 27.15 公里，换乘 2 次。",
        "metric": "通勤压力指数 62 / 100（较高）；车上负荷分 74；换乘 2 次；"
                  "绕行系数 1.09×（实乘 30.2 公里 ÷ 直线 27.6 公里）；预计 64 分钟。",
        "note": "线路客流强度按乘距加权 1.42 万人次/公里·日，换乘负担分 70。"
                "虽然也要换 2 次，但几乎不绕行，4 号线负荷中等，得分居中。",
        "img": "case2_踏水桥_万盛.jpg",
        "cap": "截图 2　踏水桥 → 万盛（公网页面实测）",
    },
    {
        "title": "案例三　母亲早高峰上班｜成渝立交 → 南熏大道",
        "scene": "母亲早上上班；起点 成渝立交，终点 南熏大道。",
        "path": "2 号线 成渝立交→中医大·省医院 11.47 公里 → 4 号线 中医大·省医院→南熏大道 19.34 公里，换乘 1 次。",
        "metric": "通勤压力指数 61 / 100（较高）；车上负荷分 85；换乘 1 次；"
                  "绕行系数 1.06×（实乘 30.8 公里 ÷ 直线 29.2 公里）；预计 59 分钟。",
        "note": "线路客流强度按乘距加权 1.63 万人次/公里·日，换乘负担分 40。"
                "单程最长、车上负荷最高，但只换 1 次且几乎不绕行，指数最低，与案例二仅差 1 分。",
        "img": "case3_成渝立交_南熏大道.jpg",
        "cap": "截图 3　成渝立交 → 南熏大道（公网页面实测）",
    },
]


def set_run(run, size=10.0, bold=False, color=BODY, east="宋体", ascii_="Times New Roman"):
    run.font.name = ascii_
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:ascii"), ascii_)
    rfonts.set(qn("w:hAnsi"), ascii_)
    rfonts.set(qn("w:eastAsia"), east)
    return run


def add_page_footer(section):
    footer = section.footer
    para = footer.paragraphs[0]
    para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r1 = para.add_run("成都地铁通勤压力 · 三个真实通勤案例　第 ")
    set_run(r1, size=8, color=GREY)
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    fld_sep = OxmlElement("w:fldChar")
    fld_sep.set(qn("w:fldCharType"), "separate")
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    r2 = para.add_run()
    set_run(r2, size=8, color=GREY)
    r2._r.append(fld_begin)
    r3 = para.add_run()
    set_run(r3, size=8, color=GREY)
    r3._r.append(instr)
    r4 = para.add_run()
    set_run(r4, size=8, color=GREY)
    r4._r.append(fld_sep)
    r5 = para.add_run("1")
    set_run(r5, size=8, color=GREY)
    r6 = para.add_run()
    set_run(r6, size=8, color=GREY)
    r6._r.append(fld_end)
    r7 = para.add_run(" 页")
    set_run(r7, size=8, color=GREY)


def bullet(doc, label, text):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.left_indent = Cm(0.55)
    pf.first_line_indent = Cm(-0.55)
    pf.space_before = Pt(0)
    pf.space_after = Pt(1.2)
    pf.line_spacing = 1.34
    pf.alignment = WD_ALIGN_PARAGRAPH.LEFT
    r = p.add_run("· ")
    set_run(r, size=9.8, color=GREY)
    r = p.add_run(label + "：")
    set_run(r, size=9.8, bold=True, color=ACCENT)
    r = p.add_run(text.replace("换乘 ", "换乘\u00A0").replace(" 次", "\u00A0次"))
    set_run(r, size=9.8)
    return p


def case_block(doc, idx, case, first=False, page_break_before=False):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.space_before = Pt(2 if first else 12)
    pf.space_after = Pt(3)
    pf.keep_with_next = True
    if page_break_before:
        pf.page_break_before = True
    r = p.add_run(case["title"])
    set_run(r, size=11.8, bold=True, color=ACCENT, east="黑体")

    for label, key in [("通勤场景", "scene"), ("路径", "path"), ("指标", "metric"), ("口径与解读", "note")]:
        bp = bullet(doc, label, case[key])
        if key == "note":
            bp.paragraph_format.space_after = Pt(4)

    ip = doc.add_paragraph()
    ip.alignment = WD_ALIGN_PARAGRAPH.CENTER
    ipf = ip.paragraph_format
    ipf.space_before = Pt(1)
    ipf.space_after = Pt(1)
    ipf.keep_with_next = True
    run = ip.add_run()
    run.add_picture(str(SHOTS / case["img"]), width=Cm(12.8))

    cp = doc.add_paragraph()
    cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cpf = cp.paragraph_format
    cpf.space_before = Pt(0)
    cpf.space_after = Pt(2)
    cpf.line_spacing = 1.1
    r = cp.add_run(case["cap"])
    set_run(r, size=8.2, color=GREY)


def main():
    doc = Document()
    sec = doc.sections[0]
    sec.page_width = Cm(21.0)
    sec.page_height = Cm(29.7)
    sec.top_margin = Cm(1.75)
    sec.bottom_margin = Cm(1.6)
    sec.left_margin = Cm(1.95)
    sec.right_margin = Cm(1.95)

    normal = doc.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(10)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")

    t = doc.add_paragraph()
    t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    t.paragraph_format.space_before = Pt(0)
    t.paragraph_format.space_after = Pt(2)
    r = t.add_run("成都地铁 A→B 通勤压力指数：三个真实通勤案例")
    set_run(r, size=15.5, bold=True, color=ACCENT, east="黑体")

    st = doc.add_paragraph()
    st.alignment = WD_ALIGN_PARAGRAPH.CENTER
    st.paragraph_format.space_before = Pt(0)
    st.paragraph_format.space_after = Pt(4)
    r = st.add_run("本人与同学返校 · 母亲早高峰上班")
    set_run(r, size=9.8, color=LIGHT, east="楷体")

    intro = doc.add_paragraph()
    intro.alignment = WD_ALIGN_PARAGRAPH.LEFT
    intro.paragraph_format.space_before = Pt(0)
    intro.paragraph_format.space_after = Pt(2)
    intro.paragraph_format.line_spacing = 1.25
    r = intro.add_run(
        "以下三例是身边真实通勤，起终点在公网页面输入后得到结果；每例先列文字说明，下附页面实测截图。"
    )
    set_run(r, size=8.8, color=GREY)

    for i, case in enumerate(CASES):
        case_block(doc, i, case, first=(i == 0), page_break_before=(i == 2))

    note = doc.add_paragraph()
    note.paragraph_format.space_before = Pt(12)
    note.paragraph_format.space_after = Pt(0)
    note.paragraph_format.line_spacing = 1.3
    r = note.add_run("说明：")
    set_run(r, size=8.4, bold=True, color=ACCENT, east="黑体")
    r = note.add_run(
        "通勤压力指数 = 60% 车上负荷 + 25% 换乘负担 + 15% 绕行，满分 100。分级采用全站对分位切点："
        "低 < 48.2、中等 48.2–60.7、较高 60.7–69.9、高 ≥ 69.9；三例均落在“较高”档，"
        "其中案例一接近高档切点、案例三接近中档边界，等级标签只作参考，比较时以具体分数和三项构成为准。"
        "截图数值为页面整数显示，按同一口径复算的精确值为 69.6、62.0、60.9。"
    )
    set_run(r, size=8.4, color=GREY)

    add_page_footer(sec)
    doc.save(str(OUT))
    print("saved", OUT)


if __name__ == "__main__":
    main()
