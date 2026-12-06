# Phase 8: Advanced Evidence Jury Architecture

> **Critical Scientific Invariant:**  
> *"The jury provides structured corroboration and conflict detection; it is not itself a calibrated correctness predictor."*  
> Phase 8 introduces multi-perspective deliberative evidence collection without replacing or altering the deterministic safety boundaries, frozen calibrators, or decision thresholds established in Phases 1–7.

---

## 1. Motivation & Research Objective

In automated patch verification, reliance on a single monolithic model or a single heuristic layer introduces systemic risks:
1. **Model Blindspots**: An individual LLM view may miss unhandled edge cases, subtle concurrency hazards, or implicit invariants.
2. **False Assurance from Tests**: A CI test suite passing (`PASS`) does not guarantee semantic correctness—patches frequently overfit to existing test cases while introducing regressions in untested behaviors.
3. **Ungrounded Hallucinations**: Complex neural models often generate authoritative-sounding reasoning citing imaginary code semantics or non-existent constraints.

Phase 8 addresses these gaps by establishing an **Evidence Jury Layer** that:
- Deploys **role-specialized verification agents** with distinct adversarial lenses.
- Audits and enforces strict **evidence grounding** (marking ungrounded assertions as `UNSUPPORTED`).
- Systematically surfaces **structured evidence conflicts** across 6 explicit categories.
- Feeds structured deliberations into **Tier 3 of Phase 7 Cost-Aware Escalation** and **Phase 6 Selective Classification** without mutating calibrated probabilities or decision boundaries.

```mermaid
flowchart TD
    subgraph Evidence Collection [Phase 1-3 Ingestion & Retrieval]
        PD[Patch Diff & Widening]
        RC[Repository Context Chunks]
        CI[CI Execution Adapter]
    end

    subgraph Phase 8 Evidence Jury [Role-Specialized Deliberation]
        PI[Patch Intent Agent]
        CA[Correctness Agent]
        OA[Overfitting Agent]
        EA[Edge Case Agent]
        GA[Evidence Grounding Agent]
    end

    subgraph Deliberation Analysis [Deterministic Aggregation]
        AG[Jury Aggregator: Consensus Metrics]
        CD[Conflict Detector: 6 Conflict Classes]
        JR[Structured Jury Report]
    end

    subgraph Decision Engine [Frozen Phase 5-7 Governance]
        P7[Phase 7 Escalation / Tier 3 Resolution]
        P6[Phase 6 Calibrated Decision Policy]
    end

    PD --> PI & CA & OA & EA
    RC --> CA & OA & EA
    CI --> CA & CD
    PI & CA & OA & EA --> GA
    GA --> AG & CD
    AG & CD --> JR
    JR --> P7 --> P6
```

---

## 2. Evidence Roles

The Phase 8 Evidence Jury is composed of five role-specialized agents:

| Role | Class | Analytical Objective | Deterministic Fallback Invariant |
| :--- | :--- | :--- | :--- |
| **`PATCH_INTENT`** | `PatchIntentAgent` | Identifies behavioral shifts, affected classes/functions, and contract assumptions. | Inspects diff additions/deletions and AST symbol deltas. |
| **`CORRECTNESS`** | `CorrectnessAgent` | Evaluates semantic consistency with intent and identifies potential regressions. Must cite evidence chunks. | Cites retrieved repository chunks; flags missing context if unretrieved. |
| **`OVERFITTING`** | `OverfittingAgent` | Evaluates test-case coupling. Explicitly distinguishes `TEST_SPECIFIC_CONSTANT` from legitimate regression/boundary tests. | Audits diff for hardcoded constants vs defensive guards or test additions. |
| **`EDGE_CASE`** | `EdgeCaseAgent` | Evaluates boundary conditions: null/empty states, bounds checking, exceptions, resource safety. | Audits diff for null guards, size checks, indexing, and division operations. |
| **`EVIDENCE_GROUNDING`** | `EvidenceGroundingAgent` | Audits all claims against the repository evidence pool. Marks ungrounded claims as `UNSUPPORTED`. | Deterministic lexical and reference verification against active chunks. |

---

## 3. Strict Output Schema

Every jury member outputs structured, auditable data conforming to `JuryOpinion` and `Claim`.

### `Claim` Data Model
```python
@dataclass(frozen=True)
class Claim:
    text: str
    evidence_refs: list[str] = field(default_factory=list)
    support_level: SupportLevel = SupportLevel.UNSUPPORTED
```

- **`DIRECT`**: Claim directly quotes or aligns with cited repository artifacts or diff lines.
- **`INDIRECT`**: Architectural inference supported by cited chunk context.
- **`UNSUPPORTED`**: Speculative claim lacking evidence references or citing phantom chunk IDs.

### `JuryOpinion` Data Model
```python
@dataclass(frozen=True)
class JuryOpinion:
    role: JuryRole
    verdict_signal: VerdictSignal       # SUPPORT | OPPOSE | UNCERTAIN
    confidence: float                   # Subjective score [0, 1] — NOT P(correct)
    claims: list[Claim]
    evidence_refs: list[str]
    uncertainties: list[str]
    assumptions: list[str]
    reasoning_summary: str
    is_fallback: bool = False
    tokens_used: int = 0
    latency_ms: float = 0.0
    model_name: str = ""
    estimated_cost: float | None = None
    cost_status: str = "UNKNOWN"
```

> [!CAUTION]
> **Confidence Score Invariant**: `confidence` is a subjective model confidence score. It is **never** treated as a calibrated correctness probability $P(\text{correct})$, and agent confidences are **never multiplied**.

---

## 4. Conflict Taxonomy

Phase 8 classifies conflicts into six structured categories, each with defined severity and escalation actions:

| Conflict Type | Description | Trigger Condition | Severity | Recommended Action |
| :--- | :--- | :--- | :---: | :--- |
| **`JURY_CONFLICT`** | Substantial opposition between jury opinions | Supporting and opposing agents both present ($\ge 20\%$ each) | `HIGH` | Escalate to Tier 3 deep inspection or preserve Phase 6 abstention. |
| **`EVIDENCE_CONFLICT`** | Contradictory interpretation of same artifact | Supporting and opposing agents cite identical repository chunks | `HIGH` | Inspect cited repository chunks for subtle invariant violations. |
| **`GROUNDING_GAP`** | Claims ungrounded in repository evidence | $\ge 25\%$ of claims lack verified repository evidence backing | `MEDIUM` / `HIGH` | Query targeted repository chunks to corroborate unsupported claims. |
| **`OVERFITTING_CONFLICT`** | Heuristic flag vs legitimate boundary fix | Overfitting flags suspicion while intent/correctness proves legitimate boundary fix | `MEDIUM` | Perform manual inspection to distinguish `TEST_SPECIFIC_CONSTANT` from regression test. |
| **`CI_JURY_CONFLICT`** | CI says `PASS` but jury identifies semantic defect | CI passed cleanly, but Correctness or EdgeCase agent detects unhandled risk | `HIGH` | Do not blindly trust CI PASS; synthesize targeted edge-case tests. |
| **`NO_EVIDENCE`** | Zero repository chunks available | Evaluation executed with zero context chunks or zero coverage | `HIGH` | Execute wider context retrieval or abstain under `MODALITY_GAP`. |

---

## 5. Consensus & Deterministic Aggregation

The jury consensus is computed deterministically by `JuryAggregator`:

$$\text{support\_ratio} = \frac{N_{\text{SUPPORT}}}{N_{\text{total}}}, \quad \text{oppose\_ratio} = \frac{N_{\text{OPPOSE}}}{N_{\text{total}}}, \quad \text{uncertain\_ratio} = \frac{N_{\text{UNCERTAIN}}}{N_{\text{total}}}$$

$$\text{role\_agreement\_ratio} = \frac{\max(N_{\text{SUPPORT}}, N_{\text{OPPOSE}})}{N_{\text{SUPPORT}} + N_{\text{OPPOSE}}} \quad (\text{for decisive opinions})$$

$$\text{unsupported\_claim\_ratio} = \frac{N_{\text{UNSUPPORTED claims}}}{N_{\text{total claims}}}$$

$$\text{evidence\_coverage} = \frac{|\text{cited chunks} \cap \text{available chunks}|}{|\text{available chunks}|}$$

### Summary Signal Rules:
1. **HIGH Severity Conflict Present**: Summary signal is strictly `UNCERTAIN` (`Jury consensus blocked by HIGH severity conflict`).
2. **Unanimous / Strong Support ($\ge 60\%$ Support, $0\%$ Oppose)**: Summary signal is `SUPPORT`.
3. **Strong Opposition ($\ge 60\%$ Oppose, $0\%$ Support)**: Summary signal is `OPPOSE`.
4. **Otherwise**: Summary signal is `UNCERTAIN`.

---

## 6. Integration with Phase 6 & Phase 7

### Phase 6 Selective Classification Compatibility
- The jury is an evidence corroboration layer, not a decision authority.
- The jury **never** issues `PatchVerdict.ACCEPT` or `PatchVerdict.REJECT`.
- When a `HIGH` severity conflict is identified (e.g. `CI_JURY_CONFLICT` or `EVIDENCE_CONFLICT`), Phase 6 activates its structural override:
  $$\text{Structural Trigger Fired} \implies \text{verdict} = \text{ABSTAIN}, \quad \text{reason} = \text{AbstentionReason.EVIDENCE\_CONFLICT}$$
- When `NO_EVIDENCE` or `GROUNDING_GAP` dominates, Phase 6 activates `AbstentionReason.MODALITY_GAP`.

### Phase 7 Cost-Aware Escalation (Tier 3) Compatibility
- `EvidenceJuryEngine` serves as the primary verification provider for **Tier 3 (Deep Semantic Verification)**.
- If Tier 1 or Tier 2 verification results in an ambiguous classification (`ABSTAIN`), Phase 7 escalates to Tier 3, executing multi-view jury deliberation.
- The jury respects `budget_cap_usd` from Phase 7. If the per-patch budget is exhausted during deliberation, execution halts gracefully, returning a valid partial report with `budget_exhausted = True`.

---

## 7. Cost & Reproducibility Control

### Run Ledger V2 Cost Accounting
- Integrated with `compute_verified_cost` from `pinocchio.common.run_ledger`.
- Official providers with verified rate cards (e.g. OpenAI `gpt-4o-mini`, `gpt-4o`) yield `CostStatus.VERIFIED`.
- Unknown models, open-source weights, and router free-tiers yield `CostStatus.UNKNOWN` with `usd_cost = None`.
- **No pricing is ever invented**.

### Provenance Audit Trail
Every jury run produces an immutable `JuryRunProvenance`:
- `run_id`: Unique deterministic run identifier.
- `patch_hash`: SHA-256 fingerprint of the unified diff.
- `timestamp_utc`: ISO 8601 UTC execution timestamp.
- `requested_model` and `actual_model`.
- `provider`: Provider identifier.
- `evidence_ids`: Sorted list of available repository chunk keys.
- `deterministic_seed`: Seed for reproducible evaluation.
- `budget_cap_usd` and `budget_exhausted`.

---

## 8. Empirical Evaluation & Controlled Results

A controlled evaluation was executed across 6 benchmark verification scenarios (`scripts/evaluate_evidence_jury.py`):

| Scenario | Summary Signal | Detected Conflicts | High Severity | Recommended Escalation | Agreement | Coverage |
| :--- | :---: | :--- | :---: | :---: | :---: | :---: |
| `clean_general_fix` | **SUPPORT** | None | NO | NO | 1.00 | 1.00 |
| `hardcoded_test_constant` | **UNCERTAIN** | `JURY_CONFLICT`, `OVERFITTING_CONFLICT` | **YES** | **YES** | 0.80 | 1.00 |
| `ci_pass_unhandled_edge_case` | **UNCERTAIN** | `CI_JURY_CONFLICT` | **YES** | **YES** | 1.00 | 1.00 |
| `contradictory_evidence_interpretation` | **SUPPORT** | None | NO | NO | 1.00 | 1.00 |
| `isolated_ungrounded_patch` | **UNCERTAIN** | `NO_EVIDENCE` | **YES** | **YES** | 1.00 | 0.00 |
| `regression_test_accompanied_fix` | **SUPPORT** | None | NO | NO | 1.00 | 1.00 |

### Summary Findings:
- **Conflict Detection Rate**: $50.0\%$ (3 of 6 scenarios surfaced explicit conflicts).
- **High Severity Conflict Rate**: $50.0\%$.
- **Mean Role Agreement**: $0.967$.
- **Mean Evidence Coverage**: $0.833$.
- **Unsupported Claim Rate**: $0.033$.

---

## 9. Known Limitations

1. **Non-Executable Semantic Verification**: The jury reasons about code invariants, boundary conditions, and contracts based on retrieved context; it does not execute full formal program proofs.
2. **Retrieval Boundary Dependency**: If crucial code paths are omitted during Phase 2 retrieval, the jury's correctness agent will identify a grounding gap rather than synthesizing missing code.
3. **Subjective Confidences**: Model confidences reflect internal model certainty, not calibrated frequentist probabilities.
4. **No Code Generation**: The jury does not perform autonomous code repair or patch generation.
