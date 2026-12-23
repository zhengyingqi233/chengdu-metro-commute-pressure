# -*- coding: utf-8 -*-
"""三个真实通勤样本的复算与配图（本人/同学返校、母亲早高峰上班）。

数据来自公网页面实测（起点、终点、页面指数）与同一套口径的复算：
- 路径：按总时间最短的 (站点, 线路) 状态 Dijkstra；乘车 35 km/h，换乘 6 分钟；
- 指数：60% 车上负荷 + 25% 换乘负担 + 15% 绕行；
- 分级：全站对 P40/P70/P90 分位切点。
输出：eval/case_samples.csv、eval/case_samples.json、eval/figures/fig7_real_cases.png
"""
from __future__ import annotations

import heapq
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib import font_manager
from matplotlib.patches import FancyBboxPatch

import eval_metrics as em

BASE = Path(__file__).resolve().parents[1]
OUT = Path(__file__).resolve().parent
FIG = OUT / "figures"
FIG.mkdir(parents=True, exist_ok=True)

for name in ["Microsoft YaHei", "SimHei"]:
    try:
        font_manager.findfont(name, fallback_to_default=False)
        plt.rcParams["font.family"] = name
        break
    except Exception:
        continue
plt.rcParams["axes.unicode_minus"] = False
plt.rcParams.update({
    "font.size": 10.2,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.edgecolor": "#666666",
    "axes.labelcolor": "#222222",
    "xtick.color": "#333333",
    "ytick.color": "#333333",
    "figure.dpi": 200,
    "savefig.bbox": "tight",
})

SAMPLES = [
    {"id": "A", "who": "本人", "scenario": "返校上大学", "origin": "踏水桥", "destination": "成都行政学院"},
    {"id": "B", "who": "同学", "scenario": "返校上大学", "origin": "踏水桥", "destination": "万盛"},
    {"id": "C", "who": "母亲", "scenario": "早高峰上班", "origin": "成渝立交", "destination": "南熏大道"},
]

LINE_COLORS = {
    "1号线": "#b23a3a",
    "2号线": "#e07b39",
    "3号线": "#d94f70",
    "4号线": "#3a923a",
    "7号线": "#3b7dd8",
    "17号线": "#8e5bb5",
}
FALLBACK_COLOR = "#7f8c8d"


def route_detail(origin, destination, lines_of, adj):
    """与 app.py 的 shortest_transit_route 同口径，返回分段与换乘事件。"""
    best, prev, pq = {}, {}, []
    for line in lines_of[origin]:
        state = (origin, line)
        best[state] = 0.0
        heapq.heappush(pq, (0.0, state))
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
                prev[nxt] = (state, kind, dm, line)
                heapq.heappush(pq, (nc, nxt))
    if end is None:
        return None
    states = [end]
    while states[-1] in prev:
        states.append(prev[states[-1]][0])
    states.reverse()
    steps = []
    for left, right in zip(states[:-1], states[1:]):
        _, kind, dm, line = prev[right]
        steps.append((left, right, kind, dm, line))
    legs, transfers, cur = [], [], None
    for left, right, kind, dm, line in steps:
        if kind == "transfer":
            if cur:
                legs.append(cur)
                cur = None
            transfers.append({"station": left[0], "from": left[1], "to": right[1]})
        else:
            a, b = left[0], right[0]
            if cur is None or cur["line"] != line:
                if cur:
                    legs.append(cur)
                cur = {"line": line, "from": a, "to": b, "m": dm}
            else:
                cur["to"] = b
                cur["m"] += dm
    if cur:
        legs.append(cur)
    return legs, transfers, best[end]


def level_quantile(score, th):
    if score < th["p40"]:
        return "低"
    if score < th["p70"]:
        return "中等"
    if score < th["p90"]:
        return "较高"
    return "高"


def main():
    stops, segments, monthly, line_meta, _, _ = em.load_data()
    lines_of, coords, adj = em.build_network(stops, segments)
    imap, fallback, max_int = em.intensity_from_monthly(monthly, line_meta)
    res = json.loads((OUT / "eval_results.json").read_text(encoding="utf-8"))
    th = res["quantile_levels"]["thresholds"]

    rows = []
    for s in SAMPLES:
        origin, dest = s["origin"], s["destination"]
        legs, transfers, total_min = route_detail(origin, dest, lines_of, adj)
        total_km = sum(l["m"] for l in legs) / 1000.0
        straight = em.haversine_km(*coords[origin], *coords[dest])
        path_m = sum(l["m"] for l in legs)
        path_int = sum(l["m"] * imap.get(l["line"], fallback) for l in legs) / path_m
        load = min(100.0, path_int / max_int * 100.0)
        tr = len(transfers)
        tscore = em.TRANSFER_SCORE.get(tr, 100.0)
        detour = total_km / straight
        dscore = max(0.0, min(1.0, (detour - 1.1) / 0.9)) * 100.0
        score = 0.60 * load + 0.25 * tscore + 0.15 * dscore
        month_scores = []
        for m in sorted(monthly["month"].unique()):
            im, fb, mx = em.intensity_from_monthly(monthly, line_meta, m)
            pi = sum(l["m"] * im.get(l["line"], fb) for l in legs) / path_m
            ms = 0.60 * min(100.0, pi / mx * 100.0) + 0.25 * tscore + 0.15 * dscore
            month_scores.append(round(float(ms), 1))
        arr = np.array(month_scores)
        half = 3.182 * float(arr.std(ddof=1)) / np.sqrt(len(arr))
        row = {
            **s,
            "legs": [
                {
                    "line": l["line"],
                    "from": l["from"],
                    "to": l["to"],
                    "km": round(l["m"] / 1000.0, 2),
                    "intensity": round(float(imap.get(l["line"], fallback)), 3),
                    "imputed": l["line"] not in imap,
                }
                for l in legs
            ],
            "transfers": transfers,
            "transfer_count": tr,
            "total_km": round(total_km, 2),
            "straight_km": round(straight, 3),
            "detour_ratio": round(detour, 2),
            "total_min": round(float(total_min), 1),
            "path_intensity": round(float(path_int), 3),
            "load_score": round(float(load), 1),
            "transfer_score": float(tscore),
            "detour_score": round(float(dscore), 1),
            "score": round(float(score), 1),
            "level": level_quantile(float(score), th),
            "month_scores": month_scores,
            "ci95_half": round(float(half), 2),
            "ci_low": round(float(arr.mean() - half), 1),
            "ci_high": round(float(arr.mean() + half), 1),
        }
        rows.append(row)

    pd.DataFrame([
        {
            "样本": r["id"], "身份": r["who"], "场景": r["scenario"],
            "起点": r["origin"], "终点": r["destination"],
            "路径": " → ".join(f"{l['line']} {l['km']:.2f} km" for l in r["legs"]),
            "换乘": r["transfer_count"], "实乘km": r["total_km"], "直线km": r["straight_km"],
            "预计分钟": r["total_min"], "车上负荷分": r["load_score"],
            "换乘负担分": r["transfer_score"], "绕行分": r["detour_score"],
            "指数": r["score"], "等级": r["level"],
            "4个月得分": " / ".join(f"{x:.1f}" for x in r["month_scores"]),
            "95%CI": f"[{r['ci_low']:.1f}, {r['ci_high']:.1f}]",
        }
        for r in rows
    ]).to_csv(OUT / "case_samples.csv", index=False, encoding="utf-8-sig")
    (OUT / "case_samples.json").write_text(
        json.dumps({"thresholds": th, "samples": rows}, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # ---------------- 图 7：左路径分段、右加权贡献 ----------------
    fig = plt.figure(figsize=(7.0, 3.45))
    gs = fig.add_gridspec(1, 2, width_ratios=[1.62, 1.0], wspace=0.10)
    ax1 = fig.add_subplot(gs[0, 0])
    ax2 = fig.add_subplot(gs[0, 1])

    ys = [2.0, 1.0, 0.0]
    # 左图：等宽分段块，块内标注线路与乘距
    for y, r in zip(ys, rows):
        x = 0.0
        for leg in r["legs"]:
            w = 1.0
            color = LINE_COLORS.get(leg["line"], FALLBACK_COLOR)
            ax1.add_patch(FancyBboxPatch(
                (x + 0.02, y - 0.22), w - 0.04, 0.44,
                boxstyle="round,pad=0.0,rounding_size=0.05",
                linewidth=0, facecolor=color, alpha=0.94,
            ))
            ax1.text(x + w / 2, y, f"{leg['line']}\n{leg['km']:.2f} km",
                     ha="center", va="center", color="white", fontsize=8.5, linespacing=1.2)
            x += w
        if r["transfer_count"]:
            for k in range(1, r["transfer_count"] + 1):
                ax1.plot([k, k], [y - 0.31, y + 0.31], color="#555555", ls=(0, (2, 1.6)), lw=0.9, zorder=0)
        ax1.text(x + 0.12, y + 0.06, f"{r['total_km']:.1f} km · 约 {r['total_min']:.0f} 分钟",
                 ha="left", va="bottom", fontsize=8.4, color="#333333")
        ax1.text(x + 0.12, y - 0.06, f"换乘 {r['transfer_count']} 次 · 总分 {r['score']:.1f}",
                 ha="left", va="top", fontsize=8.4, color="#333333")
    ax1.set_xlim(0, 4.55)
    ax1.set_ylim(-0.75, 2.78)
    ax1.set_yticks(ys)
    ax1.set_yticklabels([
        f"{r['id']} {r['who']} · {r['scenario']}\n{r['origin']} → {r['destination']}" for r in rows
    ], fontsize=8.7)
    ax1.set_xticks([])
    ax1.spines["left"].set_visible(False)
    ax1.spines["bottom"].set_visible(False)
    ax1.tick_params(axis="y", length=0, pad=6)
    ax1.set_title("(a) 路径分段（块宽等分，虚线为换乘）", fontsize=10.0, loc="left", pad=8, color="#222222")

    # 右图：三项加权贡献堆叠条
    comps = [
        ("车上负荷（60%）", [0.60 * r["load_score"] for r in rows], "#d95f0e"),
        ("换乘负担（25%）", [0.25 * r["transfer_score"] for r in rows], "#2b8cbe"),
        ("绕行（15%）", [0.15 * r["detour_score"] for r in rows], "#5f9e6e"),
    ]
    left = np.zeros(3)
    for label, vals, color in comps:
        vals = np.array(vals)
        ax2.barh(ys, vals, left=left, height=0.44, color=color, label=label, edgecolor="white", linewidth=0.6)
        left += vals
    for y, r in zip(ys, rows):
        ax2.text(r["score"] + 1.2, y, f"{r['score']:.1f}", va="center", ha="left", fontsize=9.0, color="#222222")
    for xv, lab, ha, dx in [
        (th["p70"], "P70 60.7", "right", -1.2),
        (th["p90"], "P90 69.9", "left", 1.2),
    ]:
        ax2.axvline(xv, color="#666666", ls="--", lw=0.9, zorder=0)
        ax2.text(xv + dx, 2.62, lab, ha=ha, va="center", fontsize=7.8, color="#444444")
    ax2.set_xlim(0, 100)
    ax2.set_ylim(-0.75, 2.78)
    ax2.set_yticks(ys)
    ax2.set_yticklabels([])
    ax2.set_xlabel("加权得分（0–100）", fontsize=9.3)
    ax2.tick_params(axis="x", labelsize=8.5)
    ax2.set_title("(b) 三项加权贡献（总分 = 三段之和）", fontsize=10.0, loc="left", pad=8, color="#222222")
    ax2.grid(axis="x", color="#e5e5e5", lw=0.6, alpha=0.9)
    ax2.set_axisbelow(True)
    ax2.legend(loc="upper center", bbox_to_anchor=(0.5, -0.20), ncol=3, frameon=False, fontsize=7.9,
               handlelength=1.0, columnspacing=0.8)

    fig.savefig(FIG / "fig7_real_cases.png")
    plt.close(fig)

    for r in rows:
        print(
            r["id"], r["who"], r["origin"], "->", r["destination"],
            r["score"], r["level"], "load", r["load_score"], "tr", r["transfer_count"],
            "detour", r["detour_ratio"], "km", r["total_km"], "min", r["total_min"],
            "CI", r["ci_low"], r["ci_high"], [f"{l['line']} {l['km']}" for l in r["legs"]],
        )


if __name__ == "__main__":
    main()
