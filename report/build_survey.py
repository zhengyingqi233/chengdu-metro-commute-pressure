# -*- coding: utf-8 -*-
"""生成用户体验问卷 docx（随报告交付，供 5.2 节回收数据）。"""
from pathlib import Path

from docx import Document
from docx.shared import Cm, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

BASE = Path(__file__).resolve().parents[1]
OUT = BASE / "展示材料" / "成都地铁通勤压力_用户体验问卷.docx"
APP_URL = "https://chengdu-metro-commute-pressure-dkuknnajcpayxhytzt9ktx.streamlit.app/"

doc = Document()
sec = doc.sections[0]
sec.page_width = Cm(21.0)
sec.page_height = Cm(29.7)
sec.top_margin = Cm(2.0)
sec.bottom_margin = Cm(2.0)
sec.left_margin = Cm(2.2)
sec.right_margin = Cm(2.2)

style = doc.styles["Normal"]
style.font.name = "Times New Roman"
style.font.size = Pt(10.5)
style.element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")
style.paragraph_format.line_spacing = 1.3
style.paragraph_format.space_after = Pt(3)


def para(text, bold=False, size=10.5, align=None, space_after=3, east="宋体"):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(space_after)
    if align == "center":
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(text)
    r.font.size = Pt(size)
    r.font.bold = bold
    r.font.name = "Times New Roman"
    r._element.get_or_add_rPr()
    rpr = r._element.rPr
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:eastAsia"), east)
    return p


def shade(cell, color):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:fill"), color)
    tcPr.append(shd)


para("成都地铁通勤压力可视化页面  用户体验问卷", bold=True, size=16, align="center", space_after=4, east="黑体")
para("（数据分析与可视化课程项目 · 匿名填写 · 约 3 分钟）", size=9.5, align="center", space_after=10, east="宋体")

para("说明：请先在浏览器打开下面的页面，等页面完全显示（若出现 “Zzzz”，点击 “Yes, get this app back up!” 等待 30–60 秒）。"
     "本问卷只用于课程项目评估，不收集姓名与任何账号信息。", size=10)
para(f"页面地址：{APP_URL}", size=10)

para("一、基本信息", bold=True, size=12, space_after=4, east="黑体")
para("1. 你的身份：□ 本科生　□ 研究生　□ 其他：________")
para("2. 你平均每周乘坐成都地铁的次数：□ 0–2 次　□ 3–6 次　□ 7 次及以上")
para("3. 你最常乘坐的线路（可多选）：__________________________")

para("二、体验任务", bold=True, size=12, space_after=4, east="黑体")
para("请滑动到页面“A→B 通勤压力指数”模块，依次选择下面三个站对，看看指数、三项分和推荐路径：", space_after=2)
para("A. 犀浦 → 金融城　　B. 龙泉驿 → 金融城　　C. 双流机场2航站楼 → 天府广场", bold=True, space_after=4)
para("4. 你能否独立完成以上三个查询？")
para("□ 三个都独立完成　□ 完成 1–2 个　□ 都没完成。卡在哪一步：______________________", space_after=6)

para("三、对页面的评价（请圈选 1–5）", bold=True, size=12, space_after=4, east="黑体")
para("1 = 非常不同意，2 = 不同意，3 = 一般，4 = 同意，5 = 非常同意", size=9.5, space_after=4)

items = [
    ("Q1", "我能看懂“通勤压力指数 0–100”这个数字是什么意思。"),
    ("Q2", "三项分（车上负荷、换乘负担、绕行）能帮我理解“为什么是这个分数”。"),
    ("Q3", "页面给出的分数与我日常坐地铁的感受大致一致。"),
    ("Q4", "页面推荐的路径是合理的。"),
    ("Q5", "我愿意在出门前用它比较不同路线或站点。"),
    ("Q6", "页面把数据来源、统计年份和“不能回答什么”讲清楚了。"),
    ("Q7", "页面打开和切换起终点的速度可以接受。"),
]
table = doc.add_table(rows=1, cols=7)
table.style = "Table Grid"
table.alignment = 1
widths = [1.1, 8.3, 0.85, 0.85, 0.85, 0.85, 0.85]
headers = ["编号", "题项", "1", "2", "3", "4", "5"]
for i, h in enumerate(headers):
    cell = table.rows[0].cells[i]
    cell.width = Cm(widths[i])
    cell.text = ""
    p = cell.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(h)
    r.font.bold = True
    r.font.size = Pt(9.5)
    shade(cell, "E6EDF6")
for code, text in items:
    row = table.add_row()
    vals = [code, text, "□", "□", "□", "□", "□"]
    for i, v in enumerate(vals):
        cell = row.cells[i]
        cell.width = Cm(widths[i])
        cell.text = ""
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER if i != 1 else WD_ALIGN_PARAGRAPH.LEFT
        r = p.add_run(v)
        r.font.size = Pt(9.5)

doc.add_paragraph().paragraph_format.space_after = Pt(2)
para("四、开放问题", bold=True, size=12, space_after=4, east="黑体")
para("Q8. 你觉得这个页面最容易误解的地方是什么？", space_after=2)
para("________________________________________________________________________________", size=10, space_after=6)
para("Q9. 三个示例里，哪个结果你觉得最不合理？为什么？", space_after=2)
para("________________________________________________________________________________", size=10, space_after=6)
para("Q10. 你最希望增加什么功能？（例如：查两个站之间最少换乘、查看某条线的拥挤时段、对比两条路线等）", space_after=2)
para("________________________________________________________________________________", size=10, space_after=6)
para("Q11. 0–10 分，你有多大可能把这个页面推荐给同学？（0 = 完全不会，10 = 非常愿意）　得分：______", space_after=10)

para("感谢参与！如愿意接受 5 分钟追问，可留下联系方式（选填）：________________", size=9.5)
para("（回收后由项目作者按“指标理解、数据信任、视觉交互、功能需求”四类汇总，用于报告 5.2 节。）", size=9, space_after=0)

OUT.parent.mkdir(parents=True, exist_ok=True)
doc.save(str(OUT))
print("saved", OUT)
