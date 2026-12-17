# Proposed bid test for Bangkok hotels near BTS

**Question:** Can a higher bid capture additional confirmed bookings without raising cost per booking? Synthetic term S02 recorded 35 confirmed bookings from 350 clicks and $700 spend over seven days, at $20 CPA.

| Element | Plan |
|---|---|
| Scope | Bangkok Hotel Search, Transit hotels ad group. Scope the test to the existing exact-match keyword for the transit-hotel query. |
| Change | Keep the current max CPC bid in control. Increase the treatment max CPC by **10%**. Keep the planned budget, targeting, ads, landing page, match type and booking definition fixed. |
| Assignment | Assign eligible users before the auction, 50/50, with mutually exclusive stable assignment. Check allocation against eligible assigned users where those counts are available. Check arm crossover with assignment and click IDs. Report exposure separately because the bid change can alter the number of auctions won. Investigate assignment imbalance or contamination before interpreting results. |
| Primary KPI | Arm-level spend divided by seven-day confirmed bookings under intention to treat. A **10% lower CPA** is the minimum worthwhile effect. At the synthetic $20 CPA baseline, that means $18 CPA. |
| Timing and precision | Enroll over six full weeks, then wait seven days for the final click cohorts to mature. Require at least 100 mature bookings per arm and estimate a user-level bootstrap confidence interval for the CPA ratio. Use historical variance and eligible traffic for a pre-launch precision simulation. The synthetic pace implies roughly 105 bookings per arm over six weeks, which may yield a wide interval. Treat low volume or poor precision as inconclusive. |

### Guardrails and decision

- **Stop early for cost or tracking.** Cap combined daily spend at **$120**. Pause treatment if combined spend crosses that cap or if checks detect systematic arm misassignment or duplicate booking attribution.
- **Protect booking volume.** Require treatment’s bookings per assigned user to reach at least **95% of control’s** at the fixed readout. This is a decision threshold.
- **Roll out** when observed CPA improves by at least 10%, a 95% interval excludes zero improvement, and all guardrails pass. **Hold** when evidence or volume is insufficient. **Revert** if mature results show credible CPA deterioration or the booking-volume guardrail fails.

The bid change and its outcomes are a proposal. [Search case study and workbook](PAID_SEARCH_CASE_STUDY.md)
