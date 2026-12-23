# -*- coding: utf-8 -*-
"""成都地铁通勤压力可视化页面。

读取 spider.py、demand_spider.py 与 thirdparty_ridership.py 导出的 CSV，在课堂上演示：
1. 线网和站点落在地图上，可按线路筛选；
2. 站点规模、换乘站、平均站间距等基础指标；
3. 相邻站过远的区段，作为通勤覆盖缺口；
4. 官方线路里程对照、开通年时间轴、官方每日客流；
5. 分线客流强度（第三方月报，需求侧补充）；
6. 最少换乘次数可达性与近邻异名站对；
7. A→B 通勤压力指数（衡量指标：车上负荷 60% + 换乘负担 25% + 绕行 15%）。

线网与官方每日客流描述几何结构和总量；分线客流来自第三方公开整理（2024 年 1–4 月），
不是官方接口；仍不包含分时断面、限流和列车满载率，页面不把站间距说成拥挤度。
"""

from __future__ import annotations

from collections import defaultdict, deque
from pathlib import Path

import altair as alt
import pandas as pd
import pydeck as pdk
import streamlit as st

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"

# 天府广场是线网几何中心的参照站。坐标从抓取结果里读，不在代码里写死经纬度。
CENTER_STOP_NAME = "天府广场"
# 课堂演示的默认缺口阈值：相邻站超过 2 公里，步行接驳明显变长。
DEFAULT_GAP_M = 2000


def hex_to_rgb(color: str) -> list[int]:
    """线路颜色是 6 位十六进制。非法颜色退回深蓝色，避免地图图层报错。"""
    text = str(color or "").replace("#", "").strip()
    if len(text) != 6:
        return [31, 78, 121]
    try:
        return [int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)]
    except ValueError:
        return [31, 78, 121]


@st.cache_data(show_spinner="正在读取线网数据…")
def load_tables() -> dict[str, pd.DataFrame]:
    """读取 data 目录中的 CSV。文件缺失时给出明确提示，而不是抛出长堆栈。"""
    required = ["stops.csv", "routes.csv", "stop_times.csv", "segments.csv", "feed_info.csv"]
    missing = [name for name in required if not (DATA_DIR / name).exists()]
    if missing:
        raise FileNotFoundError("缺少 " + "、".join(missing) + "。请先在项目目录运行 python spider.py")

    tables = {}
    for name in required:
        tables[name.replace(".csv", "")] = pd.read_csv(DATA_DIR / name, encoding="utf-8-sig")
    # 线路元数据、每日客流与分线月报分别是官方爬取 / 第三方整理，缺失时跳过对应模块，不影响线网地图。
    for name in ["line_meta.csv", "daily_ridership.csv", "official_reference.csv", "line_ridership_monthly.csv"]:
        path = DATA_DIR / name
        if path.exists():
            tables[name.replace(".csv", "")] = pd.read_csv(path, encoding="utf-8-sig")
    return tables


def haversine_km(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    """两点球面距离（公里）。"""
    import math

    radius = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    return 2 * radius * math.asin(math.sqrt(a))


@st.cache_data(show_spinner=False)
def build_line_graph(stops: pd.DataFrame) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    """站点—线路二部图：站名 → 所属线路名集合，线路名 → 站名集合。"""
    lines_of: dict[str, set[str]] = {}
    stations_by_line: dict[str, set[str]] = defaultdict(set)
    for row in stops.itertuples(index=False):
        names = {item for item in str(row.line_names or "").split("|") if item}
        lines_of[str(row.stop_name)] = names
        for line in names:
            stations_by_line[line].add(str(row.stop_name))
    return lines_of, stations_by_line


def min_transfers(
    lines_of: dict[str, set[str]],
    stations_by_line: dict[str, set[str]],
    source: str,
) -> dict[str, int]:
    """0-1 BFS：换线记 1 次，同线内移动记 0 次。返回源站到各站的最少换乘次数。"""
    distance: dict[tuple[str, str], int] = {}
    queue: deque[tuple[str, str]] = deque()
    for line in lines_of.get(source, set()):
        distance[("L", line)] = 0
        queue.append(("L", line))
    while queue:
        kind, node = queue.popleft()
        cost = distance[(kind, node)]
        if kind == "L":
            for station in stations_by_line.get(node, set()):
                key = ("S", station)
                if distance.get(key, 10**9) > cost:
                    distance[key] = cost
                    queue.appendleft(key)
        else:
            for line in lines_of.get(node, set()):
                key = ("L", line)
                if distance.get(key, 10**9) > cost + 1:
                    distance[key] = cost + 1
                    queue.append(key)
    return {
        name: distance[("S", name)]
        for name in lines_of
        if ("S", name) in distance
    }


TRANSFER_PENALTY_MIN = 6.0
RIDE_SPEED_KMH = 35.0
PRESSURE_WEIGHTS = {"load": 0.60, "transfer": 0.25, "detour": 0.15}
TRANSFER_SCORE = {0: 0.0, 1: 40.0, 2: 70.0}
# 分级不拍固定分数：用全网站对得分分布的第 40 / 70 / 90 百分位做切点。
PRESSURE_LEVEL_QUANTILES = (0.40, 0.70, 0.90)


@st.cache_data(show_spinner=False)
def pressure_score_thresholds(
    stops: pd.DataFrame,
    segments: pd.DataFrame,
    intensity_map: dict[str, float],
    fallback_intensity: float,
    max_intensity: float,
) -> dict:
    """跑全量站对（有向），取压力指数分布的 P40 / P70 / P90 作为分级阈值。

    同一套 Dijkstra：状态为 (站点, 线路)，乘车 35 km/h、换乘 6 分钟；
    在松弛时累计乘距、按乘距加权的强度与换乘次数，不必回溯路径。
    返回 {"p40", "p70", "p90", "n_pairs"}；站点间不可达的对不参与统计。
    """
    import heapq

    coords = {
        str(row.stop_name): (float(row.stop_lon), float(row.stop_lat))
        for row in stops.itertuples(index=False)
    }
    lines_of, _ = build_line_graph(stops)
    adj: dict[tuple[str, str], list[tuple[tuple[str, str], float, float, str]]] = defaultdict(list)
    seen = set()
    one_way = segments[segments["direction_id"].astype(str) == "0"]
    for row in one_way.itertuples(index=False):
        start, end = str(row.from_stop), str(row.to_stop)
        line, dist_m = str(row.route_short_name), float(row.distance_m)
        if (line, start, end) in seen:
            continue
        seen.add((line, start, end))
        minutes = dist_m / 1000.0 / RIDE_SPEED_KMH * 60.0
        adj[(start, line)].append(((end, line), minutes, dist_m, "ride"))
        adj[(end, line)].append(((start, line), minutes, dist_m, "ride"))
    for station, names in lines_of.items():
        for l1 in names:
            for l2 in names:
                if l1 != l2:
                    adj[(station, l1)].append(((station, l2), TRANSFER_PENALTY_MIN, 0.0, "transfer"))

    scores: list[float] = []
    for origin in lines_of:
        dist: dict[tuple[str, str], float] = {}
        acc_d: dict[tuple[str, str], float] = {}
        acc_i: dict[tuple[str, str], float] = {}
        acc_t: dict[tuple[str, str], int] = {}
        queue: list[tuple[float, tuple[str, str]]] = []
        for line in lines_of[origin]:
            state = (origin, line)
            dist[state] = 0.0
            acc_d[state] = 0.0
            acc_i[state] = 0.0
            acc_t[state] = 0
            heapq.heappush(queue, (0.0, state))
        while queue:
            cost, state = heapq.heappop(queue)
            if cost > dist.get(state, float("inf")) + 1e-9:
                continue
            station, line = state
            d0, i0, t0 = acc_d[state], acc_i[state], acc_t[state]
            for nxt, minutes, dist_m, kind in adj.get(state, []):
                next_cost = cost + minutes
                if next_cost < dist.get(nxt, float("inf")) - 1e-12:
                    dist[nxt] = next_cost
                    if kind == "ride":
                        acc_d[nxt] = d0 + dist_m
                        acc_i[nxt] = i0 + dist_m * intensity_map.get(line, fallback_intensity)
                        acc_t[nxt] = t0
                    else:
                        acc_d[nxt] = d0
                        acc_i[nxt] = i0
                        acc_t[nxt] = t0 + 1
                    heapq.heappush(queue, (next_cost, nxt))
        lon0, lat0 = coords[origin]
        for dest, names in lines_of.items():
            if dest == origin:
                continue
            best_state, best_t = None, float("inf")
            for line in names:
                state = (dest, line)
                if dist.get(state, float("inf")) < best_t:
                    best_t, best_state = dist[state], state
            if best_state is None or acc_d[best_state] <= 0:
                continue
            total_km = acc_d[best_state] / 1000.0
            lon1, lat1 = coords[dest]
            straight_km = max(haversine_km(lon0, lat0, lon1, lat1), 0.05)
            load_score = min(100.0, acc_i[best_state] / acc_d[best_state] / max_intensity * 100.0)
            transfer_score = TRANSFER_SCORE.get(acc_t[best_state], 100.0)
            detour_score = max(0.0, min(1.0, (total_km / straight_km - 1.1) / 0.9)) * 100.0
            scores.append(
                PRESSURE_WEIGHTS["load"] * load_score
                + PRESSURE_WEIGHTS["transfer"] * transfer_score
                + PRESSURE_WEIGHTS["detour"] * detour_score
            )
    series = pd.Series(scores)
    q40, q70, q90 = PRESSURE_LEVEL_QUANTILES
    return {
        "p40": float(series.quantile(q40)),
        "p70": float(series.quantile(q70)),
        "p90": float(series.quantile(q90)),
        "n_pairs": int(series.size),
    }


def line_load_intensities(
    monthly: pd.DataFrame, line_meta: pd.DataFrame
) -> tuple[dict[str, float], float, float]:
    """各线路客流强度（万人次/公里·日）= 2024 月报月日均客流 ÷ 官方里程。

    返回 (线路→强度, 中位数, 最大值)。13、27、30 号线 2024 年 1–4 月尚未开通，
    分线月报没有它们，调用方用中位数暂代并显式标注。
    """
    data = monthly.copy()
    data["route_short_name"] = data["route_short_name"].astype(str)
    data["avg_ridership_wan"] = pd.to_numeric(data["avg_ridership_wan"], errors="coerce")
    mean_wan = data.groupby("route_short_name")["avg_ridership_wan"].mean()
    meta = line_meta.copy()
    meta["route_short_name"] = meta["route_short_name"].astype(str)
    lengths = pd.to_numeric(
        meta.set_index("route_short_name")["official_length_km"], errors="coerce"
    )
    intensity = (mean_wan / lengths).dropna()
    intensity_map = {str(key): float(value) for key, value in intensity.items()}
    return intensity_map, float(intensity.median()), float(intensity.max())


def shortest_transit_route(
    stops: pd.DataFrame,
    segments: pd.DataFrame,
    origin: str,
    destination: str,
) -> dict | None:
    """按总时间最短找 A→B 路径：乘车按 35 km/h，换一次线加 6 分钟。

    状态是 (站点, 线路)：同一状态内沿相邻站移动，同站换到另一条线付换乘时间。
    返回分段线路、换乘站、乘距、直线距离与预计时间；不可达返回 None。
    """
    import heapq

    coords = {
        str(row.stop_name): (float(row.stop_lon), float(row.stop_lat))
        for row in stops.itertuples(index=False)
    }
    lines_of, _ = build_line_graph(stops)
    if origin not in lines_of or destination not in lines_of:
        return None

    ride: dict[tuple[str, str], list[tuple[str, float]]] = defaultdict(list)
    one_way = segments[segments["direction_id"].astype(str) == "0"]
    for row in one_way.itertuples(index=False):
        start, end = str(row.from_stop), str(row.to_stop)
        line, dist_m = str(row.route_short_name), float(row.distance_m)
        ride[(start, line)].append((end, dist_m))
        ride[(end, line)].append((start, dist_m))

    best: dict[tuple[str, str], float] = {}
    prev: dict[tuple[str, str], tuple[tuple[str, str], str, float]] = {}
    queue: list[tuple[float, tuple[str, str]]] = []
    for line in lines_of[origin]:
        state = (origin, line)
        best[state] = 0.0
        heapq.heappush(queue, (0.0, state))

    end_state = None
    while queue:
        cost, state = heapq.heappop(queue)
        if cost > best.get(state, float("inf")) + 1e-9:
            continue
        station, line = state
        if station == destination:
            end_state = state
            break
        for nxt, dist_m in ride.get(state, []):
            next_cost = cost + dist_m / 1000.0 / RIDE_SPEED_KMH * 60.0
            next_state = (nxt, line)
            if next_cost < best.get(next_state, float("inf")):
                best[next_state] = next_cost
                prev[next_state] = (state, "ride", dist_m)
                heapq.heappush(queue, (next_cost, next_state))
        for other_line in lines_of.get(station, set()):
            if other_line == line:
                continue
            next_state = (station, other_line)
            next_cost = cost + TRANSFER_PENALTY_MIN
            if next_cost < best.get(next_state, float("inf")):
                best[next_state] = next_cost
                prev[next_state] = (state, "transfer", 0.0)
                heapq.heappush(queue, (next_cost, next_state))
    if end_state is None:
        return None

    states = [end_state]
    while states[-1] in prev:
        states.append(prev[states[-1]][0])
    states.reverse()

    legs: list[dict] = []
    transfer_events: list[dict] = []
    segment_rows: list[dict] = []
    for left, right in zip(states[:-1], states[1:]):
        _, kind, dist_m = prev[right]
        if kind == "transfer":
            transfer_events.append(
                {"station": left[0], "from": left[1], "to": right[1]}
            )
            continue
        segment_rows.append(
            {"line": right[1], "from": left[0], "to": right[0], "distance_m": dist_m}
        )
        if legs and legs[-1]["line"] == right[1] and legs[-1]["to"] == left[0]:
            legs[-1]["to"] = right[0]
            legs[-1]["km"] += dist_m / 1000.0
        else:
            legs.append(
                {"line": right[1], "from": left[0], "to": right[0], "km": dist_m / 1000.0}
            )
    for leg in legs:
        leg["km"] = round(leg["km"], 2)

    total_km = sum(row["distance_m"] for row in segment_rows) / 1000.0
    lon_a, lat_a = coords[origin]
    lon_b, lat_b = coords[destination]
    straight_km = max(haversine_km(lon_a, lat_a, lon_b, lat_b), 0.05)
    transfer_count = len(transfer_events)
    return {
        "origin": origin,
        "destination": destination,
        "legs": legs,
        "segments": segment_rows,
        "transfers": transfer_events,
        "transfer_count": transfer_count,
        "total_km": total_km,
        "straight_km": straight_km,
        "ride_min": total_km / RIDE_SPEED_KMH * 60.0,
        "total_min": total_km / RIDE_SPEED_KMH * 60.0
        + transfer_count * TRANSFER_PENALTY_MIN,
    }


def commute_pressure_index(
    route: dict,
    intensity_map: dict[str, float],
    fallback_intensity: float,
    max_intensity: float,
    level_thresholds: dict | None = None,
) -> dict:
    """A→B 通勤压力指数：车上负荷 60% + 换乘负担 25% + 绕行 15%，输出 0–100。

    level_thresholds 传入全量站对的分位阈值（P40/P70/P90）时按分位定级；
    不传则退回旧的固定切点（35/55/70），仅用于离线对照。
    """
    total_m = sum(row["distance_m"] for row in route["segments"]) or 1.0
    path_intensity = (
        sum(
            row["distance_m"] * intensity_map.get(row["line"], fallback_intensity)
            for row in route["segments"]
        )
        / total_m
    )
    load_score = min(100.0, path_intensity / max_intensity * 100.0)
    transfer_count = route["transfer_count"]
    transfer_score = TRANSFER_SCORE.get(transfer_count, 100.0)
    detour_ratio = route["total_km"] / route["straight_km"]
    detour_score = max(0.0, min(1.0, (detour_ratio - 1.1) / 0.9)) * 100.0
    score = (
        PRESSURE_WEIGHTS["load"] * load_score
        + PRESSURE_WEIGHTS["transfer"] * transfer_score
        + PRESSURE_WEIGHTS["detour"] * detour_score
    )
    if level_thresholds:
        if score < level_thresholds["p40"]:
            level = "低"
        elif score < level_thresholds["p70"]:
            level = "中等"
        elif score < level_thresholds["p90"]:
            level = "较高"
        else:
            level = "高"
    elif score < 35:
        level = "低"
    elif score < 55:
        level = "中等"
    elif score < 70:
        level = "较高"
    else:
        level = "高"
    missing = sorted(
        {row["line"] for row in route["segments"] if row["line"] not in intensity_map}
    )
    return {
        "score": score,
        "level": level,
        "load_score": load_score,
        "transfer_score": transfer_score,
        "detour_score": detour_score,
        "path_intensity": path_intensity,
        "detour_ratio": detour_ratio,
        "missing_lines": missing,
    }


@st.cache_data(show_spinner=False)
def nearby_cross_line_pairs(stops: pd.DataFrame, threshold_m: float = 900.0) -> pd.DataFrame:
    """不同站名、不共享任何线路名称、直线距离小于阈值的站对（出闸/步行换乘机会）。"""
    lines_of, _ = build_line_graph(stops)
    records = [
        (str(row.stop_name), float(row.stop_lon), float(row.stop_lat))
        for row in stops.itertuples(index=False)
    ]
    rows = []
    for i in range(len(records)):
        name_a, lon_a, lat_a = records[i]
        lines_a = lines_of.get(name_a, set())
        for j in range(i + 1, len(records)):
            name_b, lon_b, lat_b = records[j]
            lines_b = lines_of.get(name_b, set())
            if lines_a & lines_b:
                continue
            distance_m = haversine_km(lon_a, lat_a, lon_b, lat_b) * 1000
            if distance_m < threshold_m:
                rows.append(
                    {
                        "站 A": name_a,
                        "A 线路": " / ".join(sorted(lines_a)),
                        "站 B": name_b,
                        "B 线路": " / ".join(sorted(lines_b)),
                        "距离（米）": int(round(distance_m)),
                    }
                )
    return (
        pd.DataFrame(rows)
        .sort_values("距离（米）")
        .reset_index(drop=True)
        if rows
        else pd.DataFrame(columns=["站 A", "A 线路", "站 B", "B 线路", "距离（米）"])
    )


def station_points(stops: pd.DataFrame, selected_route_ids: set[str]) -> pd.DataFrame:
    """把同一站名在不同线路上的记录收成一个点，便于地图点击。"""
    name_column = "line_names" if "line_names" in stops.columns else "lines"
    rows = []
    for name, group in stops.groupby("stop_name"):
        route_ids = []
        for raw in group["lines"].fillna(""):
            route_ids.extend([item for item in str(raw).split("|") if item])
        route_ids = sorted(set(route_ids))
        if selected_route_ids and not (set(route_ids) & selected_route_ids):
            continue
        line_names = []
        for raw in group[name_column].fillna(""):
            line_names.extend([item for item in str(raw).split("|") if item])
        # 按线路名称计数。同一条线的支线 id 不同，不应显示成两线换乘。
        line_count = len(set(line_names)) if name_column == "line_names" else len(route_ids)
        # 换乘站用橙色，普通站用蓝色。线数越多，点越大。
        if line_count >= 3:
            color = [196, 61, 45, 220]
        elif line_count == 2:
            color = [232, 122, 42, 210]
        else:
            color = [36, 99, 166, 190]
        rows.append(
            {
                "stop_name": name,
                "lon": float(group["stop_lon"].mean()),
                "lat": float(group["stop_lat"].mean()),
                "line_count": line_count,
                "is_transfer": int(line_count >= 2),
                "radius": 70 + line_count * 35,
                "color": color,
            }
        )
    return pd.DataFrame(rows)


def with_pair_key(frame: pd.DataFrame) -> pd.DataFrame:
    """物理区间键：两端站名排序后拼接。旧 CSV 没有该列时在页面侧补上。"""
    if "pair_key" in frame.columns:
        return frame
    data = frame.copy()
    data["pair_key"] = [
        "|".join(sorted((str(left), str(right))))
        for left, right in zip(data["from_stop"], data["to_stop"])
    ]
    return data


def filter_direction(frame: pd.DataFrame, selected_route_ids: set[str]) -> pd.DataFrame:
    """地图和缺口只看每个线路的一个方向，避免上下行把同一段画两次。"""
    data = frame[frame["direction_id"].astype(str) == "0"].copy()
    if selected_route_ids:
        data = data[data["route_id"].astype(str).isin(selected_route_ids)]
    return data


def distance_to_center_km(points: pd.DataFrame, center_lon: float, center_lat: float) -> pd.Series:
    """站点到参照站的近似距离（公里）。成都范围不大，用平面近似足够分圈层。"""
    # 纬度 1 度约 111 公里；经度在北纬 30 度约 96 公里。
    d_lat = (points["lat"] - center_lat) * 111.0
    d_lon = (points["lon"] - center_lon) * 96.0
    return (d_lat**2 + d_lon**2) ** 0.5


def ring_label(distance_km: float) -> str:
    if distance_km < 8:
        return "核心区（<8公里）"
    if distance_km < 20:
        return "近郊（8–20公里）"
    return "远郊（≥20公里）"


def main() -> None:
    st.set_page_config(
        page_title="成都地铁通勤压力可视化",
        page_icon="🚇",
        layout="wide",
    )
    st.title("成都地铁通勤压力可视化分析")
    st.caption(
        "数据分析可视化课程作业 · 线网覆盖、换乘衔接、官方每日客流与 A→B 通勤压力指数；"
        "分线客流为第三方月报整理（2024 年 1–4 月），不含分时断面与满载率"
    )

    try:
        tables = load_tables()
    except FileNotFoundError as exc:
        st.error(str(exc))
        st.stop()
    except (OSError, pd.errors.ParserError, UnicodeError) as exc:
        st.error(f"CSV 读取失败：{exc}")
        st.stop()

    stops = tables["stops"]
    routes = tables["routes"].sort_values("route_sort")
    segments = with_pair_key(tables["segments"])
    feed = tables["feed_info"].iloc[0]
    line_meta = tables.get("line_meta")
    daily = tables.get("daily_ridership")
    reference = tables.get("official_reference")
    monthly = tables.get("line_ridership_monthly")

    with st.sidebar:
        st.header("筛选")
        # 按线路名称筛选：1 号线在数据源里分成两个分支（route_id 不同），对乘客仍是同一条线。
        route_name_by_id = {
            str(k): str(v)
            for k, v in routes.set_index("route_id")["route_short_name"].to_dict().items()
        }
        line_names = (
            routes.sort_values("route_sort")["route_short_name"]
            .astype(str)
            .drop_duplicates()
            .tolist()
        )
        selected_lines = st.multiselect(
            "线路（一条线包含全部支线）",
            options=line_names,
            default=line_names,
            help="1 号线有两条支线，数据里是两个 route_id，这里合并成一条线路选择。",
        )
        selected_line_set = set(selected_lines)
        selected_route_ids = {
            route_id for route_id, name in route_name_by_id.items() if name in selected_line_set
        }
        gap_m = st.slider(
            "覆盖缺口阈值（米）",
            min_value=800,
            max_value=5000,
            value=DEFAULT_GAP_M,
            step=100,
            help="相邻两站球面距离超过该值时，记为通勤覆盖缺口。",
        )
        st.divider()
        st.markdown("**数据来源**")
        st.write(str(feed.get("source", "")))
        st.caption(str(feed.get("fetched_at", "")))
        st.caption(str(feed.get("note", "")))

    if not selected_route_ids:
        st.warning("请至少选择一条线路。")
        st.stop()

    points = station_points(stops, selected_route_ids)
    one_way = filter_direction(segments, selected_route_ids)
    if points.empty or one_way.empty:
        st.warning("当前筛选下没有可展示的站点。")
        st.stop()

    one_way = one_way.copy()
    # 共线区段（如 18/19 号线）在数据里每条线各有一行，按无序站对作为物理区间去重。
    one_way["pair_key"] = [
        tuple(sorted((str(a), str(b))))
        for a, b in zip(one_way["from_stop"], one_way["to_stop"])
    ]
    one_way["is_gap"] = one_way["distance_m"] >= gap_m
    gap_raw = one_way[one_way["is_gap"]].sort_values("distance_m", ascending=False)
    # 共线区间在多条线路上各有一行。平均站间距和缺口按物理区间只计一次。
    phys = one_way.drop_duplicates("pair_key")
    gaps = (
        gap_raw.groupby("pair_key", sort=False)
        .agg(
            线路=("route_short_name", lambda s: " / ".join(sorted(set(map(str, s))))),
            起点站=("from_stop", "first"),
            终点站=("to_stop", "first"),
            站间距米=("distance_m", "first"),
        )
        .reset_index(drop=True)
        .rename(columns={"站间距米": "站间距（米）"})
    )
    if not gaps.empty:
        gaps["站间距（米）"] = gaps["站间距（米）"].round(0).astype(int)

    center_match = points[points["stop_name"] == CENTER_STOP_NAME]
    if center_match.empty:
        center_lon = float(points["lon"].median())
        center_lat = float(points["lat"].median())
        center_note = "数据中没有天府广场，圈层改以站点坐标中位数为参照"
    else:
        center_lon = float(center_match.iloc[0]["lon"])
        center_lat = float(center_match.iloc[0]["lat"])
        center_note = f"圈层以{CENTER_STOP_NAME}为参照"

    points["distance_km"] = distance_to_center_km(points, center_lon, center_lat).round(2)
    points["ring"] = points["distance_km"].map(ring_label)
    # 按全量线网计算到参照站的最少换乘次数，再贴到地图点上。
    lines_of_all, stations_by_line_all = build_line_graph(stops)
    center_transfers = (
        min_transfers(lines_of_all, stations_by_line_all, CENTER_STOP_NAME)
        if CENTER_STOP_NAME in lines_of_all
        else {}
    )
    points["to_center_transfers"] = (
        points["stop_name"].astype(str).map(center_transfers).fillna(-1).astype(int)
    )
    points["to_center_transfer_text"] = points["to_center_transfers"].map(
        lambda value: "—" if value < 0 else f"{value} 次"
    )

    # 全量线网的物理区间及归属线路，用于线路级对照（分类不随侧边栏筛选变化）。
    network = segments[segments["direction_id"].astype(str) == "0"]
    owners = network.groupby("pair_key", sort=False).agg(
        distance_m=("distance_m", "first"),
        line_names=("route_short_name", lambda series: set(map(str, series))),
    )

    transfer_count = int(points["is_transfer"].sum())
    mean_gap = float(phys["distance_m"].mean())
    max_gap = float(gap_raw["distance_m"].max()) if not gap_raw.empty else 0.0

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("线路", f"{len(selected_lines)} 条")
    c2.metric("站点（去重）", f"{len(points)} 座")
    c3.metric("换乘站", f"{transfer_count} 座")
    c4.metric("平均站间距", f"{mean_gap / 1000:.2f} 公里")
    c5.metric("覆盖缺口段", f"{len(gaps)} 段")

    st.markdown("### 线网地图")
    st.caption(
        "蓝点是普通站，橙点是两线换乘，红点是三线及以上换乘。"
        "线段按站间距着色：短间距偏绿，超过阈值偏红。"
        + center_note
    )

    path_records = []
    for row in one_way.itertuples(index=False):
        # 超过阈值的区间用红色加粗，其余区间用线路色。
        if row.distance_m >= gap_m:
            color = [214, 69, 69]
            width = 90
        else:
            color = hex_to_rgb(row.route_color)
            width = 45
        path_records.append(
            {
                "path": [[row.from_lon, row.from_lat], [row.to_lon, row.to_lat]],
                "color": color,
                "width": width,
                "tooltip": f"{row.route_short_name} {row.from_stop} → {row.to_stop}：{row.distance_m:.0f} 米",
            }
        )
    paths = pd.DataFrame(path_records)
    point_layer = pdk.Layer(
        "ScatterplotLayer",
        data=points,
        get_position="[lon, lat]",
        get_fill_color="color",
        get_radius="radius",
        radius_min_pixels=4,
        radius_max_pixels=16,
        pickable=True,
    )
    path_layer = pdk.Layer(
        "PathLayer",
        data=paths,
        get_path="path",
        get_color="color",
        get_width="width",
        width_min_pixels=2,
        pickable=True,
    )
    view = pdk.ViewState(
        latitude=float(points["lat"].mean()),
        longitude=float(points["lon"].mean()),
        zoom=10,
        pitch=0,
    )
    deck = pdk.Deck(
        layers=[path_layer, point_layer],
        initial_view_state=view,
        # Carto 底图不需要 Mapbox token，课堂电脑上也能打开。
        map_style="https://basemaps.cartocdn.com/gl/positron-gl-style/style.json",
        tooltip={
            "text": "{stop_name}\n衔接线路数：{line_count}\n到天府广场最少换乘：{to_center_transfer_text}\n距参照点：{distance_km} 公里"
        },
    )
    st.pydeck_chart(deck, use_container_width=True)

    left, right = st.columns(2)
    # 各线路平均站间距：自身区间 / 含共线区间，按物理区间去重后计算。
    spacing_rows = []
    for route_name in selected_lines:
        own = owners.loc[owners["line_names"].map(lambda names: names == {route_name}), "distance_m"]
        included = owners.loc[owners["line_names"].map(lambda names: route_name in names), "distance_m"]
        spacing_rows.append(
            {
                "线路": route_name,
                "自身区间（公里）": round(float(own.mean()) / 1000, 2) if len(own) else None,
                "含共线区间（公里）": round(float(included.mean()) / 1000, 2) if len(included) else None,
            }
        )
    spacing = pd.DataFrame(spacing_rows).set_index("线路")
    # 按线路名称汇总去重站点数，避免 1 号线两个分支各算一次。
    line_names_per_stop = (
        stops["line_names"].fillna("").astype(str).str.split("|").explode().reset_index(drop=True)
    )
    counts = (
        stops.assign(line_name=line_names_per_stop)
        .loc[lambda frame: frame["line_name"].isin(selected_lines)]
        .groupby("line_name")["stop_name"]
        .nunique()
        .rename("站点数")
    )
    # 官方里程与弦长的总体差距，写成动态文字，避免换数据后口径说明过时。
    overall_note = ""
    if line_meta is not None and not line_meta.empty:
        official_sum = float(pd.to_numeric(line_meta["official_length_km"], errors="coerce").sum())
        meta_names = set(line_meta["route_short_name"].astype(str))
        chord_sum = float(
            owners.loc[owners["line_names"].map(lambda names: bool(names & meta_names)), "distance_m"].sum()
        ) / 1000
        if official_sum > 0:
            overall_note = (
                f"站间距是球面弦长，官网列出的 {len(meta_names)} 条线官方里程合计 {official_sum:.1f} 公里，"
                f"本项目对应物理区间弦长 {chord_sum:.1f} 公里（低 {abs(chord_sum - official_sum) / official_sum * 100:.0f}%），"
                "2000 米阈值约相当于 2.1–2.2 公里轨道。"
            )
    with left:
        st.markdown("### 各线路平均站间距")
        # 用分组柱（并排）而不是 st.bar_chart：后者会把两个口径叠加成一根柱，
        # 让 18/19 号线的共线区间看起来像两倍长度。
        spacing_long = (
            spacing.reset_index()
            .melt(id_vars="线路", var_name="口径", value_name="平均站间距（公里）")
            .dropna(subset=["平均站间距（公里）"])
        )
        spacing_order = spacing.index.tolist()
        spacing_chart = (
            alt.Chart(spacing_long)
            .mark_bar()
            .encode(
                x=alt.X("线路:N", sort=spacing_order, axis=alt.Axis(labelAngle=-60, title=None)),
                xOffset=alt.XOffset(
                    "口径:N", sort=["自身区间（公里）", "含共线区间（公里）"]
                ),
                y=alt.Y("平均站间距（公里）:Q", title="平均站间距（公里）"),
                color=alt.Color(
                    "口径:N",
                    title="",
                    scale=alt.Scale(
                        domain=["自身区间（公里）", "含共线区间（公里）"],
                        range=["#9ecae1", "#08519c"],
                    ),
                    legend=alt.Legend(orient="bottom"),
                ),
                tooltip=["线路:N", "口径:N", "平均站间距（公里）:Q"],
            )
            .properties(height=300)
        )
        st.altair_chart(spacing_chart, use_container_width=True)
        st.caption(
            "「自身区间」只统计仅属于该线的物理区间，「含共线区间」把与其他线共用的区间也算进来。"
            "分类按全量线网计算，侧边栏只决定显示哪些线。"
            "19 号线含与 18 号线共线 4 段约 35.3 公里。"
            + overall_note
            + "平均站间距越大，这条线两端的步行和公交接驳越长。"
        )
    with right:
        st.markdown("### 各线路站点规模")
        st.bar_chart(counts)
        st.caption("站点多不代表覆盖均匀，要和左图的站间距一起看。")

    st.markdown("### 通勤覆盖缺口")
    dedupe_note = (
        f"原始记录 {len(gap_raw)} 段，按物理区间合并共线重复后为 {len(gaps)} 段。"
        if len(gap_raw) != len(gaps)
        else "同一物理区间只计一次。"
    )
    gap_sentence = (
        f"当前阈值 **{gap_m} 米**。筛选范围内共有 **{len(gaps)}** 个相邻站区间超过该距离，"
        f"最长一段 **{max_gap / 1000:.2f} 公里**。{dedupe_note}"
        if len(gaps)
        else f"当前阈值 **{gap_m} 米**，筛选范围内没有超过该距离的相邻站区间。{dedupe_note}"
    )
    st.write(
        gap_sentence
        + "这些区段是线网几何上的覆盖偏弱处：住在两站之间的人，走到车站的时间更长。"
    )
    if gaps.empty:
        st.success("按当前阈值，筛选线路上没有超距区段。可以把阈值调低再看。")
    else:
        gap_show = 12
        st.dataframe(gaps.head(gap_show), use_container_width=True, hide_index=True)
        if len(gaps) > gap_show:
            st.caption(
                f"按站间距从大到小只列前 {gap_show} 段（共 {len(gaps)} 段），完整清单见 data/segments.csv。"
            )

    ring_order = ["核心区（<8公里）", "近郊（8–20公里）", "远郊（≥20公里）"]
    ring_summary = (
        points.groupby("ring")
        .agg(站点数=("stop_name", "count"), 换乘站=("is_transfer", "sum"), 平均距中心公里=("distance_km", "mean"))
        .reindex(ring_order)
        .dropna(how="all")
    )
    ring_summary["平均距中心公里"] = ring_summary["平均距中心公里"].round(1)
    ring_summary["换乘站"] = ring_summary["换乘站"].astype(int)
    with st.expander("附：按圈层的站点分布（展开查看）", expanded=False):
        st.caption(center_note + "。远郊若同时站间距偏大，通勤对地铁的依赖会更依赖接驳。")
        st.dataframe(ring_summary, use_container_width=True)

    hub = points[points["is_transfer"] == 1].sort_values(
        ["line_count", "stop_name"], ascending=[False, True]
    )
    st.markdown("### 换乘衔接强度（换乘压力的结构代理）")
    st.caption(
        "衔接线路越多，高峰时段在站厅与换乘通道汇合的人流越集中。此表只统计线网结构、没有进站量，"
        "是换乘压力的代理指标，不等于实测拥挤度。"
    )
    st.dataframe(
        hub[["stop_name", "line_count", "ring", "distance_km"]].head(12).rename(
            columns={
                "stop_name": "换乘站",
                "line_count": "衔接线路数",
                "ring": "圈层",
                "distance_km": "距参照点（公里）",
            }
        ),
        use_container_width=True,
        hide_index=True,
    )
    if len(hub) > 12:
        st.caption(f"按衔接线路数只列前 12 座（共 {len(hub)} 座），完整清单见 data/stops.csv。")

    # ---------- 官方线路口径对照 ----------
    if line_meta is not None and not line_meta.empty:
        with st.expander("附：官方口径对照与线网扩张时间轴（数据校验）", expanded=False):
            meta = line_meta.copy()
            meta["route_short_name"] = meta["route_short_name"].astype(str)
            meta["open_year"] = pd.to_numeric(meta["open_year"], errors="coerce")
            meta["official_length_km"] = pd.to_numeric(meta["official_length_km"], errors="coerce")
            meta["stations_official"] = pd.to_numeric(meta["stations_official"], errors="coerce")
            meta_selected = meta[meta["route_short_name"].isin(selected_lines)].copy()
            station_counts = counts.to_dict()
            comparison_rows = []
            for row in meta_selected.itertuples(index=False):
                name = row.route_short_name
                official_km = float(row.official_length_km) if pd.notna(row.official_length_km) else None
                incl_km = float(
                    owners.loc[owners["line_names"].map(lambda names: name in names), "distance_m"].sum()
                ) / 1000
                own_km = float(
                    owners.loc[owners["line_names"].map(lambda names: names == {name}), "distance_m"].sum()
                ) / 1000
                comparison_rows.append(
                    {
                        "线路": name,
                        "开通年": int(row.open_year) if pd.notna(row.open_year) else None,
                        "官方里程（公里）": round(official_km, 2) if official_km is not None else None,
                        "官方车站数": int(row.stations_official) if pd.notna(row.stations_official) else None,
                        "本项目含共线弦长（公里）": round(incl_km, 1),
                        "本项目自身弦长（公里）": round(own_km, 1),
                        "弦长较官方（%）": round((incl_km - official_km) / official_km * 100, 1)
                        if official_km
                        else None,
                        "本项目已开通站数": station_counts.get(name),
                    }
                )
            comparison = pd.DataFrame(comparison_rows)
            missing_meta = [name for name in selected_lines if name not in set(meta["route_short_name"])]
            st.markdown("**官方口径对照**")
            if not comparison.empty:
                revenue_km = float(owners.loc[
                    owners["line_names"].map(lambda names: bool(names & set(meta["route_short_name"]))),
                    "distance_m",
                ].sum()) / 1000
                official_total = float(meta["official_length_km"].sum())
                pct_overall = (revenue_km - official_total) / official_total * 100 if official_total else 0.0
                valid_pct = comparison["弦长较官方（%）"].dropna()
                chart_data = comparison.dropna(subset=["弦长较官方（%）"]).set_index("线路")[
                    ["弦长较官方（%）"]
                ]
                st.bar_chart(chart_data)
                meta_note = (
                    f"官网首页共列出 {len(meta)} 条线路，"
                    + ("其中 " + "、".join(missing_meta) + " 未列入官网列表，未参与对照；" if missing_meta else "")
                    + "官方里程为官网公布的运营里程，本项目弦长为站间球面直线距离之和，本身会低于轨道里程。"
                )
                official_caption = (
                    meta_note
                    + f"官网 {len(meta)} 条线里程合计 {official_total:.2f} 公里，对应物理区间弦长合计 "
                    f"{revenue_km:.1f} 公里（低 {abs(pct_overall):.1f}%）；"
                )
                if not valid_pct.empty:
                    official_caption += (
                        f"单线弦长较官方低 {abs(valid_pct).min():.1f}%–{abs(valid_pct).max():.1f}%。"
                    )
                st.caption(official_caption)
                st.dataframe(comparison, use_container_width=True, hide_index=True)
                st.caption(
                    "19 号线官方 100.59 公里含与 18 号线共线约 35.3 公里，「含共线弦长」也计入这段，"
                    "「自身弦长」只算 19 号线独占区段；18 号线官方 66.83 公里对应含共线弦长 63.8 公里。"
                    "官方车站数（如 30 号线 24 座、27 号线 23 座、18 号线 13 座）高于本项目已开通站数（22、22、12 座），"
                    "差额来自暂缓开通和预留车站，不是漏爬。"
                )

            # ---------- 线网扩张时间轴 ----------
            timeline = (
                meta.dropna(subset=["open_year"])
                .assign(开通年=lambda frame: frame["open_year"].astype(int))
                .groupby("开通年")["route_short_name"]
                .agg(开通线路数="count", 线路=lambda series: "、".join(sorted(map(str, series))))
                .reset_index()
            )
            st.markdown("**线网扩张时间轴**")
            if not timeline.empty:
                st.bar_chart(timeline.set_index("开通年")["开通线路数"])
                peak = timeline.loc[timeline["开通线路数"].idxmax()]
                last = timeline.iloc[-1]
                st.caption(
                    "按官网首页列出的开通年份统计，S3(资阳)线未列入官网列表，未计入。"
                    f"{int(peak['开通年'])} 年集中开通 {int(peak['开通线路数'])} 条（{peak['线路']}）；"
                    f"最近一年 {int(last['开通年'])} 年开通 {int(last['开通线路数'])} 条（{last['线路']}）。"
                    "线网从中心城区向近郊、市域延伸，新线站间距普遍大于核心区。"
                )
                st.dataframe(timeline, use_container_width=True, hide_index=True)

    # ---------- 官方每日客流 ----------
    if daily is not None and not daily.empty:
        flow = daily.copy()
        flow["date"] = flow["date"].astype(str)
        for column in ["metro_ridership_wan", "suburban_rail_wan", "tram_wan", "network_total_wan"]:
            flow[column] = (
                pd.to_numeric(flow[column], errors="coerce") if column in flow.columns else float("nan")
            )
        flow["parts_sum_wan"] = flow[
            ["metro_ridership_wan", "suburban_rail_wan", "tram_wan"]
        ].sum(axis=1, min_count=1)
        flow["network_total_filled_wan"] = flow["network_total_wan"].combine_first(flow["parts_sum_wan"])
        flow = flow.sort_values("date").reset_index(drop=True)
        latest = flow.iloc[-1]
        latest_date = str(latest["date"])

        st.markdown("### 官方每日客流")
        total_series = flow["network_total_filled_wan"]
        is_weekend = flow["weekday"].isin(["周六", "周日"])
        sample_avg = total_series.mean()
        weekday_avg = total_series[~is_weekend].mean()
        weekend_avg = total_series[is_weekend].mean()
        c1, c2, c3, c4 = st.columns(4)
        c1.metric(
            "最新一日线网合计",
            f"{latest['network_total_filled_wan']:.2f} 万"
            if pd.notna(latest["network_total_filled_wan"])
            else "—",
        )
        c2.metric("样本日均线网客流", f"{sample_avg:.2f} 万" if pd.notna(sample_avg) else "—")
        c3.metric("工作日日均", f"{weekday_avg:.2f} 万" if pd.notna(weekday_avg) else "—")
        c4.metric("周末日均", f"{weekend_avg:.2f} 万" if pd.notna(weekend_avg) else "—")

        flow_chart = flow[
            ["date", "metro_ridership_wan", "network_total_filled_wan"]
        ].melt(
            id_vars="date",
            var_name="口径",
            value_name="客运量（万）",
        ).dropna(subset=["客运量（万）"])
        flow_chart["口径"] = flow_chart["口径"].map(
            {
                "metro_ridership_wan": "地铁客运量",
                "network_total_filled_wan": "线网合计（含市域铁路、有轨电车）",
            }
        )
        flow_chart["date"] = flow_chart["date"].astype(str)
        flow_order = flow["date"].astype(str).tolist()
        st.altair_chart(
            alt.Chart(flow_chart)
            .mark_bar()
            .encode(
                x=alt.X("date:N", sort=flow_order, title="日期", axis=alt.Axis(labelAngle=0)),
                xOffset=alt.XOffset(
                    "口径:N", sort=["地铁客运量", "线网合计（含市域铁路、有轨电车）"]
                ),
                y=alt.Y("客运量（万）:Q", title="客运量（万）"),
                color=alt.Color(
                    "口径:N",
                    title="",
                    scale=alt.Scale(
                        domain=["地铁客运量", "线网合计（含市域铁路、有轨电车）"],
                        range=["#9ecae1", "#08519c"],
                    ),
                    legend=alt.Legend(orient="bottom"),
                ),
                tooltip=["date:N", "口径:N", alt.Tooltip("客运量（万）:Q", format=".2f")],
            )
            .properties(height=300),
            use_container_width=True,
        )
        latest_parts = (
            pd.notna(latest["metro_ridership_wan"])
            and pd.notna(latest["suburban_rail_wan"])
            and pd.notna(latest["tram_wan"])
        )
        if latest_parts:
            parts_text = (
                f"以最新一天 {latest_date} 为例：线网合计 {latest['network_total_filled_wan']:.2f} 万"
                f" = 地铁 {latest['metro_ridership_wan']:.2f} 万"
                f" + 市域（郊）铁路 {latest['suburban_rail_wan']:.2f} 万"
                f" + 有轨电车 {latest['tram_wan']:.2f} 万。"
            )
            if pd.notna(latest["network_total_wan"]):
                parts_text += (
                    f"其中官网当日「每日客流」为 {latest['network_total_wan']:.2f} 万，"
                    "与微博分项合计一致，两个官方来源可以互相校验。"
                )
        else:
            parts_text = ""
        st.caption(
            parts_text
            + "数据来自成都轨道集团官网首页「每日客流」和官方微博 @成都地铁 / @成都地铁运营 的昨日客流，"
            "由 demand_spider.py 抓取；脚本每运行一次按日期合并，会逐日累积。"
            f"当前共 {len(flow)} 天（{flow['date'].min()} 至 {flow['date'].max()}），"
            "两个官方镜像页当前只展示最近若干条帖文、没有翻页接口，脚本无法回溯更早的逐日值，"
            "因此上方的日均只是这几天样本的平均，不代表全年。"
        )
        display_flow = flow[
            [
                "date",
                "weekday",
                "metro_ridership_wan",
                "suburban_rail_wan",
                "tram_wan",
                "network_total_filled_wan",
                "source",
            ]
        ].rename(
            columns={
                "date": "日期",
                "weekday": "星期",
                "metro_ridership_wan": "地铁客运量（万）",
                "suburban_rail_wan": "市域铁路客运量（万）",
                "tram_wan": "有轨电车客运量（万）",
                "network_total_filled_wan": "线网合计（万）",
                "source": "来源",
            }
        )
        for column in ["地铁客运量（万）", "市域铁路客运量（万）", "有轨电车客运量（万）", "线网合计（万）"]:
            display_flow[column] = pd.to_numeric(display_flow[column], errors="coerce").round(2)
        st.dataframe(display_flow, use_container_width=True, hide_index=True)

        if reference is not None and not reference.empty:
            with st.expander(f"附：官方公开的平均客流参考（{len(reference)} 条，展开查看）", expanded=False):
                st.caption("官方公开的全年、暑运、国庆日均与单日峰值，用于替代无法回溯的历史逐日数据。")
                ref_show = reference[
                    ["indicator", "value_text", "unit", "period", "scope", "source_title", "source_url"]
                ].rename(
                    columns={
                        "indicator": "指标",
                        "value_text": "数值",
                        "unit": "单位",
                        "period": "统计期",
                        "scope": "范围",
                        "source_title": "来源",
                        "source_url": "来源链接",
                    }
                )
                st.dataframe(ref_show, use_container_width=True, hide_index=True, height=260)
                st.caption(
                    "以上数字由 demand_spider.py 从成都轨道集团官网文章、四川省国资委转载的四川日报报道、"
                    "官方微博历史帖正文中解析，每条都带来源链接；统计期口径不同（全年 / 暑运 / 国庆 / 单日峰值），"
                    "只作量级对照，不与上方样本日均直接合并计算。"
                )

    # ---------- 分线客流与负荷（需求侧，第三方整理） ----------
    if monthly is not None and not monthly.empty:
        md = monthly.copy()
        md["route_short_name"] = md["route_short_name"].astype(str)
        md["month"] = md["month"].astype(str)
        md["avg_ridership_wan"] = pd.to_numeric(md["avg_ridership_wan"], errors="coerce")
        md["network_total_wan"] = pd.to_numeric(md["network_total_wan"], errors="coerce")
        md = md.dropna(subset=["avg_ridership_wan"])
        if not md.empty:
            months = sorted(md["month"].unique())
            span_text = f"{months[0]} 至 {months[-1]} 共 {len(months)} 个月"
            st.markdown("### 分线客流与负荷（需求侧补充）")
            st.caption(
                "官方只公开线网每日总量、不公开分线客流。这里用第三方整理的《成都轨道交通客流月报》补需求侧："
                f"{span_text}，每条线的月日均客流。来源是微信公众号「轨行川渝Metro Basin」对官方逐日分线数据的整理，"
                "**不是官方接口**；2024 年线网只有 13 条线，13、27、30 号线当时尚未开通。"
            )

            month_check = md.groupby("month").agg(
                分线合计=("avg_ridership_wan", "sum"), 月报线网日均=("network_total_wan", "first")
            )
            valid_check = month_check.dropna()
            max_dev = (
                float(((valid_check["分线合计"] - valid_check["月报线网日均"]).abs()
                       / valid_check["月报线网日均"]).max() * 100)
                if not valid_check.empty
                else float("nan")
            )

            line_stats = (
                md.groupby("route_short_name")["avg_ridership_wan"]
                .agg(均值="mean", 最低月="min", 最高月="max")
                .reset_index()
                .sort_values("均值", ascending=False)
                .reset_index(drop=True)
            )
            line_stats["分担率（%）"] = line_stats["均值"] / line_stats["均值"].sum() * 100

            # 自身区间平均站间距（与上方「各线路平均站间距」口径一致），用于和客流强度对照。
            spacing_map = {}
            for route_name in line_stats["route_short_name"]:
                own_dist = owners.loc[owners["line_names"].map(lambda names: names == {route_name}), "distance_m"]
                spacing_map[route_name] = round(float(own_dist.mean()) / 1000, 2) if len(own_dist) else float("nan")
            line_stats["平均站间距（公里）"] = line_stats["route_short_name"].map(spacing_map)

            length_map = {}
            if line_meta is not None and not line_meta.empty:
                length_map = dict(
                    zip(
                        line_meta["route_short_name"].astype(str),
                        pd.to_numeric(line_meta["official_length_km"], errors="coerce"),
                    )
                )
            line_stats["官方里程（公里）"] = line_stats["route_short_name"].map(length_map)
            line_stats["客流强度（万人次/公里·日）"] = (
                line_stats["均值"] / line_stats["官方里程（公里）"]
            )

            top_line = line_stats.iloc[0]
            long_lines = line_stats[line_stats["平均站间距（公里）"] >= 2.0]
            k1, k2, k3, k4 = st.columns(4)
            k1.metric("4 个月分线合计均值", f"{line_stats['均值'].sum():.1f} 万")
            k2.metric(
                "客流最高线路",
                f"{top_line['route_short_name']} {top_line['均值']:.1f} 万",
                f"分担率 {top_line['分担率（%）']:.1f}%",
            )
            if line_stats["客流强度（万人次/公里·日）"].notna().any():
                top_int = line_stats.loc[line_stats["客流强度（万人次/公里·日）"].idxmax()]
                k3.metric(
                    "客流强度最高",
                    f"{top_int['route_short_name']} {top_int['客流强度（万人次/公里·日）']:.2f}",
                    "万人次/公里·日",
                )
            else:
                k3.metric("客流强度最高", "—")
            k4.metric(
                "站距 ≥2 公里线路分担率",
                f"{long_lines['分担率（%）'].sum():.1f}%",
                f"{len(long_lines)} 条线",
                delta_color="off",
            )

            bar_df = line_stats.rename(
                columns={"route_short_name": "线路", "均值": "日均客流（万）"}
            )
            order = bar_df["线路"].tolist()
            bars = (
                alt.Chart(bar_df)
                .mark_bar(color="#2b8cbe")
                .encode(
                    x=alt.X("线路:N", sort=order, title=None, axis=alt.Axis(labelAngle=-60)),
                    y=alt.Y("日均客流（万）:Q", title="月日均客流（万人次）"),
                    tooltip=[
                        alt.Tooltip("线路:N"),
                        alt.Tooltip("日均客流（万）:Q", format=".2f"),
                        alt.Tooltip("最低月:Q", title="最低月（万）", format=".2f"),
                        alt.Tooltip("最高月:Q", title="最高月（万）", format=".2f"),
                        alt.Tooltip("分担率（%）:Q", format=".1f"),
                    ],
                )
            )
            ranges = (
                alt.Chart(bar_df)
                .mark_rule(color="#111827", size=1.5)
                .encode(
                    x=alt.X("线路:N", sort=order),
                    y=alt.Y("最低月:Q"),
                    y2="最高月:Q",
                )
            )
            left_m, right_m = st.columns(2)
            with left_m:
                st.markdown("##### 各线路月日均客流（2024 年 1–4 月）")
                st.altair_chart((bars + ranges).properties(height=320), use_container_width=True)
                st.caption("柱为 4 个月均值，黑色竖线为月最低–最高区间。")

            scatter_df = line_stats.dropna(
                subset=["平均站间距（公里）", "客流强度（万人次/公里·日）"]
            ).copy()
            rho_text = ""
            if len(scatter_df) >= 3:
                ranked = scatter_df[["平均站间距（公里）", "客流强度（万人次/公里·日）"]].rank()
                rho = ranked.iloc[:, 0].corr(ranked.iloc[:, 1])
                rho_text = f"两者的秩相关系数 ρ = {rho:.2f}（{len(scatter_df)} 条线）。"
            if not scatter_df.empty:
                # 1/2/7 号线三个点挨得很近，手动错开文字标签（数据坐标），避免叠在一起。
                offsets = {
                    "1号线": (-0.10, 0.09),
                    "7号线": (-0.14, -0.08),
                    "2号线": (0.13, 0.01),
                    "3号线": (-0.02, 0.08),
                    "4号线": (0.13, -0.02),
                    "5号线": (-0.10, 0.02),
                    "6号线": (0.10, 0.01),
                    "8号线": (-0.07, 0.07),
                    "9号线": (0.0, 0.07),
                    "10号线": (0.12, 0.01),
                    "17号线": (0.12, 0.0),
                    "18号线": (0.0, 0.06),
                    "19号线": (0.0, 0.07),
                }
                scatter_df["label_x"] = scatter_df["平均站间距（公里）"] + scatter_df["route_short_name"].map(
                    lambda name: offsets.get(name, (0, 0))[0]
                )
                scatter_df["label_y"] = scatter_df["客流强度（万人次/公里·日）"] + scatter_df["route_short_name"].map(
                    lambda name: offsets.get(name, (0, 0))[1]
                )
                scatter_df["label"] = scatter_df["route_short_name"]
                scatter_x = alt.X("平均站间距（公里）:Q", title="平均站间距（公里，自身区间）")
                scatter_y = alt.Y("客流强度（万人次/公里·日）:Q", title="客流强度（万人次/公里·日）")
                circles = (
                    alt.Chart(scatter_df)
                    .mark_circle(size=130, color="#d95f0e", opacity=0.85)
                    .encode(
                        x=scatter_x,
                        y=scatter_y,
                        tooltip=[
                            alt.Tooltip("route_short_name:N", title="线路"),
                            alt.Tooltip("均值:Q", title="日均客流（万）", format=".2f"),
                            alt.Tooltip("平均站间距（公里）:Q", format=".2f"),
                            alt.Tooltip("客流强度（万人次/公里·日）:Q", format=".2f"),
                        ],
                    )
                )
                labels = (
                    alt.Chart(scatter_df)
                    .mark_text(fontSize=11)
                    .encode(
                        x=alt.X("label_x:Q", title="平均站间距（公里，自身区间）"),
                        y=alt.Y("label_y:Q", title="客流强度（万人次/公里·日）"),
                        text="label:N",
                    )
                )
                scatter_chart = (circles + labels).resolve_scale(x="shared", y="shared")
                with right_m:
                    st.markdown("##### 站间距越大，单位里程客流越低")
                    st.altair_chart(scatter_chart.properties(height=320), use_container_width=True)
                    st.caption(
                        rho_text
                        + "客流强度 = 月日均客流 ÷ 官网当前运营里程（2026 年口径）。2025 年起 8、10、17 号线延伸段与 27 号线投运，"
                        "2024 年的强度会被略微低估；它衡量的是单位里程的客流负荷，不是列车拥挤度。"
                    )

            top4_share = line_stats.head(4)["分担率（%）"].sum()
            top4 = line_stats.head(4)
            top4_names = "、".join(top4["route_short_name"])
            top4_spacing = top4["平均站间距（公里）"].dropna()
            top4_spacing_text = (
                f"{top4_spacing.min():.2f}–{top4_spacing.max():.2f} 公里" if len(top4_spacing) else "较短"
            )
            long_text = "、".join(long_lines["route_short_name"]) if not long_lines.empty else "无"
            st.markdown(
                f"- **需求高度集中**：{top4_names} 四条线合计承担 {top4_share:.1f}% 的分线客流，"
                f"它们的平均站间距为 {top4_spacing_text}，客流强度也排在前面。\n"
                f"- **站距大不等于压力大**：站距 ≥2 公里的 {long_text} 合计只分担 "
                f"{long_lines['分担率（%）'].sum():.1f}% 的客流，强度倒数。站间距是快线的设计特征，"
                "把它当作“通勤压力最大”会把方向说反；需求侧看，负荷最重的是站距最短的老城骨干线。\n"
                "- **仍然缺什么**：月报没有分时断面、进站量和满载率，无法回答“早高峰哪一段最挤”；"
                "第三方整理也不等于官方发布，只用于线间相对比较。"
            )
            if pd.notna(max_dev):
                st.caption(
                    f"校验：{len(months)} 个月的分线数值加总与月报给出的线网日均最大偏差 {max_dev:.2f}%，月报内部自洽；"
                    "该月报“日均客流”不含蓉 2 号线有轨电车。"
                )

            table = line_stats.rename(
                columns={
                    "route_short_name": "线路",
                    "均值": "2024 年 1–4 月日均客流（万）",
                    "最低月": "月最低（万）",
                    "最高月": "月最高（万）",
                }
            )
            for column in table.columns:
                if table[column].dtype.kind in "fc":
                    table[column] = table[column].round(2)
            st.dataframe(table, use_container_width=True, hide_index=True)
            st.caption("本模块按全量 13 条线计算，不受侧边栏线路筛选影响；分线数据来自 `data/line_ridership_monthly.csv`。")

    # ---------- A→B 通勤压力指数（衡量指标） ----------
    if (
        monthly is not None
        and not monthly.empty
        and line_meta is not None
        and not line_meta.empty
    ):
        st.markdown("### A→B 通勤压力指数（怎么判断这一趟挤不挤）")
        st.caption(
            "回答“从 A 到 B 这一趟挤不挤、折腾不折腾”。先按总时间最短（乘车 35 公里/小时、每次换乘 6 分钟）"
            "确定路径，再给三项打分：车上负荷 60%、换乘负担 25%、绕行 15%，合成 0–100 的压力指数。"
            "这是基于线级月客流的相对指标，不是官方满载率，也不能反映分时拥挤。基于全量线网，不受侧边栏筛选影响。"
        )
        station_options = sorted(stops["stop_name"].astype(str).unique().tolist())
        default_origin = "犀浦" if "犀浦" in station_options else station_options[0]
        default_destination = "金融城" if "金融城" in station_options else station_options[-1]
        pick_a, pick_b = st.columns(2)
        origin = pick_a.selectbox(
            "起点 A",
            options=station_options,
            index=station_options.index(default_origin),
            key="pressure_origin",
        )
        destination = pick_b.selectbox(
            "终点 B",
            options=station_options,
            index=station_options.index(default_destination),
            key="pressure_destination",
        )
        st.caption(
            "可以试试：犀浦 → 金融城（1 次换乘）、龙泉驿 → 金融城（2 次换乘）、"
            "双流机场2航站楼 → 天府广场（以低负荷线路为主），对比指数差异。"
        )

        intensity_map, fallback_intensity, max_intensity = line_load_intensities(monthly, line_meta)
        if origin == destination:
            st.info("起点和终点相同，换一个终点站再看。")
        else:
            route = shortest_transit_route(stops, segments, origin, destination)
            if route is None:
                st.warning("这两个站之间没有找到连通的线路。")
            else:
                thresholds = pressure_score_thresholds(
                    stops, segments, intensity_map, fallback_intensity, max_intensity
                )
                pressure = commute_pressure_index(
                    route, intensity_map, fallback_intensity, max_intensity, thresholds
                )
                m1, m2, m3, m4 = st.columns(4)
                m1.metric(
                    f"通勤压力指数 · {pressure['level']}", f"{pressure['score']:.0f} / 100"
                )
                m2.metric("车上负荷分（0–100）", f"{pressure['load_score']:.0f}")
                m3.metric("换乘次数", f"{route['transfer_count']} 次")
                m4.metric("绕行系数（实乘 ÷ 直线）", f"{pressure['detour_ratio']:.2f}×")
                st.caption(
                    f"口径：线路客流强度按乘距加权 {pressure['path_intensity']:.2f} 万人次/公里·日；"
                    f"换乘负担分 {pressure['transfer_score']:.0f}；"
                    f"实乘 {route['total_km']:.1f} 公里、直线 {route['straight_km']:.1f} 公里；"
                    f"预计 {route['total_min']:.0f} 分钟（含换乘）。"
                )

                score_df = pd.DataFrame(
                    {
                        "维度": ["车上负荷（60%）", "换乘负担（25%）", "绕行（15%）"],
                        "得分": [
                            pressure["load_score"],
                            pressure["transfer_score"],
                            pressure["detour_score"],
                        ],
                    }
                )
                score_chart = (
                    alt.Chart(score_df)
                    .mark_bar()
                    .encode(
                        y=alt.Y("维度:N", sort=None, title=None),
                        x=alt.X(
                            "得分:Q",
                            title="得分（0–100）",
                            scale=alt.Scale(domain=[0, 100]),
                        ),
                        color=alt.Color(
                            "维度:N",
                            legend=None,
                            scale=alt.Scale(
                                domain=["车上负荷（60%）", "换乘负担（25%）", "绕行（15%）"],
                                range=["#d95f0e", "#2b8cbe", "#5f9e6e"],
                            ),
                        ),
                        tooltip=["维度:N", alt.Tooltip("得分:Q", format=".1f")],
                    )
                    .properties(height=140)
                )
                st.altair_chart(score_chart, use_container_width=True)

                legs_text = " → ".join(
                    f"{leg['line']}（{leg['from']} → {leg['to']}，{leg['km']:.1f} 公里）"
                    for leg in route["legs"]
                )
                transfer_text = "；".join(
                    f"在 {event['station']} 换乘：{event['from']} → {event['to']}"
                    for event in route["transfers"]
                )
                st.markdown(
                    f"**路径**：{legs_text}。全程 {route['total_km']:.1f} 公里，约 {route['total_min']:.0f} 分钟"
                    + (f"；{transfer_text}。" if transfer_text else "，全程不用换乘。")
                )

                leg_rows = []
                for leg in route["legs"]:
                    measured = intensity_map.get(leg["line"])
                    leg_rows.append(
                        {
                            "线路": leg["line"],
                            "上车站": leg["from"],
                            "下车站": leg["to"],
                            "乘距（公里）": round(leg["km"], 1),
                            "线路客流强度": round(
                                measured if measured is not None else fallback_intensity, 2
                            ),
                            "备注": "" if measured is not None else "无 2024 分线数据，按中位数暂代",
                        }
                    )
                st.dataframe(
                    pd.DataFrame(leg_rows), use_container_width=True, hide_index=True
                )
                st.caption(
                    "线路客流强度 = 2024 年 1–4 月月日均客流 ÷ 官方线路里程（万人次/公里·日）；"
                    "路径的车上负荷按各段乘距加权。"
                )

                if pressure["missing_lines"]:
                    st.warning(
                        f"路径经过 {'、'.join(pressure['missing_lines'])}：这些线路没有 2024 年 1–4 月的分线客流"
                        f"（当时尚未开通或未纳入月报），车上负荷按有数据线路的中位数 {fallback_intensity:.2f} 暂代，"
                        "指数只作示意。"
                    )

                with st.expander("这个指数怎么算、能说到哪一步"):
                    st.markdown(
                        f"- **路径选择**：把“站点 + 所在线路”当作状态，乘车按 {RIDE_SPEED_KMH:.0f} 公里/小时计时，"
                        f"换一次线加 {TRANSFER_PENALTY_MIN:.0f} 分钟，取总时间最短的路径。\n"
                        f"- **车上负荷分（0–100）**：路径各段线路客流强度按乘距加权，再除以全网最高线路强度"
                        f"（1 号线 {max_intensity:.2f} 万人次/公里·日）。100 表示全程都坐 1 号线这种最忙的线。\n"
                        "- **换乘负担分（0–100）**：0 次 0 分、1 次 40 分、2 次 70 分、3 次及以上 100 分。\n"
                        "- **绕行分（0–100）**：实乘距离 ÷ 起终点直线距离；1.1 倍以内 0 分，2.0 倍及以上 100 分。\n"
                        f"- **合成**：{PRESSURE_WEIGHTS['load']:.0%} 车上负荷 + {PRESSURE_WEIGHTS['transfer']:.0%} 换乘负担 "
                        f"+ {PRESSURE_WEIGHTS['detour']:.0%} 绕行。\n"
                        f"- **分级**：不用固定分数。把全量 {thresholds['n_pairs']:,} 个有向站对的指数排一遍，"
                        f"低于第 40 百分位（{thresholds['p40']:.1f}）为低、40–70 百分位（{thresholds['p70']:.1f}）为中等、"
                        f"70–90 百分位（{thresholds['p90']:.1f}）为较高、前 10% 为高；阈值由数据算出、可复算。\n"
                        "- **依据**：三个维度对应 GB/T 38374—2019 的客运强度、换乘系数与平均运距；"
                        "权重合成参照 JT/T 1469—2023 由评估目的确定权重的做法，并做过权重扰动与单指标基线对照。\n"
                        "- **边界**：分线客流是第三方月报的 2024 年线级月均、不是分时断面，所以这个指数能比较"
                        "“哪条路径相对更挤、更折腾”，不能回答“今天早高峰 8 点这一班挤不挤”；"
                        "权重与换乘、绕行的分段是自定义规则，不是官方标准。"
                    )

    # ---------- 第三方整理数据：降级、不进入主图 ----------
    for candidate in ["line_ridership_supplement.csv", "ridership.csv"]:
        third_party_path = DATA_DIR / candidate
        if third_party_path.exists():
            with st.expander("第三方整理数据（非官方爬取，仅参考）"):
                st.caption(
                    "分线每日客流官方没有公开接口，下表来自第三方整理，不是 spider.py / demand_spider.py 抓取，"
                    "主页面图表与结论不使用它。"
                )
                try:
                    st.dataframe(pd.read_csv(third_party_path, encoding="utf-8-sig"), use_container_width=True)
                except (OSError, pd.errors.ParserError, UnicodeError) as exc:
                    st.warning(f"读取 {candidate} 失败：{exc}")
            break

    # ---------- 换乘次数可达性 ----------
    st.markdown("### 换乘次数可达性")
    st.caption(
        "把站点和线路看成二部图：同一条线内移动记 0 次，换到另一条线记 1 次，用 0-1 BFS 算最少换乘次数。"
        f"计算基于全量线网 {len(lines_of_all)} 座站点，不受侧边栏线路筛选影响。"
    )
    hub_choices = [name for name in ["天府广场", "金融城", "火车南站"] if name in lines_of_all]
    if hub_choices:
        hub_choice = st.selectbox("参照站", options=hub_choices, index=0)
        reach = min_transfers(lines_of_all, stations_by_line_all, hub_choice)
        reach_series = pd.Series(reach, name="最少换乘次数")
        buckets = reach_series.map(
            lambda value: "0 次（同线直达）" if value == 0 else ("1 次换乘" if value == 1 else "≥2 次换乘")
        )
        distribution = (
            buckets.value_counts()
            .reindex(["0 次（同线直达）", "1 次换乘", "≥2 次换乘"])
            .fillna(0)
            .astype(int)
            .rename("站点数")
        )
        m1, m2, m3 = st.columns(3)
        m1.metric("0 次（同线直达）", f"{int(distribution.iloc[0])} 座")
        m2.metric("1 次换乘", f"{int(distribution.iloc[1])} 座")
        m3.metric("≥2 次换乘", f"{int(distribution.iloc[2])} 座")
        st.bar_chart(distribution, height=220)
        far_names = sorted(
            [name for name, value in reach.items() if value >= 2],
            key=lambda name: (-reach[name], name),
        )
        line_lookup = {
            str(row.stop_name): str(row.line_names).replace("|", " / ")
            for row in stops.itertuples(index=False)
        }
        far_df = pd.DataFrame(
            {
                "站名": far_names,
                "最少换乘次数": [reach[name] for name in far_names],
                "所在线路": [line_lookup.get(name, "") for name in far_names],
            }
        )
        st.caption(
            f"到{hub_choice}需要 2 次及以上换乘的站点共 {len(far_df)} 座"
            + "（地图上悬停站点可看到「到天府广场换乘次数」）。"
            + (
                f"，约占全量站点的 {len(far_df) / len(lines_of_all) * 100:.0f}%。"
                if lines_of_all
                else "。"
            )
            + "这些站点大多位于外围线路的末段，通勤到核心区需要多次换线，是站间距之外的另一类通勤压力。"
        )
        if far_df.empty:
            st.success(f"到{hub_choice}所有站点最多换乘 1 次。")
        else:
            st.dataframe(far_df, use_container_width=True, hide_index=True, height=320)

    # ---------- 近邻异名站对（换乘断点） ----------
    st.markdown("### 近邻异名站对（换乘断点）")
    pairs = nearby_cross_line_pairs(stops, 900.0)
    st.caption(
        "站名不同、不共享线路名称、直线距离小于 900 米的站对，在按站名判定换乘时抓不到，"
        "属于出闸换乘或步行接驳机会，也是线网衔接断点。"
    )
    if pairs.empty:
        st.info("全量线网中没有符合条件（<900 米、跨线异名）的站对。")
    else:
        examples = "；".join(
            f"{row['站 A']}—{row['站 B']} 约 {row['距离（米）']} 米（{row['A 线路']} ↔ {row['B 线路']}）"
            for _, row in pairs.head(5).iterrows()
        )
        st.caption(f"共 {len(pairs)} 对，最近几对：{examples}。")
        st.dataframe(pairs, use_container_width=True, hide_index=True, height=300)

    with st.expander("指标说明（演示时可展开）"):
        st.markdown(
            """
- **站点**：按站名一行，同名多站坐标取均值。
- **线路**：按线路名称计数，1 号线的两个分支合并为一条线，共 17 条。
- **换乘站**：站名出现在两条及以上线路名称。
- **站间距**：相邻站的球面距离，只计算每个线路的一个行车方向。头部平均站间距再按物理区间去重，同一对车站只计一次。
- **各线路平均站间距**：「自身区间」只统计归属线路只有该线的物理区间；「含共线区间」把与其他线共用的区间也算进来。
- **覆盖缺口**：站间距大于侧边栏阈值的物理区间，共线重复只计一次。阈值可以在课堂上改，方便对比核心区和市域快线。
- **圈层**：以天府广场为参照，分核心、近郊、远郊。这是空间分组，不是行政区。
- **官方口径对照**：官方里程与车站数来自成都轨道集团官网首页线路介绍；本项目弦长为站间球面直线距离之和，会低于轨道里程；官方站数含暂缓/预留站，本项目只含已开通站。
- **官方每日客流**：来自官网首页「每日客流」和官方微博 @成都地铁 / @成都地铁运营 的昨日客流，只含每日总量，不分线路；线网合计 = 地铁 + 市域（郊）铁路 + 有轨电车。镜像页只保留最近若干条帖文，脚本合并两个官方账号后回溯到 2026-12-16，更早的逐日值无法脚本化补齐。
- **平均数据**：样本日均 / 工作日日均 / 周末日均由上方逐日表直接计算；官方公开的全年、暑运、国庆日均与单日峰值来自 `demand_spider.py` 抓取的官网文章和报道（`data/official_reference.csv`），只作量级对照。
- **换乘次数可达性**：站点—线路二部图上的 0-1 BFS，同线 0 次、换线 1 次，基于全量线网。
- **近邻异名站对**：站名不同、不共享线路名称、直线距离 <900 米，可能是出闸换乘或步行接驳点，不是官方换乘站。
- **分线客流与负荷**：来自第三方整理的《成都轨道交通客流月报》（微信公众号「轨行川渝Metro Basin」，2024 年 1–4 月），`thirdparty_ridership.py` 抓取解析，非官方接口；只含 13 条已开通线路，13/27/30 号线当时未开通。客流强度 = 月日均客流 ÷ 官网当前运营里程（2026 年口径），不是列车满载率或拥挤度。
- **数据边界**：线网数据描述车站在哪里、站与站有多远；官方客流只有线网每日总量，分线客流只有 2024 年第三方月报，均不包含分时断面、限流和列车满载率，不能把站间距或客流强度直接读成拥挤程度。
            """
        )


if __name__ == "__main__":
    main()
