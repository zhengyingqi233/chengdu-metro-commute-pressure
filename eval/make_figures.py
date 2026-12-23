# -*- coding: utf-8 -*-
"""报告配图：站距分布、强度-站距、每日客流、指数示例、全站对分布、敏感性与基线。"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib import font_manager

BASE = Path(__file__).resolve().parents[1]
FIG = BASE / "eval" / "figures"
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
    "font.size": 10.5,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.edgecolor": "#666666",
    "axes.labelcolor": "#222222",
    "xtick.color": "#333333",
    "ytick.color": "#333333",
    "figure.dpi": 200,
    "savefig.bbox": "tight",
})
C_MAIN = "#2b6cb0"
C_ACC = "#d95f0e"
C_GREY = "#8a8a8a"
C_GREEN = "#2f855a"

res = json.loads((BASE / "eval" / "eval_results.json").read_text(encoding="utf-8"))
stops = pd.read_csv(BASE / "data" / "stops.csv", encoding="utf-8-sig")
segments = pd.read_csv(BASE / "data" / "segments.csv", encoding="utf-8-sig")
monthly = pd.read_csv(BASE / "data" / "line_ridership_monthly.csv", encoding="utf-8-sig")
line_meta = pd.read_csv(BASE / "data" / "line_meta.csv", encoding="utf-8-sig")
daily = pd.read_csv(BASE / "data" / "daily_ridership.csv", encoding="utf-8-sig")

# ---------- 图1 相邻站间距分布 ----------
one = segments[segments["direction_id"].astype(str) == "0"].drop_duplicates("pair_key")
km = one["distance_m"].astype(float) / 1000.0
bins = [0, 0.5, 1.0, 1.5, 2.0, 3.0, 5.0, 20]
labels = ["<0.5", "0.5–1", "1–1.5", "1.5–2", "2–3", "3–5", ">5"]
counts = pd.cut(km, bins=bins, labels=labels, right=False).value_counts().reindex(labels)
colors = [C_MAIN] * 4 + [C_ACC] * 3
fig, ax = plt.subplots(figsize=(6.4, 3.2))
bars = ax.bar(labels, counts.values, color=colors, width=0.62)
for b, v in zip(bars, counts.values):
    ax.text(b.get_x() + b.get_width() / 2, v + 1.2, str(int(v)), ha="center", va="bottom", fontsize=9)
ax.set_xlabel("相邻站间距（公里）")
ax.set_ylabel("物理区间数（段）")
ax.axvline(3.5, color=C_GREY, ls=":", lw=1)
ax.text(3.6, ax.get_ylim()[1] * 0.92, "≥2 公里区段共 61 段（橙色）", color=C_ACC, fontsize=9.5)
ax.set_ylim(0, ax.get_ylim()[1] * 1.12)
fig.savefig(FIG / "fig1_spacing_hist.png")
plt.close(fig)

# ---------- 图2 分线客流强度 vs 平均站距 ----------
meta_len = line_meta.set_index("route_short_name")["official_length_km"].astype(float)
mean_wan = monthly.groupby("route_short_name")["avg_ridership_wan"].mean()
inten = (mean_wan / meta_len).dropna()
spacing = one.groupby("route_short_name")["distance_m"].mean() / 1000.0
d = pd.DataFrame({"intensity": inten, "spacing": spacing}).dropna()
fig, ax = plt.subplots(figsize=(6.4, 3.6))
ax.scatter(d["spacing"], d["intensity"], s=46, color=C_MAIN, alpha=0.85, zorder=3)
offsets = {"1号线": (12, 8), "2号线": (8, -6), "3号线": (8, 10), "4号线": (10, -12),
           "7号线": (-34, 4), "18号线": (-12, 10), "19号线": (0, 8), "10号线": (0, -13),
           "17号线": (0, 8), "9号线": (8, -3), "5号线": (8, -3), "8号线": (8, -3), "6号线": (8, -3)}
for name, row in d.iterrows():
    dx, dy = offsets.get(name, (4, -4))
    ax.annotate(name, (row["spacing"], row["intensity"]), xytext=(dx, dy),
                textcoords="offset points", fontsize=8.2, color="#333333")
r = res["geometry"]["spearman_intensity_spacing"]
ax.set_xlim(0.7, 6.2)
ax.set_ylim(0.05, 2.15)
ax.set_xlabel("线路平均站间距（公里）")
ax.set_ylabel("客流强度（万人次/公里·日）")
ax.text(0.97, 0.95, f"Spearman ρ = {r:.2f}（n=13 条）", transform=ax.transAxes,
        ha="right", va="top", fontsize=9.5, color="#444444")
ax.grid(axis="y", ls=":", color="#dddddd", lw=0.8)
ax.set_axisbelow(True)
fig.savefig(FIG / "fig2_load_vs_spacing.png")
plt.close(fig)

# ---------- 图3 每日客流 ----------
daily = daily.copy()
wk = {"周一", "周二", "周三", "周四", "周五"}
daily["is_wd"] = daily["weekday"].isin(wk)
daily["total"] = daily[["metro_ridership_wan", "suburban_rail_wan", "tram_wan"]].apply(pd.to_numeric, errors="coerce").sum(axis=1)
x = np.arange(len(daily))
fig, ax = plt.subplots(figsize=(6.4, 3.0))
colors = [C_MAIN if v else "#7fb3d5" for v in daily["is_wd"]]
bars = ax.bar(x, daily["total"], color=colors, width=0.58)
for b, v in zip(bars, daily["total"]):
    ax.text(b.get_x() + b.get_width() / 2, v + 6, f"{v:.0f}", ha="center", fontsize=8.8)
ax.set_xticks(x)
ax.set_xticklabels([f"{d[5:]}\n{w}" for d, w in zip(daily["date"], daily["weekday"])], fontsize=9)
ax.set_ylabel("线网合计客运量（万人次）")
ax.set_ylim(0, max(daily["total"]) * 1.18)
ax.axhline(daily.loc[daily.is_wd, "total"].mean(), color=C_ACC, ls="--", lw=1.2)
ax.text(0.98, 0.90, "虚线：工作日日均 694.45", transform=ax.transAxes,
        color=C_ACC, fontsize=9, ha="right")
fig.savefig(FIG / "fig3_daily.png")
plt.close(fig)

# ---------- 图4 四个示例的三项得分 ----------
ex = res["examples"][:4]
names = [f"{e['origin']}→{e['dest']}" for e in ex]
short = ["犀浦→金融城", "龙泉驿→金融城", "火车北站→天府广场", "机场T2→天府广场"]
metrics = [("车上负荷", "load", "#d95f0e"), ("换乘负担", "tscore", "#2b8cbe"), ("绕行", "detour", "#5f9e6e")]
fig, ax = plt.subplots(figsize=(6.6, 3.2))
xx = np.arange(len(ex))
w = 0.25
for i, (label, key, color) in enumerate(metrics):
    vals = [e[key] for e in ex]
    ax.bar(xx + (i - 1) * w, vals, width=w, color=color, label=label)
for i, e in enumerate(ex):
    ax.text(xx[i], 106, f"总分 {e['score']:.0f}（{e['level']}）", ha="center", fontsize=9.2, color="#222222")
ax.set_xticks(xx)
ax.set_xticklabels(short, fontsize=9.2)
ax.set_ylabel("得分（0–100）")
ax.set_ylim(0, 125)
ax.legend(frameon=False, ncol=3, loc="upper center", bbox_to_anchor=(0.5, -0.12), fontsize=9)
fig.savefig(FIG / "fig4_examples.png")
plt.close(fig)

# ---------- 图5 全站对指数分布与分位阈值 ----------
sample = pd.read_csv(BASE / "eval" / "pairs_sample.csv")
th = res["quantile_levels"]["thresholds"]
fig, ax = plt.subplots(figsize=(6.4, 3.0))
ax.hist(sample["score"], bins=36, color=C_MAIN, alpha=0.85, edgecolor="white", linewidth=0.6)
ymax = ax.get_ylim()[1]
for key, label, color in [("p40", "P40 48.2", C_ACC), ("p70", "P70 60.7", C_ACC), ("p90", "P90 69.9", C_GREEN)]:
    v = th[key]
    ax.axvline(v, color=color, ls="--", lw=1.2)
    ax.text(v + 0.8, ymax * 0.93, label.split(" ")[0], color=color, fontsize=9)
ax.set_xlabel("通勤压力指数（0–100）")
ax.set_ylabel("站对数量（4,000 抽样）")
fig.savefig(FIG / "fig5_distribution.png")
plt.close(fig)

# ---------- 图6 敏感性 + 基线 ----------
sens = res["sensitivity"]
bl = res["baselines"]
w_items = [
    ("50/30/20", sens["w50_30_20"]["spearman_vs_base"]),
    ("70/20/10", sens["w70_20_10"]["spearman_vs_base"]),
    ("50/35/15", sens["w50_35_15"]["spearman_vs_base"]),
    ("70/15/15", sens["w70_15_15"]["spearman_vs_base"]),
    ("等权 1/3", sens["equal_33_33_33"]["spearman_vs_base"]),
]
b_items = [
    ("只看车上负荷", bl["load_only"]["spearman_vs_index"]),
    ("只看换乘次数", bl["transfer_only"]["spearman_vs_index"]),
    ("只看绕行", bl["detour_only"]["spearman_vs_index"]),
    ("只看总耗时", bl["time_only"]["spearman_vs_index"]),
]
fig, axes = plt.subplots(1, 2, figsize=(7.2, 2.9), sharex=True)
for ax, items, title, color in [(axes[0], w_items, "权重扰动", C_MAIN), (axes[1], b_items, "单指标基线", C_GREY)]:
    names_ = [i[0] for i in items][::-1]
    vals = [i[1] for i in items][::-1]
    b = ax.barh(names_, vals, color=color, height=0.55)
    for bi, v in zip(b, vals):
        ax.text(v + 0.015 if v >= 0 else v - 0.015, bi.get_y() + bi.get_height() / 2, f"{v:.2f}",
                va="center", ha="left" if v >= 0 else "right", fontsize=8.6)
    ax.set_title(title, fontsize=10.5, loc="left")
    ax.set_xlim(-0.25, 1.12)
    ax.axvline(0, color="#cccccc", lw=0.8)
    ax.tick_params(axis="y", labelsize=8.8)
axes[0].set_xlabel("与基准权重的 Spearman 相关")
axes[1].set_xlabel("与综合指数的 Spearman 相关")
fig.tight_layout(w_pad=2.2)
fig.savefig(FIG / "fig6_sensitivity.png")
plt.close(fig)

print("saved:", sorted(p.name for p in FIG.glob("*.png")))
