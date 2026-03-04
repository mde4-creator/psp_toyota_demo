import streamlit as st
import pandas as pd
import numpy as np
import altair as alt

alt.themes.enable("dark")

st.set_page_config(page_title="Toyota | PSP Client Portal", layout="wide")

# -----------------------------
# Helpers
# -----------------------------
def fmt_usd_compact(x):
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "—"
    ax = abs(x)
    if ax >= 1_000_000_000:
        return f"${x/1_000_000_000:.2f}B"
    if ax >= 1_000_000:
        return f"${x/1_000_000:.1f}M"
    if ax >= 1_000:
        return f"${x/1_000:.0f}K"
    return f"${x:,.0f}"

def fmt_pct(x):
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "—"
    return f"{x*100:.0f}%"

def status_label(pct):
    if pct is None or (isinstance(pct, float) and np.isnan(pct)):
        return "—"
    if pct < 0.90:
        return "At Risk"
    if pct < 1.10:
        return "On Track"
    return "Ahead"

def style_chart(ch, height=340, left=85):
    return (
        ch.properties(
            height=height,
            padding={"left": left, "right": 20, "top": 35, "bottom": 30},
        )
        .configure_view(stroke=None)
        .configure_axis(
            titleFontSize=14,
            labelFontSize=12
        )
        .configure_legend(
            titleFontSize=12,
            labelFontSize=12
        )
    )

@st.cache_data
def load_all():
    deals = pd.read_csv("toyota_deals.csv")
    daily = pd.read_csv("toyota_daily_delivery.csv")
    monthly = pd.read_csv("toyota_monthly_summary.csv")
    lift = pd.read_csv("toyota_brand_lift.csv")

    daily["date"] = pd.to_datetime(daily["date"])
    return deals, daily, monthly, lift

deals, daily, monthly, lift = load_all()

# -----------------------------
# Header
# -----------------------------
st.title("Toyota Sponsorship Performance Portal")
st.caption("Client reporting prototype — delivery, value, pacing, and outcome indicators.")

# -----------------------------
# Sidebar controls
# -----------------------------
st.sidebar.header("Filters")
regions = sorted(deals["region"].unique().tolist())
region = st.sidebar.selectbox("Region", regions, index=0)

st.sidebar.subheader("Channel Filter")

all_channels = ["All Channels"] + sorted(daily["channel"].dropna().unique().tolist())
channel_choice = st.sidebar.selectbox("Channel", all_channels, index=0)

date_min = daily["date"].min()
date_max = daily["date"].max()
date_range = st.sidebar.date_input("Date range", value=(date_min.date(), date_max.date()))
if isinstance(date_range, tuple) and len(date_range) == 2:
    d0, d1 = pd.to_datetime(date_range[0]), pd.to_datetime(date_range[1])
else:
    d0, d1 = date_min, date_max

use_log = st.sidebar.checkbox("Log scale (histograms)", value=False)

# -----------------------------
# Filtered frames
# -----------------------------
deal = deals[deals["region"] == region].iloc[0]

# All channels for selected region + date range (use for mix charts + contract pacing)
d_all = daily[
    (daily["region"] == region) &
    (daily["date"] >= d0) & (daily["date"] <= d1)
].copy()

# Channel-focused view (use ONLY for the “Digital Performance” section + channel-specific KPIs if desired)
d_focus = d_all.copy()
if channel_choice != "All Channels":
    d_focus = d_focus[d_focus["channel"] == channel_choice].copy()

m = monthly[(monthly["region"] == region)].copy()

# ---- Monthly axis helpers (must exist BEFORE any monthly charts) ----
m["month_dt"] = pd.to_datetime(m["month"] + "-01")
m = m.sort_values("month_dt")
m["month_label"] = m["month_dt"].dt.strftime("%b %Y")
month_order = m["month_label"].tolist()

l = lift[(lift["region"] == region)].copy()



# -----------------------------
# Compute top-line KPIs (performance = filtered)
# -----------------------------
impr_delivered = int(d_focus["impressions"].sum())
pme_value = float(d_focus["paid_media_equiv_usd"].sum())
effective_cpm = (pme_value / impr_delivered * 1000.0) if impr_delivered > 0 else np.nan

# Investment allocation (demo assumption)
days_total = (daily["date"].max() - daily["date"].min()).days + 1
days_sel = (d1 - d0).days + 1

annual_inv = float(deal["annual_investment_usd"])
sel_inv = annual_inv * (days_sel / days_total)

# OPTIONAL: allocate investment by channel share so “value vs investment” is fair per-channel
if channel_choice == "All Channels":
    inv_alloc = sel_inv
else:
    denom = float(d_all["paid_media_equiv_usd"].sum())
    share = (pme_value / denom) if denom > 0 else np.nan
    inv_alloc = sel_inv * share if not np.isnan(share) else np.nan

value_vs_invest = (pme_value / inv_alloc) if inv_alloc and inv_alloc > 0 else np.nan

# -----------------------------
# Contract pacing (always All Channels)
# -----------------------------
annual_g = float(deal["guarantee_total_impressions"])
sel_g = annual_g * (days_sel / days_total)

pct_to_guarantee = (int(d_all["impressions"].sum()) / sel_g) if sel_g > 0 else np.nan
status = status_label(pct_to_guarantee)

st.subheader(f"Executive Snapshot — {region}")

st.caption(f"Performance metrics reflect: {channel_choice} • {d0.date()} to {d1.date()}")
p1, p2, p3, p4, p5 = st.columns(5)
p1.metric("Impressions Delivered", f"{impr_delivered:,}")
p2.metric("Paid Media Equivalent", fmt_usd_compact(pme_value))
p3.metric("Effective CPM", f"${effective_cpm:,.2f}" if not np.isnan(effective_cpm) else "—")
p4.metric("Allocated Investment", fmt_usd_compact(inv_alloc) if not np.isnan(inv_alloc) else "—")
p5.metric("Value vs Investment", f"{value_vs_invest:,.2f}x" if not np.isnan(value_vs_invest) else "—")

st.caption("Contract pacing is calculated at the full-program level (All Channels).")
c1, c2, c3 = st.columns(3)
c1.metric("Guaranteed Impressions (period)", f"{int(sel_g):,}")
c2.metric("% to Guarantee (All Channels)", fmt_pct(pct_to_guarantee))
c3.metric("Status (All Channels)", status)

st.divider()

# -----------------------------
# Reach + Efficiency (Monthly) — channel-aware
# -----------------------------

# 1) Build month buckets from daily (channel-filtered view)
d_focus["month_dt"] = d_focus["date"].dt.to_period("M").dt.to_timestamp()

month_focus = (
    d_focus.groupby("month_dt")
    .agg(
        delivered_impressions=("impressions", "sum"),
        paid_media_value=("paid_media_equiv_usd", "sum"),
    )
    .reset_index()
    .sort_values("month_dt")
)

# 2) Estimated reach (demo assumption: 0.60 * impressions)
# You can swap this with your own reach model later.
month_focus["estimated_reach"] = month_focus["delivered_impressions"] * 0.60

# 3) Effective CPM ($) for the selected channel
month_focus["effective_cpm_usd"] = np.where(
    month_focus["delivered_impressions"] > 0,
    (month_focus["paid_media_value"] / month_focus["delivered_impressions"]) * 1000.0,
    np.nan,
)

# 4) Allocate guarantee to channel (simple + defensible for prototype)
# If All Channels: use full guarantee.
# If single channel: allocate based on that channel’s share of all-channel impressions in the same date range.
d_all_month = d_all.copy()
d_all_month["month_dt"] = d_all_month["date"].dt.to_period("M").dt.to_timestamp()

all_month = (
    d_all_month.groupby("month_dt")
    .agg(all_impressions=("impressions", "sum"))
    .reset_index()
)

month_focus = month_focus.merge(all_month, on="month_dt", how="left")

# Monthly guarantee baseline from your monthly table if available; else allocate from annual guarantee
# Prefer m["guarantee_impressions"] if it exists
if "guarantee_impressions" in m.columns:
    m_guar = m[["month_dt", "guarantee_impressions"]].copy()
    m_guar["guarantee_impressions"] = pd.to_numeric(m_guar["guarantee_impressions"], errors="coerce")
    month_focus = month_focus.merge(m_guar, on="month_dt", how="left")
else:
    # fallback: split period guarantee evenly across months in the selected window
    months_in_range = month_focus["month_dt"].nunique()
    month_focus["guarantee_impressions"] = sel_g / months_in_range if months_in_range else np.nan

if channel_choice == "All Channels":
    month_focus["guarantee_alloc"] = month_focus["guarantee_impressions"]
else:
    share = np.where(
        month_focus["all_impressions"] > 0,
        month_focus["delivered_impressions"] / month_focus["all_impressions"],
        np.nan,
    )
    month_focus["guarantee_alloc"] = month_focus["guarantee_impressions"] * share

# -----------------------------
# Prepare reach dataset for chart
# -----------------------------
reach_plot = month_focus[
    ["month_dt", "delivered_impressions", "estimated_reach", "guarantee_alloc"]
].copy()

reach_plot = reach_plot.rename(
    columns={
        "delivered_impressions": "Delivered Impressions",
        "estimated_reach": "Estimated Reach",
        "guarantee_alloc": "Guaranteed Impressions",
    }
)

reach_long = reach_plot.melt(
    id_vars=["month_dt"],
    value_vars=["Delivered Impressions", "Estimated Reach", "Guaranteed Impressions"],
    var_name="Metric",
    value_name="Volume",
).dropna()

# -----------------------------
# Reach + Efficiency (Monthly) — channel-aware
# -----------------------------
st.subheader(f"Reach & Efficiency (Monthly) — {channel_choice}")

# ---- Chart A: Reach & Delivery ----

reach_chart = (
    alt.Chart(reach_long)
    .mark_line(point=True)
    .encode(
        x=alt.X(
            "month_dt:T",
            title="Month",
            axis=alt.Axis(format="%b %Y", labelAngle=0, tickCount="month"),
        ),
        y=alt.Y(
            "Volume:Q",
            title="Volume",
            axis=alt.Axis(format="~s"),
            scale=alt.Scale(zero=True, nice=True),
        ),
        color=alt.Color(
            "Metric:N",
            title="",
            legend=alt.Legend(orient="top", direction="horizontal"),
        ),
        strokeDash=alt.StrokeDash(
            "Metric:N",
            scale=alt.Scale(
                domain=["Delivered Impressions", "Estimated Reach", "Guaranteed Impressions"],
                range=[[1, 0], [1, 0], [6, 4]],  # dashed guarantee
            ),
        ),
        tooltip=[
            alt.Tooltip("month_dt:T", title="Month", format="%b %Y"),
            alt.Tooltip("Metric:N", title="Metric"),
            alt.Tooltip("Volume:Q", title="Value", format=","),
        ],
    )
)

st.altair_chart(style_chart(reach_chart, height=360, left=85), use_container_width=True)

# ---- Chart B: Effective CPM ----
st.subheader(f"Efficiency — Effective CPM - {channel_choice}")

eff_m = month_focus[["month_dt", "effective_cpm_usd", "delivered_impressions", "paid_media_value"]].copy()
eff_m = eff_m.sort_values("month_dt")

cpm_chart = (
    alt.Chart(eff_m)
    .mark_line(point=True)
    .encode(
        x=alt.X(
            "month_dt:T",
            title="Month",
            axis=alt.Axis(format="%b %Y", labelAngle=0, tickCount="month"),
        ),
        y=alt.Y(
            "effective_cpm_usd:Q",
            title="Effective CPM ($)",
            axis=alt.Axis(format="$~s"),
            scale=alt.Scale(zero=True, nice=True),
        ),
        tooltip=[
            alt.Tooltip("month_dt:T", title="Month", format="%b %Y"),
            alt.Tooltip("effective_cpm_usd:Q", title="Effective CPM", format="$,.2f"),
            alt.Tooltip("delivered_impressions:Q", title="Impressions", format=","),
            alt.Tooltip("paid_media_value:Q", title="Paid Media Value", format="$,.0f"),
        ],
    )
)

st.altair_chart(style_chart(cpm_chart, height=320, left=55), use_container_width=True)

st.divider()

# -----------------------------
# Channel Mix + Performance
# -----------------------------
st.subheader("Channel Mix & Performance")

mix = (
    d_all.groupby("channel")
    .agg(
        impressions=("impressions", "sum"),
        value=("paid_media_equiv_usd", "sum"),
        clicks=("clicks", "sum"),
        engagements=("engagements", "sum"),
        video_completions=("video_completions", "sum"),
    )
    .reset_index()
)
mix["effective_cpm"] = np.where(mix["impressions"] > 0, (mix["value"] / mix["impressions"]) * 1000.0, np.nan)
mix = mix.sort_values("impressions", ascending=False)

c1, c2 = st.columns([1.05, 1.0], gap="large")

with c1:
    st.caption("Delivered impressions by channel")
    bar = (
        alt.Chart(mix)
        .mark_bar()
        .encode(
            x=alt.X("impressions:Q", title="Impressions"),
            y=alt.Y("channel:N", sort="-x", title=""),
            tooltip=[
                alt.Tooltip("channel:N", title="Channel"),
                alt.Tooltip("impressions:Q", title="Impressions", format=","),
                alt.Tooltip("value:Q", title="Media Value", format="$,.0f"),
                alt.Tooltip("effective_cpm:Q", title="Effective CPM", format="$,.2f"),
            ],
        )
        .properties(height=220)
    )
    st.altair_chart(bar, use_container_width=True)

with c2:
    st.caption("Efficiency by channel")
    eff = (
        alt.Chart(mix)
        .mark_bar()
        .encode(
            x=alt.X("effective_cpm:Q", title="Effective CPM ($)"),
            y=alt.Y("channel:N", sort="-x", title=""),
            tooltip=[
                alt.Tooltip("channel:N", title="Channel"),
                alt.Tooltip("effective_cpm:Q", title="Effective CPM", format="$,.2f"),
            ],
        )
        .properties(height=220)
    )
    st.altair_chart(eff, use_container_width=True)

st.divider()

# -----------------------------
# Digital Performance (Digital + Social + Content only)
# -----------------------------
st.subheader(f"Digital Performance - {channel_choice}")

digital_channels = ["Digital", "Social", "Content"]
d_digital = d_focus[d_focus["channel"].isin(digital_channels)].copy()

if d_digital.empty:
    st.info("No digital delivery under the selected filters. Switch Channel to All Channels or a digital channel.")
else:
    # Aggregate daily digital performance
    perf = (
        d_digital.groupby("date")
        .agg(
            impressions=("impressions", "sum"),
            clicks=("clicks", "sum"),
            engagements=("engagements", "sum"),
            video_completions=("video_completions", "sum"),
        )
        .reset_index()
        .sort_values("date")
    )

    # Clean numeric columns
    for c in ["clicks", "engagements", "video_completions"]:
        if c in perf.columns:
            perf[c] = pd.to_numeric(perf[c], errors="coerce").fillna(0)

    # Rates
    perf["ctr"] = np.where(perf["impressions"] > 0, perf["clicks"] / perf["impressions"], np.nan)
    perf["engagement_rate"] = np.where(perf["impressions"] > 0, perf["engagements"] / perf["impressions"], np.nan)
    perf["vcr"] = np.where(perf["impressions"] > 0, perf["video_completions"] / perf["impressions"], np.nan)

    # Window totals + blended (weighted) rates
    total_digital_impr = int(perf["impressions"].sum())
    total_clicks = int(perf["clicks"].sum())
    total_eng = int(perf["engagements"].sum())
    total_vc = int(perf["video_completions"].sum())

    blended_ctr = (total_clicks / total_digital_impr) if total_digital_impr > 0 else np.nan
    blended_er = (total_eng / total_digital_impr) if total_digital_impr > 0 else np.nan
    blended_vcr = (total_vc / total_digital_impr) if total_digital_impr > 0 else np.nan

    # 7-day rolling averages (smooth trends)
    perf["clicks_7d"] = perf["clicks"].rolling(7, min_periods=1).mean()
    perf["engagements_7d"] = perf["engagements"].rolling(7, min_periods=1).mean()
    perf["ctr_7d"] = perf["ctr"].rolling(7, min_periods=1).mean()
    perf["engagement_rate_7d"] = perf["engagement_rate"].rolling(7, min_periods=1).mean()
    perf["vcr_7d"] = perf["vcr"].rolling(7, min_periods=1).mean()

    # KPI row
    k1, k2, k3, k4, k5, k6 = st.columns([1.4,1,1,1,1,1])
    k1.metric("Digital Impressions", f"{total_digital_impr:,}")
    k2.metric("Clicks", f"{total_clicks:,}")
    k3.metric("Blended CTR", f"{blended_ctr*100:.2f}%" if not np.isnan(blended_ctr) else "—")
    k4.metric("Engagements", f"{total_eng:,}")
    k5.metric("Blended Engagement Rate", f"{blended_er*100:.2f}%" if not np.isnan(blended_er) else "—")
    k6.metric("Blended VCR", f"{blended_vcr*100:.1f}%" if not np.isnan(blended_vcr) else "—")

    # Time series: Clicks + Engagements (7D avg)
    ts = perf.melt(
        id_vars=["date"],
        value_vars=["clicks_7d", "engagements_7d"],
        var_name="metric",
        value_name="value",
    )
    ts["metric"] = ts["metric"].map(
        {"clicks_7d": "Clicks (7D avg)", "engagements_7d": "Engagements (7D avg)"}
    )

    ts_line = (
        alt.Chart(ts)
        .mark_line()
        .encode(
            x=alt.X("date:T", title="Date"),
            y=alt.Y("value:Q", title="Volume"),
            color=alt.Color("metric:N", title=""),
            tooltip=[
                alt.Tooltip("date:T", title="Date"),
                alt.Tooltip("metric:N", title="Metric"),
                alt.Tooltip("value:Q", title="Value", format=","),
            ],
        )
        .properties(height=260)
    )
    st.altair_chart(
    style_chart(ts_line, height=260, left=10),
    use_container_width=True)


    # Quality rates (small multiples, 7D avg)
    st.subheader("Quality Rates (7-day average)")

    rate_cols = st.columns(3)

    def rate_series(df, col, label):
        tmp = df[["date", col]].dropna().rename(columns={col: "value"})
        tmp["metric"] = label
        return tmp

    ctr_s = rate_series(perf, "ctr_7d", "CTR (7D avg)")
    er_s  = rate_series(perf, "engagement_rate_7d", "Engagement Rate (7D avg)")
    vcr_s = rate_series(perf, "vcr_7d", "Video Completion Rate (7D avg)")

    def line_chart(df, title):
        return (
            alt.Chart(df)
            .mark_line()
            .encode(
                x=alt.X("date:T", title="Date"),
                y=alt.Y("value:Q", title="", axis=alt.Axis(format="%")),
                tooltip=[
                    alt.Tooltip("date:T", title="Date"),
                    alt.Tooltip("value:Q", title=title, format=".2%"),
                ],
            )
            .properties(height=200, title=title)
        )

    with rate_cols[0]:
        st.altair_chart(line_chart(ctr_s, "CTR (7D avg)"), use_container_width=True)

    with rate_cols[1]:
        st.altair_chart(line_chart(er_s, "Engagement Rate (7D avg)"), use_container_width=True)

    with rate_cols[2]:
        st.altair_chart(line_chart(vcr_s, "Video Completion Rate (7D avg)"), use_container_width=True)

    # Histogram: daily CTR (raw)
    st.caption("Distribution of daily CTR (raw)")
    ctr_df = perf[["ctr"]].dropna().rename(columns={"ctr": "value"})
    ctr_hist = (
        alt.Chart(ctr_df)
        .mark_bar()
        .encode(
            x=alt.X(
                "value:Q",
                bin=alt.Bin(maxbins=25),
                title="Daily CTR",
                axis=alt.Axis(format="%"),
                scale=alt.Scale(type="log") if use_log else alt.Undefined,
            ),
            y=alt.Y("count():Q", title="Days"),
            tooltip=[
                alt.Tooltip("count():Q", title="Days"),
                alt.Tooltip("min(value):Q", title="Bin min", format=".2%"),
                alt.Tooltip("max(value):Q", title="Bin max", format=".2%"),
            ],
        )
        .properties(height=220)
    )
    st.altair_chart(ctr_hist, use_container_width=True)

# -----------------------------
# Distribution: Daily value per day (all channels summed)
# -----------------------------
st.divider()
st.subheader("Distribution (Daily)")

day_val = d_focus.groupby("date").agg(value=("paid_media_equiv_usd", "sum")).reset_index()
metric_title = "Daily Paid Media Equivalent (USD)"

hist = (
    alt.Chart(day_val)
    .mark_bar()
    .encode(
        x=alt.X(
            "value:Q",
            bin=alt.Bin(maxbins=30),
            title=metric_title,
            axis=alt.Axis(format="$~s", labelOverlap=True),
            scale=alt.Scale(type="log") if use_log else alt.Undefined,
        ),
        y=alt.Y("count():Q", title="Days"),
        tooltip=[
            alt.Tooltip("count():Q", title="Days"),
            alt.Tooltip("min(value):Q", title="Bin min", format="$.0f"),
            alt.Tooltip("max(value):Q", title="Bin max", format="$.0f"),
        ],
    )
    .properties(height=260)
)

med = float(day_val["value"].median()) if len(day_val) else np.nan
med_line = (
    alt.Chart(pd.DataFrame({"median": [med]}))
    .mark_rule(strokeWidth=2)
    .encode(x="median:Q")
)

st.altair_chart(hist + med_line, use_container_width=True)

st.divider()

# -----------------------------
# Brand Lift (Quarterly)
# -----------------------------
st.subheader("Brand Lift (Quarterly) — Demo")
l = l.sort_values("quarter")

lift_long = l.melt(
    id_vars=["quarter", "survey_n"],
    value_vars=["awareness_lift_pp", "consideration_lift_pp", "favorability_lift_pp"],
    var_name="metric",
    value_name="lift_pp",
)
lift_map = {
    "awareness_lift_pp": "Awareness lift (pp)",
    "consideration_lift_pp": "Consideration lift (pp)",
    "favorability_lift_pp": "Favorability lift (pp)",
}
lift_long["metric"] = lift_long["metric"].map(lift_map)

lift_chart = (
    alt.Chart(lift_long)
    .mark_line(point=True)
    .encode(
        x=alt.X("quarter:N", title="Quarter"),
        y=alt.Y("lift_pp:Q", title="Lift (pp)"),
        color=alt.Color("metric:N", title="Metric"),
        tooltip=[
            alt.Tooltip("quarter:N"),
            alt.Tooltip("metric:N"),
            alt.Tooltip("lift_pp:Q", title="Lift (pp)"),
            alt.Tooltip("survey_n:Q", title="Survey n"),
        ],
    )
    .properties(height=240)
)
st.altair_chart(lift_chart, use_container_width=True)

# -----------------------------
# Detailed tables + exports
# -----------------------------
st.subheader("Detail Tables")

t1, t2 = st.columns([1, 1], gap="large")
with t1:
    st.caption("Monthly performance summary")
    st.dataframe(
        m.sort_values("month"),
        use_container_width=True,
        hide_index=True
    )
    st.download_button(
        "Download monthly summary CSV",
        m.to_csv(index=False).encode("utf-8"),
        file_name=f"toyota_{region.lower()}_monthly_summary.csv",
        mime="text/csv",
    )

with t2:
    st.caption("Daily delivery (filtered date range)")
    st.dataframe(
        d_focus.sort_values("date"),
        use_container_width=True,
        hide_index=True
    )
    st.download_button(
        "Download daily delivery CSV",
        d_focus.to_csv(index=False).encode("utf-8"),
        file_name=f"toyota_{region.lower()}_daily_delivery.csv",
        mime="text/csv",
    )