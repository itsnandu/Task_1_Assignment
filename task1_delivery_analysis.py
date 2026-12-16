"""
Task 1: Marketplace Delivery Performance Analysis
Question: For orders delivered in May 2026, what is the on-time delivery rate by courier?
"""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

BASE = Path(__file__).parent
RAW_FILE = BASE / "task1_marketplace_delivery_sla_raw.csv"
OUT_DIR = BASE / "outputs"
OUT_DIR.mkdir(exist_ok=True)

pd.set_option("display.width", 200)
pd.set_option("display.max_columns", 30)

# 1. Load
raw = pd.read_csv(RAW_FILE, dtype=str)
print(f"Raw rows: {len(raw)}")
print(raw, "\n")

# 2. Clean & standardise
df = raw.copy()
df = df.apply(lambda s: s.str.strip())

# Dates are DD-MM-YY
for col in ["order_date", "shipped_at", "delivered_at", "updated_at"]:
    df[col] = pd.to_datetime(df[col], format="%d-%m-%y", errors="coerce")

# Courier names have inconsistent casing / spelling
COURIER_MAP = {
    "shipquick": "ShipQuick",
    "fastbee": "FastBee",
    "bluedart": "Blue Dart",
    "blue dart": "Blue Dart",
}
df["courier"] = df["courier"].str.lower().map(COURIER_MAP).fillna(df["courier"])

# City aliases
df["city"] = df["city"].replace({"Bangalore": "Bengaluru"})

# Status casing
df["order_status"] = df["order_status"].str.title()
df["payment_status"] = df["payment_status"].str.title()
df["is_test_order"] = df["is_test_order"].str.lower().map({"yes": True, "no": False})

df["promised_days"] = pd.to_numeric(df["promised_days"], errors="coerce")
df["order_value"] = pd.to_numeric(df["order_value"], errors="coerce")

# 3. De-duplicate: keep the most recently updated record per order_id
#    (O1002 has two versions; O1006 is an exact duplicate)
rows_before = len(df)
df = (df.sort_values(["order_id", "updated_at"])
        .drop_duplicates(subset="order_id", keep="last")
        .reset_index(drop=True))
print(f"Duplicates removed: {rows_before - len(df)}  ->  {len(df)} unique orders\n")

# ---------------------------------------------------------------------------
# 4. Metric calculation
# ---------------------------------------------------------------------------
df["actual_transit_days"] = (df["delivered_at"] - df["shipped_at"]).dt.days
df["delivery_status"] = df.apply(
    lambda r: ("On Time" if r["actual_transit_days"] <= r["promised_days"] else "Late")
    if pd.notna(r["actual_transit_days"]) else None,
    axis=1,
)

# ---------------------------------------------------------------------------
# 5. Eligibility rules (first failing rule is recorded as the exclusion reason)
# ---------------------------------------------------------------------------
def exclusion_reason(r):
    if r["is_test_order"]:
        return "Test order"
    if r["order_status"] != "Delivered" or pd.isna(r["delivered_at"]):
        return "Not delivered"
    if not (r["delivered_at"].year == 2026 and r["delivered_at"].month == 5):
        return "Delivered outside May 2026"
    if pd.isna(r["shipped_at"]) or r["actual_transit_days"] < 0:
        return "Invalid ship/delivery dates"
    if pd.isna(r["promised_days"]) or r["promised_days"] <= 0:
        return "Invalid promised_days"
    return "Eligible"

df["eligibility"] = df.apply(exclusion_reason, axis=1)

audit_cols = ["order_id", "courier", "order_status", "shipped_at", "delivered_at",
              "promised_days", "actual_transit_days", "delivery_status", "eligibility"]
print("Order-level audit trail:")
print(df[audit_cols].to_string(index=False), "\n")

eligible = df[df["eligibility"] == "Eligible"].copy()

# 6. Courier summary (required output)
summary = (eligible.groupby("courier")
           .agg(eligible_orders=("order_id", "count"),
                on_time_orders=("delivery_status", lambda s: (s == "On Time").sum()))
           .reset_index())
summary["on_time_rate"] = (summary["on_time_orders"] / summary["eligible_orders"]).round(2)
summary = summary.sort_values(["on_time_rate", "eligible_orders"],
                              ascending=[False, False]).reset_index(drop=True)

print("=== Courier on-time summary (orders delivered in May 2026) ===")
print(summary.to_string(index=False), "\n")

overall = summary["on_time_orders"].sum() / summary["eligible_orders"].sum()
print(f"Overall on-time rate: {overall:.2f}\n")

summary.to_csv(OUT_DIR / "courier_on_time_summary.csv", index=False)
df.to_csv(OUT_DIR / "cleaned_orders_with_eligibility.csv", index=False)

# 7. Visualisations
YELLOW, BROWN, GREY, BLUE ="#d9d924", "#ea1515dc", "#9e9e9eff", "#1565c0"

# Chart 1: on-time rate by courier
fig, ax = plt.subplots(figsize=(7, 4.5))
bars = ax.bar(summary["courier"], summary["on_time_rate"],
              color=[YELLOW if r >= 0.8 else BROWN for r in summary["on_time_rate"]])
for b, (_, r) in zip(bars, summary.iterrows()):
    ax.text(b.get_x() + b.get_width() / 2, b.get_height() + 0.02,
            f"{r.on_time_rate:.0%}\n({r.on_time_orders}/{r.eligible_orders})",
            ha="center", va="bottom", fontsize=10)
ax.axhline(overall, color=GREY, ls="--", lw=1)
ax.text(len(summary) - 0.5, overall + 0.02, f"Overall {overall:.0%}",
        ha="right", color="#555", fontsize=9)
ax.set_ylim(0, 1.25)
ax.set_ylabel("On-time rate")
ax.set_title("On-time delivery rate by courier (May 2026)")
ax.spines[["top", "right"]].set_visible(False)
fig.tight_layout()
fig.savefig(OUT_DIR / "chart1_on_time_rate_by_courier.png", dpi=150)
plt.close(fig)

# Chart 2: actual vs promised transit days per eligible order
e = eligible.sort_values("courier")
x = range(len(e))
fig, ax = plt.subplots(figsize=(7, 4.5))
ax.bar([i - 0.2 for i in x], e["promised_days"], width=0.4, color=GREY, label="Promised days")
ax.bar([i + 0.2 for i in x], e["actual_transit_days"], width=0.4,
       color=[YELLOW if s == "On Time" else BROWN for s in e["delivery_status"]],
       label="Actual transit days")
ax.set_xticks(list(x))
ax.set_xticklabels([f"{o}\n{c}" for o, c in zip(e["order_id"], e["courier"])])
ax.set_ylabel("Days")
ax.set_title("Actual vs promised transit days (green = on time, red = late)")
ax.legend(frameon=False)
ax.spines[["top", "right"]].set_visible(False)
fig.tight_layout()
fig.savefig(OUT_DIR / "chart2_actual_vs_promised_days.png", dpi=150)
plt.close(fig)

# Chart 3: data-quality funnel – why records were excluded
reasons = df["eligibility"].value_counts()
funnel = pd.Series({
    "Raw rows": len(raw),
    "Duplicates": rows_before - len(df),
    **{k: v for k, v in reasons.items() if k != "Eligible"},
    "Eligible": reasons.get("Eligible", 0),
})
fig, ax = plt.subplots(figsize=(7, 4.5))
colors = [BLUE] + [BROWN] * (len(funnel) - 2) + [YELLOW]
ax.barh(funnel.index[::-1], funnel.values[::-1], color=colors[::-1])
for i, v in enumerate(funnel.values[::-1]):
    ax.text(v + 0.1, i, str(v), va="center")
ax.set_xlabel("Rows / orders")
ax.set_title("From raw data to eligible orders: exclusion reasons")
ax.spines[["top", "right"]].set_visible(False)
fig.tight_layout()
fig.savefig(OUT_DIR / "chart3_data_quality_funnel.png", dpi=150)
plt.close(fig)

print(f"Charts and CSVs saved to: {OUT_DIR}")
