# Module: Evidence Jury, Calibration & Decision Policy

- **Files:**
  - `PINOCCHIO/src/pinocchio/jury/engine.py` (`EvidenceJuryEngine`)
  - `PINOCCHIO/src/pinocchio/calibration/`
  - `PINOCCHIO/src/pinocchio/decision/policy.py` (`DecisionPolicy`)
- **Behavior:**
  - In the full-stack platform (`services.py`), `EvidenceJuryEngine` runs offline (`llm_callable=None`, `actual_model="deterministic_rule_engine"`) across 5 jury roles over the Stage 5 `evidence_pool`.
  - Produces `JuryOpinion` records (`verdict_signal`, `confidence`, `reasoning_summary`) and calibrated `p_correct` mapped to `ACCEPT`, `REJECT`, or `ABSTAIN` (`tau_low=0.40`, `tau_high=0.70`).
