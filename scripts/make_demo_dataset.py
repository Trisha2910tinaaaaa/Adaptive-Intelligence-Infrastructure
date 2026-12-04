"""Generate a SYNTHETIC customer-churn CSV for demonstrating dataset analysis.

The data is randomly generated with a planted rule (short tenure, or monthly contracts with many support
calls, churn). It is not real customer data and must not be presented as research results.

    python scripts/make_demo_dataset.py demo_churn_synthetic.csv --rows 500
"""
import argparse

import numpy as np
import pandas as pd


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--rows", type=int, default=500)
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()
    rng = np.random.default_rng(a.seed)
    n = a.rows
    df = pd.DataFrame({
        "customer_id": range(1, n + 1),
        "tenure_months": rng.integers(1, 72, n),
        "monthly_charges": rng.normal(70, 20, n).round(2),
        "contract": rng.choice(["monthly", "yearly", "two-year"], n, p=[0.5, 0.3, 0.2]),
        "payment_method": rng.choice(["card", "upi", "bank_transfer"], n),
        "support_calls": rng.poisson(2, n),
    })
    risk = (df.tenure_months < 6) | ((df.contract == "monthly") & (df.support_calls > 2))
    df["churn"] = np.where(risk ^ (rng.random(n) < 0.05), "yes", "no")   # 5% label noise
    df.to_csv(a.out, index=False)
    print(f"Wrote {n} synthetic rows to {a.out}")


if __name__ == "__main__":
    main()
