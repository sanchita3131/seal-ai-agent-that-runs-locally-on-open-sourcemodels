# SOP-410 — Change Management for Internal Engineering Tools & Scripts

**Document:** SOP-410 | Rev 2 | Effective 2026-06-20
**Owner:** Engineering Digital Services

## 1. Purpose
Govern how small internal tools, scripts and data-processing utilities built for
engineering use are versioned, tested and released, so that calculations
supporting safety decisions are traceable.

## 2. Rules for SEAL-generated code
1. Every script produced by SEAL must run inside the **local sandbox** and pass a
   provided test/verification before it may be handed to a user.
2. Scripts must read and write only files under the authorised workspace
   directories; any attempt to open a network socket is blocked and logged.
3. Outputs of engineering significance must be saved to an xlsx/csv with a header
   row, a revision/date cell and the source data files used.
4. A short `// purpose & inputs` header comment is mandatory so a future reader
   can re-verify.
5. Sensitive business or process data appearing in scripts stays on-premises;
   nothing is transmitted externally.

## 3. Release levels
- **Level 1 — Ad-hoc analysis**: review by the requesting engineer only.
- **Level 2 — Reusable tool**: review by Engineering Digital Services + owner.
- **Level 3 — Safety-relevant**: adds Chief Engineer sign-off.
