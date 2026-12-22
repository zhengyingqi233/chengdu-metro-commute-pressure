# -*- coding: utf-8 -*-
"""成都地铁需求侧数据爬虫（官方公开页面）。

只抓可复核的公开网页，不手写任何数字：
1. 成都轨道集团官网首页：`每日客流`（当日值 + 日期）与各线路概况（开通年、官方里程、车站数）；
2. 官方微博 @成都地铁、@成都地铁运营 的新浪移动端公开镜像页：`#成都地铁昨日客流#` / `#早安成都#`
   帖文（成都地铁客运量、市域（郊）铁路客运量、有轨电车客运量）；
3. 成都轨道集团官网文章、四川日报报道、官方微博历史帖：官方公开的日均 / 假期 / 峰值客流，
   写入 official_reference.csv 作为「平均数据」参考（每个数字都带来源 URL，解析不到就跳过）。

输出（写到项目 data/，UTF-8 BOM，Excel 可直接打开）：
- daily_ridership.csv     每日客运量（多次运行按日期合并；镜像页只保留最近几天，多账号合并可多回溯几天）
- line_meta.csv           线路官方口径（开通年、官方里程、官方车站数、原文）
- official_reference.csv  官方公开的平均客流参考（日均、假期日均、单日峰值）
- raw/                    当次抓取的 HTML 原文快照，便于核对

说明：官方页面没有分线路每日客运量接口，也没有可连续翻页的历史逐日客流接口；
分线路客流属第三方整理数据，不在本脚本抓取范围。
所有请求带超时、重试，并记录来源 URL 与抓取时间；页面改版导致解析不到时只告警、不写假数据。
"""

from __future__ import annotations

import csv
import logging
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
RAW_DIR = DATA_DIR / "raw"

HOME_URL = "https://www.chengdurail.com/"
WEIBO_MIRROR_URL = "https://www.sina.cn/media/2384889627"          # 官方微博 @成都地铁
WEIBO_MIRROR_OP_URL = "https://www.sina.cn/media/3170665862"       # 官方微博 @成都地铁运营（每日早安客流）

# 官方公开文章 / 报道 / 历史帖：只用页面正文里的数字，解析不到就跳过，不在代码里写死数值。
REFERENCE_PAGES = [
    {
        "key": "rail_180",
        "url": "https://www.chengdurail.com/info/1151/138324.htm",
        "title": "成都轨道集团官网《180亿!重磅发布!》",
        "period": "截至 2026-10",
    },
    {
        "key": "rail_summer",
        "url": "https://www.chengdurail.com/info/1151/135424.htm",
        "title": "成都轨道集团官网《2026暑运收官!成都地铁总客流近4亿人次!》",
        "period": "2026 年暑运",
    },
    {
        "key": "rail_national",
        "url": "https://www.chengdurail.com/info/1151/137494.htm",
        "title": "成都轨道集团官网《4105.16万人次!成都轨道交通国庆假期“热力图”出炉!》",
        "period": "2026 年国庆假期",
    },
    {
        "key": "gzw_2025_avg",
        "url": "https://gzw.sc.gov.cn/scsgzw/CU230206/2025/12/16/57210e9bf81c4165bcf3ae3e0af03c78.shtml",
        "title": "四川省国资委转载四川日报《成都轨道交通运营里程突破750公里》",
        "period": "2025 年",
    },
    {
        "key": "weibo_record",
        "url": "https://3g.sina.com.cn/news/detail/5250192647653992.html",
        "title": "官方微博@成都地铁（新浪新闻详情页）",
        "period": "2025-12-31",
    },
]

TIMEOUT = (10, 30)
MAX_RETRIES = 3

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s", datefmt="%H:%M:%S")
logger = logging.getLogger("chengdu_demand")


def build_session() -> requests.Session:
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/120.0 Safari/537.36 "
                "chengdu-metro-course/1.0 (student data-visualization assignment)"
            ),
            "Accept": "text/html,application/xhtml+xml,*/*",
            "Accept-Language": "zh-CN,zh;q=0.9",
        }
    )
    retry = Retry(
        total=MAX_RETRIES,
        connect=MAX_RETRIES,
        read=MAX_RETRIES,
        backoff_factor=1.0,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",),
        raise_on_status=False,
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session


def http_get_text(session: requests.Session, url: str) -> str:
    timeout_error: Exception | None = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            response = session.get(url, timeout=TIMEOUT)
            if response.status_code >= 400:
                raise ConnectionError(f"HTTP {response.status_code}: {url}")
            response.encoding = response.apparent_encoding or "utf-8"
            return response.text
        except requests.RequestException as exc:
            timeout_error = exc
            logger.warning("第 %s 次请求失败 %s: %s", attempt, url, exc)
            time.sleep(1.5 * attempt)
    raise ConnectionError(f"请求失败: {url} ({timeout_error})")


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def save_raw(name: str, text: str) -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    (RAW_DIR / f"{name}_{stamp}.html").write_text(text, encoding="utf-8")


def strip_tags(fragment: str) -> str:
    text = re.sub(r"<[^>]+>", " ", fragment)
    text = text.replace("&nbsp;", " ").replace("&amp;", "&")
    return re.sub(r"\s+", " ", text).strip()


def parse_home_daily(html: str, fetched_at: str) -> dict | None:
    """官网首页「每日客流」板块：当日客运量数值 + 日期。"""
    match = re.search(
        r"<h3>每日客流</h3>.*?<strong[^>]*>\s*([\d.]+)\s*</strong>\s*万人次"
        r".*?<span>\s*(\d{4}-\d{2}-\d{2})\s*</span>",
        html,
        re.S,
    )
    if not match:
        logger.warning("官网首页未解析到「每日客流」数值，可能页面结构已变更")
        return None
    value, date_text = match.group(1), match.group(2)
    return {
        "date": date_text,
        "metro_ridership_wan": "",
        "suburban_rail_wan": "",
        "tram_wan": "",
        # 官网「每日客流」是含市域（郊）铁路、有轨电车的线网合计，和地铁口径分列
        "network_total_wan": value,
        "source": "成都轨道集团官网首页-每日客流",
        "source_url": HOME_URL,
        "fetched_at": fetched_at,
        "raw_text": f"每日客流 {value} 万人次（{date_text}）",
    }


def parse_home_line_meta(html: str, fetched_at: str) -> list[dict]:
    """官网首页线路概况：开通年份、官方里程、官方车站数、原文。"""
    rows = []
    for match in re.finditer(r"<li>\s*<p>\s*(成都轨道交通[^<]+?)\s*</p>\s*</li>", html):
        text = strip_tags(match.group(1))
        name_match = re.search(r"成都轨道交通\s*(\d+号线)", text)
        if not name_match:
            continue
        name = name_match.group(1)
        year_match = re.search(r"开通于\s*(\d{4})\s*年", text)
        length_match = re.search(r"全长\s*([\d.]+)\s*(?:千米|公里)", text)
        stops_match = re.search(r"(\d+)\s*座", text)
        if not (year_match and length_match and stops_match):
            # 例如 13 号线表述是「一期开通于2025年」，上面的正则已覆盖；仍缺失则告警跳过
            logger.warning("线路 %s 的概况字段不完整，已跳过: %s", name, text[:80])
            continue
        rows.append(
            {
                "route_short_name": name,
                "open_year": year_match.group(1),
                "official_length_km": length_match.group(1),
                "stations_official": stops_match.group(1),
                "official_scale_note": text,
                "source_url": HOME_URL,
                "fetched_at": fetched_at,
            }
        )
    if not rows:
        logger.warning("官网首页未解析到线路概况，可能页面结构已变更")
    return rows


def parse_sina_posts(html: str, fetched_at: str, source_url: str = WEIBO_MIRROR_URL) -> list[dict]:
    """新浪移动端镜像页里的官方账号微博，保留「昨日客流」/「早安成都」客流帖。"""
    blocks = re.findall(
        r'<div class="meta">(.*?)</div>\s*</div>\s*<div class="post-text">(.*?)</div>',
        html,
        re.S,
    )
    rows: list[dict] = []
    for meta_raw, body_raw in blocks:
        meta = strip_tags(meta_raw)
        if "成都地铁" not in meta:
            continue
        post_time_match = re.search(r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2})", meta)
        if not post_time_match:
            continue
        post_time = post_time_match.group(1)
        post_dt = datetime.strptime(post_time, "%Y-%m-%d %H:%M")
        text = strip_tags(body_raw)
        if "昨日客流" not in text and "早安成都" not in text:
            continue
        content_match = re.search(
            r"(\d{1,2})月(\d{1,2})日[，,]?\s*成都地铁客运量\s*([\d.]+)\s*万人次"
            r"(?:[、，,]\s*市域[（(]郊[）)]铁路客运量\s*([\d.]+)\s*万人次)?"
            r"(?:[、，,]\s*有轨电车客运量\s*([\d.]+)\s*万人次)?",
            text,
        )
        if not content_match:
            logger.warning("微博帖文格式未匹配，已跳过: %s", text[:80])
            continue
        account = "成都地铁运营" if "成都地铁运营" in meta else "成都地铁"
        month, day = int(content_match.group(1)), int(content_match.group(2))
        year = post_dt.year - 1 if month > post_dt.month else post_dt.year
        rows.append(
            {
                "date": f"{year:04d}-{month:02d}-{day:02d}",
                "metro_ridership_wan": content_match.group(3),
                "suburban_rail_wan": content_match.group(4) or "",
                "tram_wan": content_match.group(5) or "",
                "network_total_wan": "",
                "source": f"官方微博@{account}（新浪移动端公开镜像页）",
                "source_url": source_url,
                "fetched_at": fetched_at,
                "raw_text": text,
            }
        )
    if not rows:
        logger.warning("镜像页 %s 未解析到客流帖文，可能页面结构已变更", source_url)
    return rows


def page_text(html: str) -> str:
    """去掉脚本、样式和标签，得到用于正则解析的正文文本。"""
    body = re.sub(r"<script.*?</script>|<style.*?</style>", " ", html, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", body)
    text = text.replace("&nbsp;", " ").replace("&amp;", "&").replace("&#160;", " ")
    return re.sub(r"\s+", " ", text).strip()


def ref_row(
    indicator: str,
    value_text: str,
    unit: str,
    period: str,
    scope: str,
    config: dict,
    fetched_at: str,
    raw_text: str,
) -> dict:
    numeric = re.search(r"[\d.]+", value_text)
    return {
        "indicator": indicator,
        "value_text": value_text,
        "value_num": numeric.group(0) if numeric else "",
        "unit": unit,
        "period": period,
        "scope": scope,
        "source_title": config["title"],
        "source_url": config["url"],
        "fetched_at": fetched_at,
        "raw_text": raw_text[:200],
    }


def parse_reference_page(key: str, html: str, fetched_at: str) -> list[dict]:
    """解析官方文章里的公开平均 / 峰值客流数字；解析不到只告警。"""
    config = next((item for item in REFERENCE_PAGES if item["key"] == key), None)
    if config is None or not html:
        return []
    text = page_text(html)
    rows: list[dict] = []

    def add(indicator: str, match: re.Match | None, unit: str, scope: str = "线网", text_value: str = "") -> None:
        if not match:
            return
        value = text_value or match.group(1)
        rows.append(ref_row(indicator, value, unit, config["period"], scope, config, fetched_at, text))

    if key == "rail_180":
        add("累计客运量", re.search(r"累计客运量突破\s*(\d+)\s*亿人次", text), "亿人次")
        add("日均客运量", re.search(r"日均客运量近\s*(\d+)\s*万人次", text), "万人次", text_value="")
        if rows and rows[-1]["indicator"] == "日均客运量":
            rows[-1]["value_text"] = "近 " + rows[-1]["value_num"]
        add("日均客流密度", re.search(r"日均客流密度每公里\s*([\d.]+)\s*万人次", text), "万人次/公里·日")
        add("运营里程", re.search(r"运营里程已达\s*(\d+)\s*公里", text), "公里")
        add("800 米覆盖通勤比重", re.search(r"800米覆盖通勤比重达到\s*(\d+)%", text), "%")
    elif key == "rail_summer":
        add("暑运总客运量", re.search(r"累计运送乘客数定格在\s*([\d.]+)\s*亿人次", text), "亿人次")
        add("日均客运量", re.search(r"每天平均\s*([\d.]+)\s*万人次", text), "万人次")
        add("周末日均客流", re.search(r"周末日均客流达到\s*([\d.]+)\s*万人次", text), "万人次")
    elif key == "rail_national":
        add("国庆假期总客运量", re.search(r"共计运送乘客\s*([\d.]+)\s*万人次", text), "万人次")
        add("日均客运量", re.search(r"日均\s*([\d.]+)\s*万人次", text), "万人次")
        add("同比增速", re.search(r"日均\s*[\d.]+\s*万人次[，,]\s*较去年同期增长\s*([\d.]+)%", text), "%")
    elif key == "gzw_2025_avg":
        add("日均客运量", re.search(r"2025年[，,]?\s*成都地铁日均客运量\s*(\d+)\s*万人次", text), "万人次")
    elif key == "weibo_record":
        m = re.search(
            r"达到\s*([\d.]+)\s*万人次.*?地铁客运量\s*([\d.]+)\s*万人次"
            r"[、，,]\s*市域[（(]郊[）)]铁路客运量\s*([\d.]+)\s*万人次"
            r"[、，,]\s*有轨电车客运量\s*([\d.]+)\s*万人次",
            text,
        )
        if m:
            rows.append(
                ref_row("单日线网客运量（历史峰值）", m.group(1), "万人次", config["period"], "线网", config, fetched_at, text)
            )
            rows.append(ref_row("其中：地铁客运量", m.group(2), "万人次", config["period"], "线网", config, fetched_at, text))
            rows.append(ref_row("其中：市域铁路客运量", m.group(3), "万人次", config["period"], "线网", config, fetched_at, text))
            rows.append(ref_row("其中：有轨电车客运量", m.group(4), "万人次", config["period"], "线网", config, fetched_at, text))
    if not rows:
        logger.warning("参考页面 %s 未解析到客流数字，已跳过（页面结构可能变化）", config["url"])
    return rows


def read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def write_csv(path: Path, rows: list[dict], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def merge_unique_text(existing: str, new: str, separator: str) -> str:
    """合并来源说明并去重，避免多次运行后出现「官网 + 微博 + 官网 + 微博」。"""
    parts: list[str] = []
    for chunk in (existing or "", new or ""):
        for part in str(chunk).split(separator):
            part = part.strip()
            if part and part not in parts:
                parts.append(part)
    return separator.join(parts)


def merge_daily(existing: list[dict], fresh: list[dict]) -> list[dict]:
    """按日期合并；同一天的新抓取覆盖旧值，历史日期保留，便于每次运行累积序列。"""
    by_date = {row["date"]: row for row in existing if row.get("date")}
    for row in fresh:
        old = by_date.get(row["date"], {})
        merged = {**old, **row}
        # 官网「每日客流」与微博分项口径不同：同一日期两边数值都保留，不为空才覆盖
        for key in ("metro_ridership_wan", "suburban_rail_wan", "tram_wan", "network_total_wan"):
            merged[key] = row.get(key) or old.get(key, "")
        merged["source"] = merge_unique_text(old.get("source", ""), row.get("source", ""), " + ")
        merged["source_url"] = merge_unique_text(old.get("source_url", ""), row.get("source_url", ""), "；")
        merged["raw_text"] = merge_unique_text(old.get("raw_text", ""), row.get("raw_text", ""), "；")
        by_date[row["date"]] = merged
    weekday_names = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
    rows = []
    for date_text in sorted(by_date):
        row = by_date[date_text]
        row["weekday"] = weekday_names[datetime.strptime(date_text, "%Y-%m-%d").weekday()]
        rows.append(row)
    return rows


def main() -> int:
    session = build_session()
    fetched_at = now_iso()
    daily_rows: list[dict] = []
    meta_rows: list[dict] = []
    got_any = False

    try:
        home_html = http_get_text(session, HOME_URL)
        save_raw("chengdurail_home", home_html)
        got_any = True
        home_daily = parse_home_daily(home_html, fetched_at)
        if home_daily:
            daily_rows.append(home_daily)
            logger.info("官网每日客流: %s 万人次 (%s)", home_daily["network_total_wan"], home_daily["date"])
        meta_rows = parse_home_line_meta(home_html, fetched_at)
        logger.info("官网线路概况解析 %s 条", len(meta_rows))
    except ConnectionError as exc:
        logger.error("官网首页抓取失败: %s", exc)

    for mirror_url, raw_name, label in [
        (WEIBO_MIRROR_URL, "sina_chengdu_metro", "@成都地铁"),
        (WEIBO_MIRROR_OP_URL, "sina_chengdu_metro_operation", "@成都地铁运营"),
    ]:
        try:
            sina_html = http_get_text(session, mirror_url)
            save_raw(raw_name, sina_html)
            got_any = True
            weibo_rows = parse_sina_posts(sina_html, fetched_at, mirror_url)
            daily_rows.extend(weibo_rows)
            logger.info("%s 镜像页解析客流帖 %s 条", label, len(weibo_rows))
        except ConnectionError as exc:
            logger.error("%s 镜像页抓取失败: %s", label, exc)

    # 官方公开文章里的日均 / 假期 / 峰值客流，作为平均数据参考
    reference_rows: list[dict] = []
    for page in REFERENCE_PAGES:
        try:
            ref_html = http_get_text(session, page["url"])
            save_raw("ref_" + page["key"], ref_html)
            rows = parse_reference_page(page["key"], ref_html, fetched_at)
            reference_rows.extend(rows)
            logger.info("参考页 %s 解析 %s 条", page["key"], len(rows))
        except ConnectionError as exc:
            logger.warning("参考页抓取失败 %s: %s", page["url"], exc)

    if not got_any:
        logger.error("两个来源都失败，未写出任何文件，保留现有 data/ 不变")
        return 1

    if daily_rows:
        daily_fields = [
            "date",
            "weekday",
            "metro_ridership_wan",
            "suburban_rail_wan",
            "tram_wan",
            "network_total_wan",
            "source",
            "source_url",
            "fetched_at",
            "raw_text",
        ]
        merged_daily = merge_daily(read_csv(DATA_DIR / "daily_ridership.csv"), daily_rows)
        write_csv(DATA_DIR / "daily_ridership.csv", merged_daily, daily_fields)
        logger.info("写出 daily_ridership.csv，共 %s 天", len(merged_daily))
    else:
        logger.warning("本次未解析到任何每日客流记录，未改动 daily_ridership.csv")

    if meta_rows:
        meta_fields = [
            "route_short_name",
            "open_year",
            "official_length_km",
            "stations_official",
            "official_scale_note",
            "source_url",
            "fetched_at",
        ]
        write_csv(DATA_DIR / "line_meta.csv", meta_rows, meta_fields)
        logger.info("写出 line_meta.csv，共 %s 条线路", len(meta_rows))
    else:
        logger.warning("本次未解析到线路概况，未改动 line_meta.csv")

    if reference_rows:
        ref_fields = [
            "indicator",
            "value_text",
            "value_num",
            "unit",
            "period",
            "scope",
            "source_title",
            "source_url",
            "fetched_at",
            "raw_text",
        ]
        write_csv(DATA_DIR / "official_reference.csv", reference_rows, ref_fields)
        logger.info("写出 official_reference.csv，共 %s 条参考指标", len(reference_rows))
    else:
        logger.warning("本次未解析到官方参考客流，未改动 official_reference.csv")

    return 0 if (daily_rows or meta_rows) else 1


if __name__ == "__main__":
    sys.exit(main())
