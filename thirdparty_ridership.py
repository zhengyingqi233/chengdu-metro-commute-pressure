# -*- coding: utf-8 -*-
"""分线客流月报抓取与解析（第三方整理，非官方接口）。

官方（成都轨道集团 / 成都地铁）只公开线网每日总量，不公开分线客流。
本脚本抓取微信公众号「轨行川渝Metro Basin」公开的《成都轨道交通客流月报》
（2024 年 1–4 月），解析每月各线路日均客流，写入 data/line_ridership_monthly.csv，
供 app.py 的需求侧模块使用，并在页面与 README 中明确标注为第三方整理。

说明：
- 月报把“日均客流”定义为每条线路的日均客运量（万人次），不含蓉 2 线有轨电车；
- 分线数值之和与月报给出的线网日均相互校验，偏差超过 1% 时只告警、不写假数据；
- 网页结构变化导致解析不到时给出告警并跳过该月，不补零、不猜值。
"""

from __future__ import annotations

import logging
import re
import time
from datetime import datetime
from pathlib import Path

import pandas as pd
import requests

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
logger = logging.getLogger("thirdparty_ridership")

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
OUTPUT_PATH = DATA_DIR / "line_ridership_monthly.csv"

SOURCE_NAME = "微信公众号「轨行川渝Metro Basin」成都轨道交通客流月报（第三方整理，非官方接口）"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)

MONTHLY_ARTICLES = [
    {
        "month": "2024-01",
        "title": "成都轨道交通2024年1月客流月报",
        "published": "2024-02-09",
        "url": "https://mp.weixin.qq.com/s?__biz=Mzk0ODY0NjE0NQ==&mid=2247484248&idx=1"
        "&sn=8f34c7a3f389f1b4f551855789fd7eff"
        "&chksm=c3653b36f412b2200be55bdaaf0fb4f7c8f8342ebd4e2db6b136ca89bd03faa8d16a1f402e55#rd",
    },
    {
        "month": "2024-02",
        "title": "成都轨道交通2024年2月客流月报",
        "published": "2024-03-13",
        "url": "https://mp.weixin.qq.com/s?__biz=Mzk0ODY0NjE0NQ==&mid=2247485751&idx=1"
        "&sn=a81320dc7da1281a910507af57d71050"
        "&chksm=c3653159f412b84f3262dca187f63ee087630cb1a7001bc9274e2cded92ff2b18e20b96dfc5f#rd",
    },
    {
        "month": "2024-03",
        "title": "成都轨道交通2024年3月客流月报",
        "published": "2024-04-08",
        "url": "https://mp.weixin.qq.com/s?__biz=Mzk0ODY0NjE0NQ==&mid=2247486227&idx=1"
        "&sn=a0a967af70e58ca70f795cb4f03fa31c"
        "&chksm=c365337df412ba6bb9de3b3ae3ae80765a9232d58638cfe055f08f0a6a97b1ad283cc0b54b90#rd",
    },
    {
        "month": "2024-04",
        "title": "成都轨道交通2024年4月客流月报",
        "published": "2024-05-11",
        "url": "https://mp.weixin.qq.com/s?__biz=Mzk0ODY0NjE0NQ==&mid=2247486989&idx=1"
        "&sn=8711d88c3fbad3f3a0be498e135c9e30"
        "&chksm=c3653663f412bf75142d4021ea32a0c91f9a9f39c859577280fe4c0aeab117e20c3aed74c23e#rd",
    },
]

RE_TOTAL = re.compile(r"本月日均客流为\s*([\d.]+)\s*万")
RE_LINE = re.compile(r"(\d{1,2})\s*号线\s*的日均客流为\s*([\d.]+)\s*万")
RE_RONG2 = re.compile(r"蓉\s*2\s*号线\s*的日均客流为\s*([\d.]+)\s*万")


def http_get_text(session: requests.Session, url: str, retries: int = 3) -> str:
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            response = session.get(url, timeout=30)
            response.raise_for_status()
            return response.text
        except requests.RequestException as exc:
            last_error = exc
            logger.warning("第 %s 次请求失败 %s: %s", attempt, url, exc)
            time.sleep(2 * attempt)
    raise ConnectionError(f"请求失败：{url}（{last_error}）")


def extract_article_text(html: str) -> str:
    """取公众号正文（#js_content），去掉标签与多余空白。"""
    text = html.replace("\\x22", '"').replace('\\"', '"')
    match = re.search(r'<div[^>]+id="js_content"[^>]*>(.*?)</div>\s*<script', text, re.S)
    body = match.group(1) if match else text
    body = re.sub(r"<[^>]+>", " ", body)
    import html as html_lib

    body = html_lib.unescape(body)
    return re.sub(r"\s+", " ", body)


def parse_month(html: str) -> tuple[float | None, dict[str, float], float | None]:
    """返回（线网日均、分线日均字典、蓉2 日均）。"""
    text = extract_article_text(html)
    total_match = RE_TOTAL.search(text)
    total = float(total_match.group(1)) if total_match else None

    lines: dict[str, float] = {}
    for match in RE_LINE.finditer(text):
        number, value = match.group(1), float(match.group(2))
        # 排除“蓉2号线”里被误匹配的 2 号线：看匹配前几个字符是否含“蓉”
        prefix = text[max(0, match.start() - 4) : match.start()]
        if "蓉" in prefix:
            continue
        lines[f"{number}号线"] = value

    rong = RE_RONG2.search(text)
    return total, lines, (float(rong.group(1)) if rong else None)


def main() -> None:
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})
    rows: list[dict] = []
    fetched_at = datetime.now().astimezone().isoformat(timespec="seconds")

    for article in MONTHLY_ARTICLES:
        try:
            html = http_get_text(session, article["url"])
        except ConnectionError as exc:
            logger.warning("跳过 %s：%s", article["month"], exc)
            continue
        total, lines, rong = parse_month(html)
        if not lines:
            logger.warning("%s 未解析到分线客流（页面结构可能变化），已跳过", article["month"])
            continue
        if total is None:
            logger.warning("%s 未解析到线网日均，分线仍写入但缺校验值", article["month"])
        else:
            line_sum = sum(lines.values())
            deviation = abs(line_sum - total) / total * 100
            logger.info(
                "%s 分线 %s 条，合计 %.2f 万 vs 月报线网 %.2f 万（偏差 %.2f%%）",
                article["month"], len(lines), line_sum, total, deviation,
            )
            if deviation > 1.0:
                logger.warning("%s 分线合计与线网日均偏差 %.2f%% > 1%%，请人工核对", article["month"], deviation)
        for route_name, value in sorted(
            lines.items(), key=lambda item: int(re.sub(r"\D", "", item[0]))
        ):
            rows.append(
                {
                    "month": article["month"],
                    "route_short_name": route_name,
                    "avg_ridership_wan": value,
                    "network_total_wan": total,
                    "tram_rong2_wan": rong,
                    "article_title": article["title"],
                    "article_published": article["published"],
                    "source": SOURCE_NAME,
                    "source_url": article["url"],
                    "fetched_at": fetched_at,
                }
            )
        time.sleep(1)

    if not rows:
        raise SystemExit("没有解析到任何月份的分线客流，未写入文件。")

    frame = pd.DataFrame(rows)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    frame.to_csv(OUTPUT_PATH, index=False, encoding="utf-8-sig")
    logger.info("已写入 %s（%s 行，%s 个月）", OUTPUT_PATH, len(frame), frame["month"].nunique())


if __name__ == "__main__":
    main()
