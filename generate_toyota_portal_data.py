import os
import numpy as np
import pandas as pd
from datetime import date

# -----------------------------
# Config
# -----------------------------
OUT_DIR = "."
SEED = 42
np.random.seed(SEED)

BRAND = "Toyota"
PROPERTY = "PSP Sports Portfolio"
START_DATE = "2025-01-01"
END_DATE = "2025-12-31"

REGIONS = [
    "Northeast",
    "Southeast",
    "Midwest",
    "Southwest",
    "West",
]

CHANNELS = ["TV", "Digital", "Social", "InVenue", "Content"]

# Channel baseline CPMs (illustrative, not "truth")
BASE_CPM = {
    "TV": 28.0,
    "Digital": 12.0,
    "Social": 10.0,
    "InVenue": 8.0,
    "Content": 15.0,
}

# Engagement / performance baseline rates by channel
BASE_CTR = {"Digital": 0.0045, "Social": 0.0060, "Content": 0.0030}
BASE_VCR = {"Digital": 0.42, "Social": 0.35, "Content": 0.55}  # video completion rate
BASE_ENG_RATE = {"Social": 0.018, "Content": 0.012}  # engagements / impressions

# -----------------------------
# Helpers
# -----------------------------
def clamp(x, lo, hi):
    return max(lo, min(hi, x))

def seasonality_multiplier(d: pd.Timestamp) -> float:
    """Simple seasonality: stronger in fall, lighter in summer."""
    m = d.month
    if m in [9, 10, 11]:
        return 1.25
    if m in [1, 2]:
        return 1.05
    if m in [6, 7]:
        return 0.85
    return 1.0

def weekday_multiplier(d: pd.Timestamp) -> float:
    """Weekends and Thu-Sun are stronger for sports."""
    wd = d.weekday()  # Mon=0
    if wd in [3, 4, 5, 6]:
        return 1.15
    return 0.95

def make_region_deal_terms(region: str):
    """Region-specific contract parameters."""
    # Base annual rights + activation vary by region
    base_rights = {
        "Northeast": 4_200_000,
        "Southeast": 3_200_000,
        "Midwest": 2_800_000,
        "Southwest": 3_000_000,
        "West": 4_800_000,
    }[region]

    base_activation = {
        "Northeast": 1_400_000,
        "Southeast": 1_000_000,
        "Midwest": 900_000,
        "Southwest": 950_000,
        "West": 1_600_000,
    }[region]

    # Guarantee impressions (annual), by channel mix
    # Total guarantee is roughly proportional to fee, but with noise
    total_guarantee = int((base_rights + base_activation) * np.random.uniform(10.5, 14.0))
    # This is intentionally "impressions per $": synthetic, not real.

    # Channel weights vary regionally
    if region in ["Northeast", "West"]:
        weights = np.array([0.52, 0.18, 0.12, 0.10, 0.08])  # TV heavy
    elif region in ["Southeast"]:
        weights = np.array([0.44, 0.22, 0.16, 0.10, 0.08])
    else:
        weights = np.array([0.48, 0.20, 0.14, 0.10, 0.08])

    weights = weights / weights.sum()
    channel_guarantees = {ch: int(total_guarantee * w) for ch, w in zip(CHANNELS, weights)}

    # Dedup reach factor: reach ~ impressions * factor (not deduped across channels; synthetic)
    # We'll store an estimated reach per month later; daily reach is messy.

    # Objectives per region (for demo)
    objective = {
        "Northeast": "Brand Lift + Dealer Traffic",
        "Southeast": "Dealer Traffic",
        "Midwest": "Awareness",
        "Southwest": "Consideration",
        "West": "Brand Lift + EV Consideration",
    }[region]

    return base_rights, base_activation, total_guarantee, channel_guarantees, objective

def make_calendar(start, end):
    dates = pd.date_range(start=start, end=end, freq="D")
    df = pd.DataFrame({"date": dates})
    df["month"] = df["date"].dt.to_period("M").astype(str)
    return df

# -----------------------------
# Generate
# -----------------------------
def generate():
    cal = make_calendar(START_DATE, END_DATE)

    # Deals table (one row per region)
    deals_rows = []
    for r in REGIONS:
        rights, activation, total_g, ch_g, obj = make_region_deal_terms(r)
        deals_rows.append(
            {
                "brand": BRAND,
                "property": PROPERTY,
                "region": r,
                "contract_start": START_DATE,
                "contract_end": END_DATE,
                "annual_rights_fee_usd": rights,
                "annual_activation_commit_usd": activation,
                "annual_investment_usd": rights + activation,
                "objective": obj,
                "guarantee_total_impressions": total_g,
                **{f"guarantee_impressions_{ch.lower()}": ch_g[ch] for ch in CHANNELS},
            }
        )
    deals = pd.DataFrame(deals_rows)

    # Daily delivery table (region x day x channel)
    daily_rows = []
    for _, deal in deals.iterrows():
        region = deal["region"]

        # daily base impressions by channel (ensure totals roughly meet guarantee with some over/under)
        # Make an annual delivery multiplier around 0.95–1.15 to simulate over/under delivery
        annual_delivery_mult = np.random.uniform(0.92, 1.18)

        # turn annual channel guarantees into daily baselines
        channel_daily_base = {}
        for ch in CHANNELS:
            g = deal[f"guarantee_impressions_{ch.lower()}"]
            channel_daily_base[ch] = (g / len(cal)) * annual_delivery_mult

        for _, row in cal.iterrows():
            d = row["date"]
            s_mult = seasonality_multiplier(d) * weekday_multiplier(d)
            # day noise
            noise = np.random.lognormal(mean=0.0, sigma=0.25)

            for ch in CHANNELS:
                base = channel_daily_base[ch]
                impressions = base * s_mult * noise

                # Make TV spiky (game days)
                if ch == "TV":
                    # add spikes on weekends and a few random big events
                    if d.weekday() in [5, 6]:
                        impressions *= np.random.uniform(1.15, 1.45)
                    if np.random.rand() < 0.015:
                        impressions *= np.random.uniform(2.0, 3.5)

                impressions = int(max(0, impressions))

                # Performance metrics
                clicks = None
                engagements = None
                video_completions = None
                vcr = None
                ctr = None
                eng_rate = None

                if ch in ["Digital", "Social", "Content"]:
                    # CTR
                    ctr = BASE_CTR.get(ch, 0.0035) * np.random.uniform(0.75, 1.35)
                    clicks = int(impressions * ctr)

                    # VCR
                    vcr = BASE_VCR.get(ch, 0.40) * np.random.uniform(0.80, 1.20)
                    vcr = clamp(vcr, 0.05, 0.95)
                    video_completions = int(impressions * vcr)

                if ch in ["Social", "Content"]:
                    eng_rate = BASE_ENG_RATE.get(ch, 0.012) * np.random.uniform(0.70, 1.40)
                    engagements = int(impressions * eng_rate)

                # CPM with noise & region factor
                region_factor = {
                    "Northeast": 1.10,
                    "Southeast": 0.95,
                    "Midwest": 0.90,
                    "Southwest": 0.98,
                    "West": 1.15,
                }[region]
                cpm = BASE_CPM[ch] * region_factor * np.random.uniform(0.85, 1.20)

                media_value = (impressions / 1000.0) * cpm

                daily_rows.append(
                    {
                        "date": d.strftime("%Y-%m-%d"),
                        "month": row["month"],
                        "brand": BRAND,
                        "property": PROPERTY,
                        "region": region,
                        "channel": ch,
                        "impressions": impressions,
                        "cpm_usd": round(cpm, 2),
                        "paid_media_equiv_usd": round(media_value, 2),
                        "clicks": clicks,
                        "ctr": round(ctr, 5) if ctr is not None else None,
                        "engagements": engagements,
                        "engagement_rate": round(eng_rate, 5) if eng_rate is not None else None,
                        "video_completions": video_completions,
                        "video_completion_rate": round(vcr, 5) if vcr is not None else None,
                    }
                )

    daily = pd.DataFrame(daily_rows)

    # Monthly summary: delivery vs guarantee pacing + estimated reach + health score inputs
    # Aggregate monthly impressions + media value + performance
    m = (
        daily.groupby(["month", "region"])
        .agg(
            impressions=("impressions", "sum"),
            paid_media_equiv_usd=("paid_media_equiv_usd", "sum"),
            clicks=("clicks", "sum"),
            engagements=("engagements", "sum"),
            video_completions=("video_completions", "sum"),
        )
        .reset_index()
    )

    # Add estimated reach (synthetic): reach ~ impressions * factor, capped
    # "Dedup factor" ~ 0.35–0.65 depending on region/month (pretend to deduplicate)
    reach_rows = []
    for _, row in m.iterrows():
        dedup = np.random.uniform(0.38, 0.62)
        est_reach = int(row["impressions"] * dedup)
        reach_rows.append(est_reach)
    m["estimated_reach"] = reach_rows

    # Add guarantees by month: allocate annual guarantee by seasonality weights
    deals_idx = deals.set_index("region")
    month_list = sorted(m["month"].unique().tolist())
    month_ts = pd.to_datetime([f"{mm}-01" for mm in month_list])
    month_weights = np.array([seasonality_multiplier(pd.Timestamp(t)) for t in month_ts])
    month_weights = month_weights / month_weights.sum()

    # create monthly guarantee per region
    g_rows = []
    for region in REGIONS:
        annual_g = int(deals_idx.loc[region, "guarantee_total_impressions"])
        monthly_g = (annual_g * month_weights).round().astype(int)
        for mm, g in zip(month_list, monthly_g):
            g_rows.append({"month": mm, "region": region, "guarantee_impressions": int(g)})
    g = pd.DataFrame(g_rows)

    monthly = m.merge(g, on=["month", "region"], how="left")
    monthly["pct_to_guarantee"] = np.where(
        monthly["guarantee_impressions"] > 0,
        monthly["impressions"] / monthly["guarantee_impressions"],
        np.nan,
    )

    # Effective CPM (value/impressions)
    monthly["effective_cpm_usd"] = np.where(
        monthly["impressions"] > 0,
        (monthly["paid_media_equiv_usd"] / monthly["impressions"]) * 1000.0,
        np.nan,
    )

    # "Value vs investment" (month-level): allocate annual investment evenly by month
    monthly["allocated_investment_usd"] = monthly["region"].map(
        {r: float(deals_idx.loc[r, "annual_investment_usd"]) / 12.0 for r in REGIONS}
    )
    monthly["value_vs_investment"] = np.where(
        monthly["allocated_investment_usd"] > 0,
        monthly["paid_media_equiv_usd"] / monthly["allocated_investment_usd"],
        np.nan,
    )

    # Simple partnership health score (0-100), based on pacing + efficiency + performance
    # This is synthetic, but it looks credible and CEO-friendly.
    def health_score(row):
        pace = clamp(row["pct_to_guarantee"], 0.0, 1.6)
        pace_score = 60 * clamp((pace - 0.75) / 0.50, 0.0, 1.0)  # 0 at 0.75, 60 at 1.25
        eff = row["value_vs_investment"]
        eff_score = 25 * clamp((eff - 0.6) / 0.8, 0.0, 1.0)      # 0 at 0.6x, 25 at 1.4x
        perf = 0.0
        # proxy: clicks + engagements scaled
        perf_raw = (0 if pd.isna(row["clicks"]) else row["clicks"]) + 0.2 * (0 if pd.isna(row["engagements"]) else row["engagements"])
        perf_score = 15 * clamp(perf_raw / 120_000, 0.0, 1.0)
        return int(round(pace_score + eff_score + perf_score))

    monthly["partnership_health_score"] = monthly.apply(health_score, axis=1)
    monthly["status"] = pd.cut(
        monthly["partnership_health_score"],
        bins=[-1, 59, 79, 200],
        labels=["At Risk", "On Track", "Ahead"],
    ).astype(str)

    # Brand lift quarterly table (synthetic survey outputs)
    quarters = ["2025-Q1", "2025-Q2", "2025-Q3", "2025-Q4"]
    lift_rows = []
    for region in REGIONS:
        base_aw = np.random.uniform(0.8, 2.2)
        base_cons = np.random.uniform(0.4, 1.6)
        base_fav = np.random.uniform(0.2, 1.2)
        for q in quarters:
            # trend slightly positive over time
            t = {"2025-Q1": 0.9, "2025-Q2": 1.0, "2025-Q3": 1.05, "2025-Q4": 1.12}[q]
            lift_rows.append(
                {
                    "brand": BRAND,
                    "region": region,
                    "quarter": q,
                    "awareness_lift_pp": round(base_aw * t * np.random.uniform(0.85, 1.20), 2),
                    "consideration_lift_pp": round(base_cons * t * np.random.uniform(0.85, 1.25), 2),
                    "favorability_lift_pp": round(base_fav * t * np.random.uniform(0.80, 1.30), 2),
                    "survey_n": int(np.random.uniform(600, 1400)),
                    "note": "Modeled brand-lift demo data",
                }
            )
    brand_lift = pd.DataFrame(lift_rows)

    # Output
    os.makedirs(OUT_DIR, exist_ok=True)
    deals_path = os.path.join(OUT_DIR, "toyota_deals.csv")
    daily_path = os.path.join(OUT_DIR, "toyota_daily_delivery.csv")
    monthly_path = os.path.join(OUT_DIR, "toyota_monthly_summary.csv")
    lift_path = os.path.join(OUT_DIR, "toyota_brand_lift.csv")

    deals.to_csv(deals_path, index=False)
    daily.to_csv(daily_path, index=False)
    monthly.to_csv(monthly_path, index=False)
    brand_lift.to_csv(lift_path, index=False)

    print("Wrote:")
    print(" -", deals_path)
    print(" -", daily_path)
    print(" -", monthly_path)
    print(" -", lift_path)

if __name__ == "__main__":
    generate()