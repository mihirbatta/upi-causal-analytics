# UPI Growth & App Concentration: Short Research Note

Mihir Batta (B.Tech CSE, PEC Chandigarh) | December 2026 | [github.com/mihirbatta/upi-causal-analytics](https://github.com/mihirbatta/upi-causal-analytics)

## 1. Motive

- NPCI set a 30% market share cap for UPI apps with a December 31, 2026 deadline.
- I pulled official NPCI data to check two questions: is UPI volume growth slowing down, and are PhonePe and Google Pay moving under 30% on their own?

## 2. What I Did

- Collected 68 complete monthly NPCI records (April 2021 through November 2026) and 24 monthly app share files (December 2024 through November 2026).
- Divided monthly totals by exact calendar days to fix 28-day February dips, and excluded partial December 2026 data (only 16 days recorded).
- Ran every regression in both Python and R to verify identical results.

## 3. Key Results

- **Volume growth is slowing:** daily UPI volume grew 9.4x to 823.8M transactions/day (+20.8% YoY in Nov 2026), and a curved slowing trend fits far better than constant growth (R² = 0.998).
- **Payments are getting smaller:** average transaction size fell 32.6% to INR 1,260 (R² = 0.982), showing that low-value everyday retail payments drive most volume.
- **Market concentration is dropping slowly:** monthly HHI fell 623 points to 3,158, and PhonePe plus Google Pay combined share dipped below 80% in April 2026 (77.0% in Nov 2026) as Navi (5.1%) and Paytm (8.0%) gained share.
- **The 30% cap affects top apps unevenly:** on current linear trends, Google Pay (32.0%) crosses 30% around July 2027, while PhonePe (45.4%) stays well above 30% for over a decade unless market dynamics shift.

## 4. Next Step

- Build a simulated user-level A/B test in Python and R anchored to these real NPCI averages (INR 1,260 ticket size).
- Test whether small cashback nudges or Credit on UPI prompts raise repeat merchant transactions, using clean randomization checks, sample size calculations, and baseline-controlled comparisons.

*Full code, processed tables, and technical validation checks are in `scripts/` and `DECISIONS.md` on [github.com/mihirbatta/upi-causal-analytics](https://github.com/mihirbatta/upi-causal-analytics).*
