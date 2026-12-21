# UPI Growth, Concentration & App Strategy

Mihir Batta · B.Tech CSE, PEC Chandigarh · December 2026 · [github.com/mihirbatta/upi-causal-analytics](https://github.com/mihirbatta/upi-causal-analytics)

## 01 Motive

- **Deadline:** NPCI's 30% UPI app market share cap takes effect on December 31, 2026.
- **Core questions:** Using real NPCI data plus calibrated simulations, I test whether volume growth is slowing, whether PhonePe and Google Pay drop below 30% on their own, and what keeps users paying on an app.

## 02 Method

- **Real NPCI data (Charts 1–5):** 68 complete monthly macro records (Apr 2021–Nov 2026, calendar-day normalized, partial Dec 2026 excluded) and 24 monthly app share files (Dec 2024–Nov 2026).
- **Calibrated A/B simulation (Charts 6–7):** 15,000 simulated active UPI users over 10 weeks, anchored to the real INR 1,260 payment average, comparing Cashback vs. Credit on UPI against Control (baseline regression adjusts for minor random group differences).
- **Calibrated choice survey (Chart 8):** 1,200 simulated users across 9,600 head-to-head choice tasks; every model is cross-checked independently in both Python and R.

## 03 Key Results

- **Growth is maturing (real NPCI data):** Daily volume grew 9.4× to 823.8M/day; actual Nov 2026 growth eased to **+20.8% YoY**, and a curved slowing trend fits 68 months cleanly (**R² = 0.998** vs. 0.959 constant).
- **Everyday payments dominate (real NPCI data):** Average payment value fell **32.6%** to **INR 1,260** (R² = 0.982), driven by smaller retail transactions.
- **30% cap hits top apps unevenly (real NPCI data):** Monthly HHI dropped **623 pts** to **3,157.5** as PhonePe + Google Pay dipped below 80% in Apr 2026 (**77.0%** in Nov 2026); on current linear trends, Google Pay (**32.0%**) crosses 30% around **Jul 2027**, while PhonePe (**45.4%**) stays above 30% for over a decade (~**May 2039**).
- **Credit sticks longer than cashback (calibrated simulation):** Cashback lifted 4-week transactions **+6.4%** (**31% kept** in Weeks 5–6; illustrative cost ~INR 50/extra txn), while Credit on UPI lifted >INR 2,000 spend **+30.9%** (**71% kept**; self-funding under an illustrative 0.40% yield).
- **Reliability beats pure cashback 2.3× (calibrated simulation):** Reliability carried **39.0%** weight; in head-to-head choices vs. a single current app (not national share), a balanced offer (**1% cashback, 0.2% failures, Credit on UPI, 1-tap**) won **74.8%** vs. **32.7%** for 2% cashback alone.

## 04 Verification

Full code, deterministic data files, automated tests, and technical checks (including serial-correlation robustness) live in `scripts/`, `tests/verify_repo.py`, and `DECISIONS.md` on [github.com/mihirbatta/upi-causal-analytics](https://github.com/mihirbatta/upi-causal-analytics).
