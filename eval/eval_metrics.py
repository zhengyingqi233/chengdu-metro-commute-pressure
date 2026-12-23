# -*- coding: utf-8 -*-
"""技术评估复算脚本：全站对指数分布、权重敏感性、分月置信区间、单指标基线对照。

独立于 app.py（不 import streamlit），图算法与口径与 app.py 的
shortest_transit_route / commute_pressure_index 保持一致。
输出 eval/eval_results.json 与 eval/pairs_sample.csv。
"""
from __future__ import annotations

import heapq
import json
import math
import os
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "data"
OUT = Path(__file__).resolve().parent

RIDE_SPEED_KMH = 35.0
TRANSFER_PENALTY_MIN = 6.0
BASE_W = (0.60, 0.25, 0.15)
TRANSFER_SCORE = {0: 0.0, 1: 40.0, 2: 70.0}


def haversine_km(lon1, lat1, lon2, lat2):
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def rankdata(x: np.ndarray) -> np.ndarray:
    order = np.argsort(x, kind="mergesort")
    ranks = np.empty(len(x), dtype=float)
    sorted_x = x[order]
    i = 0
    while i < len(x):
        j = i
        while j + 1 < len(x) and sorted_x[j + 1] == sorted_x[i]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        ranks[order[i : j + 1]] = avg
        i = j + 1
    return ranks


def spearman(a: np.ndarray, b: np.ndarray) -> float:
    ra, rb = rankdata(a), rankdata(b)
    ra = ra - ra.mean()
    rb = rb - rb.mean()
    denom = math.sqrt(float((ra * ra).sum()) * float((rb * rb).sum()))
    return float((ra * rb).sum() / denom) if denom else float("nan")


def load_data():
    stops = pd.read_csv(DATA / "stops.csv", encoding="utf-8-sig")
    segments = pd.read_csv(DATA / "segments.csv", encoding="utf-8-sig")
    monthly = pd.read_csv(DATA / "line_ridership_monthly.csv", encoding="utf-8-sig")
    line_meta = pd.read_csv(DATA / "line_meta.csv", encoding="utf-8-sig")
    daily = pd.read_csv(DATA / "daily_ridership.csv", encoding="utf-8-sig")
    ref = pd.read_csv(DATA / "official_reference.csv", encoding="utf-8-sig")
    return stops, segments, monthly, line_meta, daily, ref


def intensity_from_monthly(monthly, line_meta, month=None):
    data = monthly if month is None else monthly[monthly["month"] == month]
    mean_wan = data.groupby("route_short_name")["avg_ridership_wan"].mean()
    lengths = line_meta.set_index("route_short_name")["official_length_km"].astype(float)
    s = (mean_wan / lengths).dropna()
    imap = {str(k): float(v) for k, v in s.items()}
    return imap, float(s.median()), float(s.max())


def build_network(stops, segments):
    """返回 lines_of, coords, adj。adj: (站, 线) -> [(下一状态, 耗时min, 距离m, 类型)]"""
    lines_of = {}
    coords = {}
    for row in stops.itertuples(index=False):
        names = {x for x in str(row.line_names or "").split("|") if x}
        lines_of[str(row.stop_name)] = names
        coords[str(row.stop_name)] = (float(row.stop_lon), float(row.stop_lat))
    adj = defaultdict(list)
    one = segments[segments["direction_id"].astype(str) == "0"]
    seen = set()
    for row in one.itertuples(index=False):
        a, b = str(row.from_stop), str(row.to_stop)
        line, d = str(row.route_short_name), float(row.distance_m)
        key = (line, a, b)
        if key in seen:
            continue
        seen.add(key)
        adj[(a, line)].append(((b, line), d / 1000.0 / RIDE_SPEED_KMH * 60.0, d, "ride"))
        adj[(b, line)].append(((a, line), d / 1000.0 / RIDE_SPEED_KMH * 60.0, d, "ride"))
    for st, names in lines_of.items():
        for l1 in names:
            for l2 in names:
                if l1 != l2:
                    adj[(st, l1)].append(((st, l2), TRANSFER_PENALTY_MIN, 0.0, "transfer"))
    return lines_of, coords, adj


def run_origin(origin, lines_of, coords, adj, imap, fallback, max_int):
    """一次 Dijkstra 得到该起点到所有站的最优路径属性（按时间）。"""
    dist = {}
    acc_d = {}
    acc_int = {}
    acc_tr = {}
    pq = []
    for line in lines_of[origin]:
        s = (origin, line)
        dist[s] = 0.0
        acc_d[s] = 0.0
        acc_int[s] = 0.0
        acc_tr[s] = 0
        heapq.heappush(pq, (0.0, s))
    while pq:
        cost, state = heapq.heappop(pq)
        if cost > dist.get(state, 1e18) + 1e-9:
            continue
        station, line = state
        d0, i0, t0 = acc_d[state], acc_int[state], acc_tr[state]
        for nxt, w, dm, kind in adj.get(state, []):
            nc = cost + w
            if nc < dist.get(nxt, 1e18) - 1e-12:
                dist[nxt] = nc
                if kind == "ride":
                    acc_d[nxt] = d0 + dm
                    acc_int[nxt] = i0 + dm * imap.get(line, fallback)
                    acc_tr[nxt] = t0
                else:
                    acc_d[nxt] = d0
                    acc_int[nxt] = i0
                    acc_tr[nxt] = t0 + 1
                heapq.heappush(pq, (nc, nxt))
    lon0, lat0 = coords[origin]
    rows = []
    for dest, names in lines_of.items():
        if dest == origin:
            continue
        best_state, best_t = None, 1e18
        for line in names:
            s = (dest, line)
            if dist.get(s, 1e18) < best_t:
                best_t, best_state = dist[s], s
        if best_state is None:
            continue
        dm = acc_d[best_state]
        if dm <= 0:
            continue
        total_km = dm / 1000.0
        lon1, lat1 = coords[dest]
        straight = max(haversine_km(lon0, lat0, lon1, lat1), 0.05)
        path_int = acc_int[best_state] / dm
        load = min(100.0, path_int / max_int * 100.0)
        tr = acc_tr[best_state]
        tscore = TRANSFER_SCORE.get(tr, 100.0)
        detour = max(0.0, min(1.0, (total_km / straight - 1.1) / 0.9)) * 100.0
        rows.append((origin, dest, total_km, straight, tr, load, tscore, detour, best_t))
    return rows


def level_of(score):
    if score < 35:
        return "低"
    if score < 55:
        return "中等"
    if score < 70:
        return "较高"
    return "高"


# 用于置信区间的示例站对与随机站对（用 app 同款路径回溯取分段）
def route_segments(origin, destination, lines_of, adj):
    """回溯路径，返回 (分段列表 [(line, m)], 换乘次数)。与 app 的逻辑一致。"""
    best = {}
    prev = {}
    pq = []
    for line in lines_of[origin]:
        s = (origin, line)
        best[s] = 0.0
        heapq.heappush(pq, (0.0, s))
    end = None
    while pq:
        cost, state = heapq.heappop(pq)
        if cost > best.get(state, 1e18) + 1e-9:
            continue
        station, line = state
        if station == destination:
            end = state
            break
        for nxt, w, dm, kind in adj.get(state, []):
            nc = cost + w
            if nc < best.get(nxt, 1e18) - 1e-12:
                best[nxt] = nc
                prev[nxt] = (state, kind, dm, line if kind == "ride" else line)
                heapq.heappush(pq, (nc, nxt))
    if end is None:
        return None
    states = [end]
    while states[-1] in prev:
        states.append(prev[states[-1]][0])
    states.reverse()
    segs = []
    tr = 0
    for left, right in zip(states[:-1], states[1:]):
        st, kind, dm, _ = prev[right]
        if kind == "transfer":
            tr += 1
        else:
            segs.append((right[1], dm))
    return segs, tr


def main():
    limit = int(os.environ.get("SAMPLE_LIMIT", "0") or 0)
    t0 = time.time()
    stops, segments, monthly, line_meta, daily, ref = load_data()
    imap, median_int, max_int = intensity_from_monthly(monthly, line_meta)
    lines_of, coords, adj = build_network(stops, segments)
    stations = sorted(lines_of)
    if limit:
        stations = stations[:limit]
    res = {}
    res["intensity"] = {
        "map": {k: round(v, 4) for k, v in sorted(imap.items(), key=lambda kv: -kv[1])},
        "median": round(median_int, 4),
        "max": round(max_int, 4),
        "max_line": max(imap, key=imap.get),
        "n_lines_with_data": len(imap),
    }

    # 1) 全站对分布
    all_rows = []
    for i, o in enumerate(stations):
        all_rows.extend(run_origin(o, lines_of, coords, adj, imap, median_int, max_int))
        if limit and i >= limit - 1:
            break
    df = pd.DataFrame(
        all_rows,
        columns=["o", "d", "total_km", "straight_km", "transfers", "load", "tscore", "detour", "time_min"],
    )
    df["score"] = 0.6 * df["load"] + 0.25 * df["tscore"] + 0.15 * df["detour"]
    elapsed = time.time() - t0
    res["all_pairs"] = {
        "n_pairs": int(len(df)),
        "n_origins": len(stations),
        "elapsed_s": round(elapsed, 1),
        "score_mean": round(float(df.score.mean()), 2),
        "score_sd": round(float(df.score.std()), 2),
        "score_quantiles": {str(q): round(float(df.score.quantile(q / 100)), 2) for q in [5, 10, 25, 40, 50, 60, 70, 75, 85, 90, 95, 99]},
        "level_counts": df["score"].map(level_of).value_counts().to_dict(),
        "transfer_counts": {str(k): int(v) for k, v in df["transfers"].value_counts().sort_index().items()},
        "load_mean": round(float(df.load.mean()), 1),
        "load_sd": round(float(df.load.std()), 1),
        "detour_mean": round(float(df.detour.mean()), 1),
        "time_mean": round(float(df.time_min.mean()), 1),
        "share_40_65": round(float(((df.score >= 40) & (df.score <= 65)).mean()), 4),
    }
    # 分位定级（与页面一致：P40 / P70 / P90）
    q40, q70, q90 = [float(df.score.quantile(q)) for q in (0.40, 0.70, 0.90)]
    def level_q(s):
        if s < q40:
            return "低"
        if s < q70:
            return "中等"
        if s < q90:
            return "较高"
        return "高"
    lv_base = df["score"].map(level_of)
    lv_q = df["score"].map(level_q)
    res["quantile_levels"] = {
        "thresholds": {"p40": round(q40, 2), "p70": round(q70, 2), "p90": round(q90, 2)},
        "counts": lv_q.value_counts().to_dict(),
        "agreement_with_fixed": round(float((lv_base == lv_q).mean()), 4),
    }

    # 2) 权重敏感性
    variants = {
        "base_60_25_15": (0.60, 0.25, 0.15),
        "w50_30_20": (0.50, 0.30, 0.20),
        "w70_20_10": (0.70, 0.20, 0.10),
        "w50_35_15": (0.50, 0.35, 0.15),
        "w70_15_15": (0.70, 0.15, 0.15),
        "equal_33_33_33": (1 / 3, 1 / 3, 1 / 3),
    }
    base_scores = df["score"].to_numpy()
    sens = {}
    top_k = max(1, int(len(df) * 0.1))
    base_top = set(np.argsort(-base_scores)[:top_k])
    for name, (a, b, c) in variants.items():
        s = a * df["load"].to_numpy() + b * df["tscore"].to_numpy() + c * df["detour"].to_numpy()
        top = set(np.argsort(-s)[:top_k])
        sens[name] = {
            "weights": [round(a, 3), round(b, 3), round(c, 3)],
            "spearman_vs_base": round(spearman(base_scores, s), 4),
            "top10_overlap": round(len(base_top & top) / top_k, 4),
        }
    # 换乘分值方案敏感性
    alt_tscore = {0: 0.0, 1: 50.0, 2: 100.0}
    df["tscore_alt"] = df["transfers"].map(lambda x: alt_tscore.get(int(x), 100.0))
    s_alt = 0.6 * df.load + 0.25 * df.tscore_alt + 0.15 * df.detour
    sens["transfer_linear_50_100"] = {
        "spearman_vs_base": round(spearman(base_scores, s_alt.to_numpy()), 4),
        "level_change_rate": round(float((s_alt.map(level_of) != lv_base).mean()), 4),
    }
    res["sensitivity"] = sens

    # 3) 单指标基线对照
    baselines = {
        "load_only": df.load.to_numpy(),
        "transfer_only": df.tscore.to_numpy(),
        "detour_only": df.detour.to_numpy(),
        "time_only": df.time_min.to_numpy(),
    }
    bl = {}
    for name, v in baselines.items():
        top = set(np.argsort(-v)[:top_k]) if name != "time_only" else set(np.argsort(v)[:top_k])
        bl[name] = {
            "spearman_vs_index": round(spearman(base_scores, v), 4),
            "top10_overlap": round(len(base_top & top) / top_k, 4),
        }
    res["baselines"] = bl

    # 4) 数据口径与几何统计
    one = segments[segments["direction_id"].astype(str) == "0"].drop_duplicates("pair_key")
    seg_stats = {
        "n_stations": int(len(stops)),
        "n_transfer": int(stops["is_transfer"].sum()),
        "n_lines": int(stops["line_names"].str.split("|").explode().nunique()),
        "n_physical_segments": int(len(one)),
        "mean_spacing_km": round(float(one["distance_m"].mean() / 1000), 3),
        "median_spacing_km": round(float(one["distance_m"].median() / 1000), 3),
        "max_spacing_km": round(float(one["distance_m"].max() / 1000), 3),
        "gaps_2000m": int((one["distance_m"] > 2000).sum()),
        "gaps_3000m": int((one["distance_m"] > 3000).sum()),
        "total_segment_km": round(float(one["distance_m"].sum() / 1000), 1),
    }
    meta_len = line_meta.set_index("route_short_name")["official_length_km"].astype(float)
    seg_stats["official_length_sum_km"] = round(float(meta_len.sum()), 1)
    # 分线平均站距 + 强度
    spacing_by_line = {}
    for line, grp in one.groupby("route_short_name"):
        spacing_by_line[str(line)] = round(float(grp["distance_m"].mean() / 1000), 3)
    pairs = [(imap[l], spacing_by_line[l]) for l in imap if l in spacing_by_line]
    seg_stats["spearman_intensity_spacing"] = round(
        spearman(np.array([p[0] for p in pairs]), np.array([p[1] for p in pairs])), 3
    )
    res["geometry"] = seg_stats

    # 5) 每日客流
    daily = daily.copy()
    wk = {"周三", "周四", "周五", "周一", "周二"}
    daily["is_weekday"] = daily["weekday"].isin(wk)
    daily["total"] = (
        daily[["metro_ridership_wan", "suburban_rail_wan", "tram_wan"]].apply(pd.to_numeric, errors="coerce").sum(axis=1)
    )
    res["daily"] = {
        "n_days": int(len(daily)),
        "dates": [str(x) for x in daily["date"]],
        "weekday_mean": round(float(daily.loc[daily.is_weekday, "total"].mean()), 2),
        "weekend_mean": round(float(daily.loc[~daily.is_weekday, "total"].mean()), 2),
        "overall_mean": round(float(daily["total"].mean()), 2),
        "metro_only_overall": round(float(daily["metro_ridership_wan"].mean()), 2),
        "max_day": daily.loc[daily["total"].idxmax(), ["date", "total"]].to_dict(),
        "min_day": daily.loc[daily["total"].idxmin(), ["date", "total"]].to_dict(),
        "rows": [
            {"date": str(d["date"]), "weekday": str(d["weekday"]), "total": round(float(d["total"]), 2)}
            for _, d in daily.iterrows()
        ],
    }

    # 6) 分线月报核对
    m = monthly.copy()
    chk = []
    for month, grp in m.groupby("month"):
        s = float(grp["avg_ridership_wan"].sum())
        n = float(grp["network_total_wan"].iloc[0])
        chk.append({"month": month, "lines": int(grp["route_short_name"].nunique()), "sum": round(s, 2), "reported": round(n, 2), "diff_pct": round((s - n) / n * 100, 2)})
    res["monthly_check"] = chk

    # 7) 示例站对与置信区间（按 4 个月强度分别算）
    pairs_to_check = [
        ("犀浦", "金融城"),
        ("龙泉驿", "金融城"),
        ("火车北站", "天府广场"),
        ("双流机场2航站楼", "天府广场"),
    ]
    rng = np.random.default_rng(20261223)
    allst = sorted(lines_of)
    for _ in range(16):
        a, b = rng.choice(allst, size=2, replace=False)
        if (str(a), str(b)) not in pairs_to_check:
            pairs_to_check.append((str(a), str(b)))
    months = sorted(m["month"].unique())
    month_imaps = {mo: intensity_from_monthly(monthly, line_meta, mo) for mo in months}
    ex = []
    for a, b in pairs_to_check:
        route = route_segments(a, b, lines_of, adj)
        if route is None:
            continue
        segs, tr = route
        dm = sum(x[1] for x in segs)
        if dm <= 0:
            continue
        lon0, lat0 = coords[a]
        lon1, lat1 = coords[b]
        straight = max(haversine_km(lon0, lat0, lon1, lat1), 0.05)
        total_km = dm / 1000.0
        view = {}
        month_scores = []
        for mo in months:
            mm, _, mx = month_imaps[mo]
            pi = sum(x[1] * mm.get(x[0], median_int) for x in segs) / dm
            load = min(100.0, pi / mx * 100)
            tscore = TRANSFER_SCORE.get(tr, 100.0)
            det = max(0.0, min(1.0, (total_km / straight - 1.1) / 0.9)) * 100
            sc = 0.6 * load + 0.25 * tscore + 0.15 * det
            month_scores.append(sc)
            view[mo] = {"load": round(load, 1), "score": round(sc, 1)}
        # 基准（4 个月平均强度）
        pi = sum(x[1] * imap.get(x[0], median_int) for x in segs) / dm
        load = min(100.0, pi / max_int * 100)
        tscore = TRANSFER_SCORE.get(tr, 100.0)
        det = max(0.0, min(1.0, (total_km / straight - 1.1) / 0.9)) * 100
        sc = 0.6 * load + 0.25 * tscore + 0.15 * det
        ms = np.array(month_scores)
        sd = float(ms.std(ddof=1))
        half = 3.182 * sd / math.sqrt(len(ms))
        ex.append({
            "origin": a, "dest": b, "total_km": round(total_km, 1), "straight_km": round(straight, 1),
            "transfers": tr, "load": round(load, 1), "tscore": tscore, "detour": round(det, 1),
            "score": round(sc, 1),
            "level": ("低" if sc < q40 else "中等" if sc < q70 else "较高" if sc < q90 else "高"),
            "legs": [(l, round(d / 1000, 1)) for l, d in segs][:8],
            "month_scores": [round(x, 1) for x in month_scores],
            "month_sd": round(sd, 2), "ci95_half": round(half, 2),
            "ci_low": round(sc - half, 1), "ci_high": round(sc + half, 1),
        })
    res["examples"] = ex

    res["meta"] = {"generated_at": time.strftime("%Y-%m-%d %H:%M:%S"), "sample_limit": limit}

    # 抽样明细另存，供画图
    df.sample(min(len(df), 4000), random_state=7).to_csv(OUT / "pairs_sample.csv", index=False)
    with open(OUT / "eval_results.json", "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=2)
    print(json.dumps({k: res[k] for k in ["all_pairs", "quantile_levels", "sensitivity", "baselines", "geometry", "daily", "monthly_check"]}, ensure_ascii=False, indent=1))
    print("EXAMPLES")
    for e in ex:
        print(e["origin"], "->", e["dest"], e["score"], e["level"], "CI", e["ci_low"], e["ci_high"], "months", e["month_scores"])


if __name__ == "__main__":
    main()
