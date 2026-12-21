# UPI Growth, Concentration & App Strategy: Short Research Note

Mihir Batta (B.Tech CSE, PEC Chandigarh) | December 2026 | [github.com/mihirbatta/upi-causal-analytics](https://github.com/mihirbatta/upi-causal-analytics)

## 1. Motive

- NPCI set a 30% market share cap for UPI apps with a December 31, 2026 deadline.
- I combined official NPCI transaction data with calibrated simulations to test whether growth is slowing, whether PhonePe and Google Pay cross 30% organically, and what actually wins repeat users.

## 2. What I Built

- **Real NPCI data audit:** 68 complete monthly macro records (April 2021–November 2026, calendar-day normalized, partial December 2026 excluded) and 24 monthly app share files (December 2024–November 2026).
- **Simulated 3-arm A/B experiment:** 15,000 active UPI users tracked across 10 weeks, anchored to the real INR 1,260 average payment size, testing Cashback vs. Credit on UPI against Control.
- **Simulated feature preference study:** 1,200 users completing 9,600 choice tasks comparing reliability, cashback, Credit on UPI, and checkout speed; every model is cross-checked in both Python and R.

## 3. Key Results

- **Volume growth is slowing:** daily volume grew 9.4x to 823.8M/day (+20.8% YoY in Nov 2026), and a curved slowing trend fits far better than constant growth (R² = 0.998 vs. 0.959).
- **Payments are smaller:** average ticket size fell 32.6% to INR 1,260 (R² = 0.982), showing that everyday low-value retail payments drive UPI scale.
- **The 30% cap hits top apps unevenly:** monthly HHI fell 623 points to 3,158 and PhonePe + Google Pay dipped below 80% in April 2026 (77.0% in Nov 2026); on current trends, Google Pay (32.0%) crosses 30% around July 2027, while PhonePe (45.4%) stays above 30% until around May 2039.
- **Cashback fades; Credit on UPI sticks:** in the A/B test, Cashback lifted total transactions +6.4% (31% kept after offers stopped), while Credit on UPI lifted high-value spend (> INR 2,000) +30.9% with 71% kept in Weeks 5–6.
- **Reliability beats pure cashback 2.3x:** payment reliability led switching decisions (39.0% weight), and a balanced offer (1% cashback, 0.2% failures, Credit on UPI, 1-tap speed) won 74.8% vs. 32.7% for a 2% cashback-only offer.

## 4. Verification

All scripts, automated end-to-end checks, and technical assumptions live in `scripts/`, `tests/verify_repo.py`, and `DECISIONS.md` at [github.com/mihirbatta/upi-causal-analytics](https://github.com/mihirbatta/upi-causal-analytics).
