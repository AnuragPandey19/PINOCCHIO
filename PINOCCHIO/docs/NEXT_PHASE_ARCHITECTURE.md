# PINOCCHIO Next-Phase Architecture Specification (Steps 4 & Beyond)

> **Document Status:** Architectural Design & Staged Engineering Roadmap  
> **Pre-requisite:** Steps 1–3 Baseline Frozen & Stabilized  
> **Test Suite State:** 203 tests passing after latest test suite sync (`test_llm_client_retry_on_429`); baseline prior to this audit was 202.  
> **Guiding Principle:** Research-grounded, staged progression avoiding premature multi-agent complexity.

---

## 1. Executive Overview

The research gap audit demonstrated that jumping directly from frozen Steps 1–3 into an unconstrained multi-agent jury (FURINA-style) without resolving foundational evidence representation, CI failure mechanics, and confidence calibration creates an unprincipled and uncalibrated system.

This document specifies the architecture for **Phase 4 and beyond**. It establishes a disciplined, staged implementation order prioritizing:
1. **P0 (Foundational Determinism):** Run ledger provenance, formal evidence schemas, containerized CI classification, and interpretable evidence fusion.
2. **P1 (Statistical Calibration):** Probabilistic confidence calibration, empirical threshold sweeps, dual-threshold selective abstention, and cost-aware model escalation.
3. **P2 (Rigorous Empirical Validation):** Gold-retrieval annotation protocols, context utility ablations, and large-scale repository-disjoint evaluation.
4. **P3 (Advanced Research Extensions):** Multi-agent debate juries, learned correctness models, and dynamic retrieval gating.

```text
┌─────────────────────────────────────────────────────────────────────────────┐
│                       CURRENT FROZEN BASELINE (Steps 1–3)                   │
│   Unified Diff ──► AST Scope Widening ──► Hybrid RAG ──► Pruned Context     │
└──────────────────────────────────────┬──────────────────────────────────────┘
                                       │
                                       ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                 STAGE 1 (P0): EVIDENCE LEDGER & CI ADAPTER                  │
│                                                                             │
│   ┌─────────────────────────────┐         ┌─────────────────────────────┐   │
│   │    Structured Evidence      │         │     CI Execution Adapter    │   │
│   │    - Static diff signals    │         │     - PASS / TEST_FAILURE   │   │
│   │    - Retrieved AST context  │         │     - BUILD / INFRA_FAILURE │   │
│   │    - LLM facet analysis     │         │     - TIMEOUT / DEP_FAILURE │   │
│   └──────────────┬──────────────┘         └──────────────┬──────────────┘   │
│                  └───────────────────────┬───────────────┘                  │
│                                          ▼                                  │
│   ┌─────────────────────────────────────────────────────────────────────┐   │
│   │                  P0 GROUNDED EVIDENCE FUSION (v1)                   │   │
│   │   Patch-Attributable CI Failure Check + Normalized Soft Score       │   │
│   └──────────────────────────────────────┬──────────────────────────────┘   │
└──────────────────────────────────────────┼──────────────────────────────────┘
                                           │
                                           ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                STAGE 2 (P1): STATISTICAL CONFIDENCE & ABSTENTION            │
│                                                                             │
│   ┌─────────────────────────────────────────────────────────────────────┐   │
│   │               Isotonic / Platt Calibration Layer                    │   │
│   │         Maps Evidence Vector ──► P(correct | Evidence)              │   │
│   └──────────────────────────────────────┬──────────────────────────────┘   │
│                                          │                                  │
│                        ┌─────────────────┴─────────────────┐                │
│                        ▼                                   ▼                │
│             P(correct) >= tau_high              P(correct) <= tau_low       │
│                        │                                   │                │
│                        ▼                                   ▼                │
│                  VERDICT: ACCEPT                     VERDICT: REJECT        │
│                        │                                   │                │
│                        └─────────────────┬─────────────────┘                │
│                                          │ tau_low < P < tau_high           │
│                                          ▼                                  │
│                                  VERDICT: ABSTAIN                           │
│                        (Escalate to Tier 2 / Request Human)                 │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Staged Implementation Roadmap

| Stage / Phase | Scope & Objective | Key Deliverables | Research Justification | Exit Criteria |
|---|---|---|---|---|
| **Phase 0** | **Scientific Safety & Audit** | `RESEARCH_GAP_AUDIT.md`, `KNOWN_LIMITATIONS.md` | Formalizes boundaries, prevents false claims | 203 tests passing, Ruff clean |
| **Phase 1** | **Step 1 Heuristic Bug Fixes** | `overfitting.py` signal deduplication | Williams et al., APCA Survey | Single pooled signal on compound guards |
| **Phase 1B** | **Defensive Return Handling** | `overfitting.py` defensive exemptions | False positive reduction | Legitimate guards not penalized |
| **Phase 2** | **Run Ledger V2** | `ledger.py` provenance, verified pricing | Bai et al., CigaR (cost tracking, provenance) | 100% run reconstruction from JSON |
| **Phase 3** | **CI Execution Adapter** | `ci_adapter.py`, failure classification | CI-Repair-Bench (separating infra from defect) | Unit tests passing on mock CI outputs |
| **Phase 4** | **Basic Evidence Fusion (v1)** | `fusion_engine.py` (Attributed CI + Soft Score) | FURINA, Williams et al. (interpretable baseline) | Ablation comparing rules vs weights |
| **Phase 5** | **Confidence Calibration** | `calibration.py`, Isotonic regression | Abstain and Validate, ComPass ($P(\text{correct})$) | ECE $< 0.08$, reliability diagrams |
| **Phase 6** | **Selective Abstention** | `abstention.py`, dual-threshold sweeping | Abstain and Validate (risk-coverage curve) | Swept $(\tau_{\text{low}}, \tau_{\text{high}})$ on validation set |
| **Phase 7** | **Cost-Aware Escalation** | `escalation.py`, Tier-1 $\to$ Tier-2 gating | CigaR, Bai et al. (Pareto cost-accuracy) | Cost savings $>40\%$ vs all-Tier-2 |
| **Phase 8** | **Retrieval Evaluation V2** | Target $N \approx 30-50$ repo-level gold benchmark | Repoformer, SWE-Pruner (rigorous retrieval) | Repo-level Recall@K & nDCG reported |
| **Phase 9** | **Pruning Utility Ablation** | Context utility vs. evidence loss | SWE-Pruner (task utility ablation) | Verification accuracy full vs pruned |
| **Phase 10** | **Disjoint Benchmark V2** | Target $N \approx 100-200$ unseen repository eval | Williams et al. (unbiased generalization) | Wilson 95% CIs reported |
| **Phase 11** | **Advanced Extensions** | Multi-agent jury, learned representations | FURINA, ComPass (exploratory scaling) | Outperforms Phase 4-6 baselines |

---

## 3. Evidence Fusion Architecture (v1 Specification)

### 3.1 Architectural Options Considered

| Fusion Approach | Description | Advantages | Disadvantages | Verdict for v1 |
|---|---|---|---|---|
| **Option A: Rule-Based Cascade** | Pure decision tree: IF CI fails $\to$ REJECT; ELSE IF diff flags $\to$ REJECT; ELSE ACCEPT. | Simple to write; zero training data required; fully transparent. | Brittle; cannot handle ambiguous evidence or conflicting soft signals; no probabilistic output. | **Rejected** (Too brittle). |
| **Option B: Pure Weighted Soft Sum** | Linear combination of all features mapped via sigmoid: $\sigma(\sum w_i x_i)$. | Produces continuous score; easily tuned via logistic regression. | Violates hard execution constraints: high soft score could override a genuine reproducible test regression. | **Rejected** (Violates CI ground truth). |
| **Option C: Verified Negative CI Evidence + Soft Evidence Score** | Two-tier evaluation: Verified patch-attributable test regressions trigger rejection; passing/clean/unattributed CI passes to calibrated soft evidence score. | Preserves physical reality of tests while allowing nuanced assessment of untested regressions. Disentangles flaky/environmental failures. | Requires semantic attribution for CI failures. | **RECOMMENDED FOR v1** |

### 3.2 Formal Specification of Recommended v1 Fusion Engine

The v1 fusion engine implements **Option C: Verified Negative CI Evidence with Normalized Soft Evidence Scoring**:

```text
                             INPUT EVIDENCE BUNDLE
                                       │
                                       ▼
                         ┌───────────────────────────┐
                         │   CI Execution Evidence   │
                         └─────────────┬─────────────┘
                                       │
               ┌───────────────────────┴───────────────────────┐
               ▼                                               ▼
   [Verified Patch-Attributable                  [CI = PASS / NO_CI / INFRA /
         TEST_FAILURE]                               Unattributed Failure]
               │                                               │
               ▼                                               ▼
      Decisive Negative                           Compute Soft Evidence Score
          Evidence                                (Heuristic Fusion Score,
       VERDICT: REJECT                               NOT a probability)
                                                               │
                                                               ▼
                                              Apply Calibration (Platt / Isotonic)
                                                               │
                                                               ▼
                                                   Calibrated P(correct | E)
                                                               │
                                       ┌───────────────────────┴───────────────────────┐
                                       ▼                       ▼                       ▼
                                P >= tau_high            tau_low < P < tau_high   P <= tau_low
                                       │                       │                       │
                                       ▼                       ▼                       ▼
                                VERDICT: ACCEPT         VERDICT: ABSTAIN        VERDICT: REJECT
```

#### Inputs & Features:
1. $E_{\text{CI}} \in \{\text{PASS}, \text{TEST\_FAILURE}, \text{BUILD\_FAILURE}, \text{TIMEOUT}, \text{INFRA\_FAILURE}, \text{DEP\_FAILURE}, \text{NONE}\}$ along with `attributable_to_patch: bool | UNKNOWN`.
2. $S_{\text{overfit}} \in [0.0, 1.0]$: Maximum severity among attributed static overfitting signals.
3. $S_{\text{retrieval}} \in [0.0, 1.0]$: Normalized mean reranker score of top-3 retrieved candidate chunks.
4. $S_{\text{llm\_edge}} \in [0.0, 1.0]$: Ratio of identified unhandled edge cases to total assumptions ($1.0 - \min(1.0, \frac{|\text{edge\_cases}|}{|\text{assumptions}| + 1})$).
5. $S_{\text{scope}} \in [0.0, 1.0]$: Syntactic scope containment ratio (fraction of patch references resolving within retrieved AST).

#### Soft Score Formulation:
$$\text{Soft\_Score} = w_{\text{overfit}} \cdot (1.0 - S_{\text{overfit}}) + w_{\text{retrieval}} \cdot S_{\text{retrieval}} + w_{\text{llm\_edge}} \cdot S_{\text{llm\_edge}} + w_{\text{scope}} \cdot S_{\text{scope}}$$
* **Default Initial Weights (Ablation Baseline):**
  - $w_{\text{overfit}} = 0.35$
  - $w_{\text{retrieval}} = 0.25$
  - $w_{\text{llm\_edge}} = 0.20$
  - $w_{\text{scope}} = 0.20$
  - $\sum w_i = 1.0$

> **Critical Semantic Distinction:** $\text{Soft\_Score}$ is an uncalibrated heuristic evidence score ($0.0 - 1.0$), **not a probability**. For example, $\text{Soft\_Score} = 0.82$ means *"the composite evidence score is 0.82"*; it does **not** mean *"there is an 82% probability the patch is correct."* Only after statistical calibration on held-out data may the output be termed $P(\text{correct} \mid E)$.

#### Conflict & Missing Evidence Handling:
* **Missing CI Evidence ($E_{\text{CI}} = \text{NONE}$):** Soft score is computed normally, but maximum achievable confidence is bounded by $\tau_{\text{high}}$ (forcing human review or escalation if soft evidence is not overwhelmingly positive).
* **Infrastructure Failure ($E_{\text{CI}} = \text{INFRA\_FAILURE}$):** CI signal is treated as neutral/missing; pipeline logs an infrastructure warning and does **not** penalize patch correctness.
* **Unattributed Test Failure:** If a test fails but attribution to patch lines is unverified (`attributable_to_patch = UNKNOWN`), the system treats it as strong cautionary evidence and forces `VERDICT: ABSTAIN`.
* **Conflicting Signals:** If $S_{\text{overfit}}$ is high ($>0.70$) but LLM reasoning is positive, the system flags `HIGH_EVIDENCE_DISPARITY` and forces `ABSTAIN`.

---

## 4. Confidence & Calibration Model

### 4.1 Definition of Final Confidence
Final verification confidence **must** mathematically represent:
$$\text{Confidence} \equiv P(\text{Patch is General Developer Fix} \mid \text{Evidence } E)$$
It is strictly prohibited from mirroring:
- LLM self-reported prompt confidence (e.g., $0.85$).
- Heuristic overfitting severity.
- Vector inner-product retrieval similarity.
- Unnormalized linear feature sums.

### 4.2 Calibration Methodology
1. **Calibration Dataset:** A dedicated, held-out validation split of historical patches with 0 repository overlap with the training/exploratory set.
2. **Technique:** Fit an **Isotonic Regression** (or Platt Scaling logistic mapping) transforming $\text{Soft\_Score} \to \hat{P} \in [0, 1]$.
3. **Statistical Metrics Reported:**
   - **Expected Calibration Error (ECE):**
     $$\text{ECE} = \sum_{m=1}^M \frac{|B_m|}{N} \left| \text{acc}(B_m) - \text{conf}(B_m) \right| \quad (\text{Target: } \text{ECE} < 0.08)$$
   - **Brier Score:** Mean squared error between predicted probability and binary ground truth:
     $$\text{Brier} = \frac{1}{N} \sum_{i=1}^N (\hat{P}_i - y_i)^2$$
   - **Reliability Diagram:** 10-bin plot of mean predicted probability versus actual empirical correctness.

### 4.3 Data-Driven Threshold Sweeping & Risk-Coverage Curve
Thresholds $\tau_{\text{low}}$ and $\tau_{\text{high}}$ will not be chosen intuitively. They will be determined via a sweep over validation data:
* **Sweep Grid:** $\tau_{\text{low}} \in [0.10, 0.40]$ (step $0.05$), $\tau_{\text{high}} \in [0.60, 0.90]$ (step $0.05$).
* **Objective:** Find $(\tau_{\text{low}}, \tau_{\text{high}})$ that achieves **Precision $\ge 90\%$** on decided instances while maintaining **Coverage $\ge 60\%$** ($\le 40\%$ abstention).
* **Deliverable:** Risk-Coverage Curve plotting Precision vs. Coverage.

---

## 5. CI Oracle & Failure Classification Specification

### 5.1 CI Outcome Classification Taxa

Execution results from local container or GitHub Actions runners are parsed into 7 mutually exclusive states:

```python
class CIExecutionStatus(StrEnum):
    PASS = "PASS"                           # All tests exited 0
    TEST_FAILURE = "TEST_FAILURE"           # Test assertion failed (AssertionError, etc.)
    BUILD_FAILURE = "BUILD_FAILURE"         # Compilation / syntax error (javac, py_compile)
    TIMEOUT = "TIMEOUT"                     # Test suite exceeded hard time limit
    INFRASTRUCTURE_FAILURE = "INFRA_FAIL"   # Docker crash, disk full, runner lost
    DEPENDENCY_FAILURE = "DEP_FAIL"         # pip/maven download failed, 404 repo
    UNKNOWN = "UNKNOWN"                     # Unrecognized non-zero exit code
```

### 5.2 Recorded CI Execution Schema
Every execution event writes an immutable record to the run ledger:
```yaml
ci_execution:
  command: "pytest tests/ -q"
  environment: "docker://pinocchio-eval-py311:latest"
  target_commit: "a8f3b21"
  duration_seconds: 14.2
  exit_code: 1
  tests_total: 84
  tests_passed: 83
  tests_failed: 1
  failure_class: "TEST_FAILURE"
  attributable_to_patch: true
  failed_test_ids:
    - "tests/test_sort.py::test_comparable_custom_class"
  log_snippet: "TypeError: '<' not supported between instances of 'CustomObj' and 'CustomObj'"
  raw_log_path: "logs/ci_execution_run_1042.log"
```

> **Epistemological Constraint:** A CI status of `PASS` proves only that visible test suites pass; it does **not** prove general semantic correctness. A CI status of `TEST_FAILURE` proves regression on a known input only when verified as patch-attributable.

---

## 6. Comprehensive Cost Accounting Model

To satisfy the findings of CigaR and Bai et al., PINOCCHIO implements a transparent cost framework.

### 6.1 Cost Ledger Fields
Recorded in every run record and OKF runtime artifact:
* `input_tokens`: Total prompt tokens counted via exact model tokenizer.
* `output_tokens`: Total completion tokens generated.
* `model`: Canonical model identifier (e.g., `anthropic/claude-3.5-sonnet`).
* `provider`: Serving gateway (e.g., `openrouter`, `groq`, `offline`).
* `model_calls`: Count of LLM API requests.
* `retrieval_latency_ms`: Time spent in BM25 + FAISS.
* `reranker_latency_ms`: Time spent in Cross-Encoder inference.
* `ci_runtime_ms`: Time spent running tests.
* `wall_clock_time_ms`: Total end-to-end execution duration.
* `estimated_usd_cost`: Computed if official pricing is available:
  $$\text{USD} = (\text{input\_tokens} \times \text{Rate}_{\text{in}}) + (\text{output\_tokens} \times \text{Rate}_{\text{out}})$$
* `pricing_verified`: Boolean flag. Set to `false` (and USD marked `UNKNOWN`) if the exact model pricing cannot be verified against official provider tables. Never guess or fabricate prices (Rule R0.1).

### 6.2 Target Reporting Metrics
* **Mean Cost per Verified Patch ($USD / patch)**.
* **Token Cost per Decided Instance vs. Abstained Instance**.
* **Cost Savings Percentage from Tier-1 Early Termination**.
