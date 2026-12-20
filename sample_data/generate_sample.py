"""Generate a realistic sample sales dataset for testing.

Run:  python sample_data/generate_sample.py
Output: sample_data/sales_sample.csv
"""
import random
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

random.seed(42)

REGIONS = ["North", "South", "East", "West"]
PRODUCTS = [
    ("Aurora Headphones", "Electronics"),
    ("Nebula Smartwatch", "Electronics"),
    ("Vertex Laptop", "Electronics"),
    ("Pulse Earbuds", "Electronics"),
    ("Terra Water Bottle", "Home"),
    ("Summit Backpack", "Outdoor"),
    ("Drift Yoga Mat", "Fitness"),
    ("Comet Desk Lamp", "Home"),
]
BASE_PRICE = {
    "Aurora Headphones": 129.99, "Nebula Smartwatch": 249.99, "Vertex Laptop": 999.99,
    "Pulse Earbuds": 79.99, "Terra Water Bottle": 24.99, "Summit Backpack": 89.99,
    "Drift Yoga Mat": 39.99, "Comet Desk Lamp": 34.99,
}

rows = []
start = date(2024, 1, 1)
for i in range(1200):
    d = start + timedelta(days=random.randint(0, 364))
    product, category = random.choice(PRODUCTS)
    region = random.choice(REGIONS)
    qty = random.choices([1, 2, 3, 4, 5], weights=[50, 25, 12, 8, 5])[0]
    unit_price = BASE_PRICE[product] * random.uniform(0.9, 1.15)
    discount = random.choice([0, 0, 0, 5, 10])
    revenue = round(qty * unit_price * (1 - discount / 100), 2)
    cost = round(revenue * random.uniform(0.55, 0.75), 2)
    profit = round(revenue - cost, 2)
    rows.append({
        "order_date": d.isoformat(),
        "region": region,
        "product": product,
        "category": category,
        "customer_id": f"C{random.randint(1000, 1999)}",
        "quantity": qty,
        "unit_price": round(unit_price, 2),
        "discount_pct": discount,
        "revenue": revenue,
        "cost": cost,
        "profit": profit,
    })

df = pd.DataFrame(rows).sort_values("order_date")
# sprinkle a few missing values to exercise data-quality paths
mask = df.sample(frac=0.01, random_state=1).index
df.loc[mask[:10], "region"] = None
out = Path(__file__).parent / "sales_sample.csv"
df.to_csv(out, index=False)
print(f"Wrote {out} ({len(df)} rows, {len(df.columns)} cols)")
