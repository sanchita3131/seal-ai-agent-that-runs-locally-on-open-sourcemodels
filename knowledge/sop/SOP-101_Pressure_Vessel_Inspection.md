# SOP-101 — External Inspection & Fitness-for-Service of Pressure Vessels

**Document:** SOP-101 | Rev 7 | Effective 2026-03-01
**Owner:** Chief Engineer — Inspection & Integrity
**Scope:** Routine external and internal inspection of static pressure vessels at
Site KS and Division 2 fabrication yard.

## 1. Purpose
Define the inspection workflow, acceptance criteria and documentation chain for
pressure vessels so findings are captured consistently and risk is classified
correctly.

## 2. Definitions
- **Corrosion Under Insulation (CUI)** — external corrosion of vessel wall beneath
  thermal insulation. Prime degradation mode above 50 °C service.
- **Remaining wall thickness (t_rem)** — measured minimum thickness.
- **CML** — corrosion monitoring location.
- **Fitness-for-service (FFS)** — API 579 assessment route for defects.

## 3. Procedure
1. **Plan**: select vessels from the risk-based inspection (RBI) matrix. Confirm
   isolation, blinding and work permit (PTW) prior to exposure.
2. **Prepare**: remove insulation at designated CMLs; clean surface to bare metal
   (SSPC-SP6 minimum) before ultrasonic thickness (UT) readings.
3. **Measure**: take ≥5 UT readings per CML; record location, t_rem, original
   thickness t_orig and design minimum t_min.
4. **Assess**:
   - If `t_rem >= t_min`: acceptable — record, schedule re-inspection per RBI.
   - If `t_rem < t_min` but local: perform FFS per API 579 and raise an **Approval
     Note** proposing repair/replacement, insulation renewal and CUI mitigation.
   - Generalised thinning below t_min: **do not defer** — flag Critical.
5. **Report**: complete Inspection Report `IR-<asset>-<seq>` with sketch, UT
   readings table, photographs, and recommendation code.
6. **Close-out**: upload report to EDMS; issue follow-up Approval Note where a
   repair or deferral is required.

## 4. Finding Classification
| Code | Meaning | Example |
|---|---|---|
| **Cat-A** | No action beyond routine | Uniform minor loss, > t_min |
| **Cat-B** | Repair/action required but can be planned in the next turnaround | Local pitting with FFS margin |
| **Cat-C** | Immediate action; may require unit shutdown or online repair permit | t_rem < t_min at a CML, active leak, severe CUI |

## 5. Key reference data
- Typical design minimum thickness for V-203 service (Secondary Reformer Feed
  Preheater, SA-516 Gr.70): **t_min = 7.0 mm** at CMLs N4, N7, and shell mid-wall.
- Insulation type on V-203: cellular glass, age ~9 years; known historical water
  ingress at nozzle N7 penetration.

## 6. Related documents
- SOP-202 (Approval Notes), API 579, MPL-CYBER-007.
