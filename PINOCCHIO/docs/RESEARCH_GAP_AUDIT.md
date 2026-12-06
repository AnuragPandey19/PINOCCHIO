# PINOCCHIO Research Gap Audit

> **Document Status:** Comprehensive Scientific & Architectural Gap Analysis  
> **Target Scope:** Steps 1–3 Frozen Baseline vs. 10 Foundational Research Papers  
> **Audience:** PINOCCHIO Research Engineering Team & Academic Advisors  
> **Governing Principles:** Rule R0.1 (*Never fabricate a result*) and Rule R0.3 (*Never make the agent look better than it is*).

---

## 1. Executive Summary

PINOCCHIO has successfully achieved a stable, deterministic, and resilient foundation for **Steps 1 through 3** (Patch Understanding & Scope Widening, Multi-Stage Hybrid RAG Retrieval, Context Preparation & Pruning). The system operates with 202 unit tests passing, zero-crash AST fallback under API rate limits, and structured artifact emission in both monolithic Markdown and modular Open Knowledge Format (OKF).

However, an exhaustive, research-grounded audit against the 10 core papers in the Automated Program Repair (APR) and Patch Correctness Assessment (APCA) literature reveals **critical scientific vulnerabilities, evaluation gaps, and architecture blindspots** that must be resolved before proceeding to automated patch verdicts (Step 4):

1. **Uncalibrated Confidence & Semantic Overreach:** Step 1's LLM understanding confidence ($0.0 - 1.0$) is purely self-reported and uncalibrated. While properly isolated from patch correctness in Step 1, it must never be treated as or leak into a posterior probability $P(\text{patch is correct} \mid \text{evidence})$.
2. **Heuristic Score Inflation & Correlation:** The static overfitting signal detector relies on heuristic severities ($0.90, 0.85, 0.70, 0.60$) combined via an ad-hoc non-linear product. A single narrow guard (e.g., `if a == 1 and b == 2: return 0`) fires 4 correlated signals simultaneously, inflating the score without statistical independence. Furthermore, legitimate defensive null-checks trigger false positives.
3. **Contamination in the Baseline:** The 7,794-patch benchmark experiment (Defects4J, Bugs.jar, Bears) served as a qualitative development diagnostic. Heuristic patterns were refined after observing failure modes in these datasets. These results represent **diagnostic evidence of diff-only limitations**, not an unbiased generalization result on unseen software.
4. **Miniature Retrieval Sample ($N = 3$):** While Experiment B rigorously proves the pipeline mechanics of BM25 + BGE Dense + RRF + Cross-Encoder reranking, $N = 3$ controlled defects (15 chunks) in an author-constructed fixture cannot validate general cross-repository retrieval efficacy or claim "gold retrieval" superiority.
5. **Pruning Proof Incompleteness:** Experiment C ($N = 10$ chunks) proves token budget compression ($414 \to 147$ tokens) and retention of explicitly marked protected chunks. It does **not** prove downstream reasoning utility, nor does it measure whether subtle, unprotected, but vital contextual evidence was stripped.
6. **Absence of a Formal Evidence Fusion Model:** The current architecture lacks an explicit, mathematically sound fusion mechanism to combine hard CI execution signals with soft heuristic and LLM evidence.
7. **Missing Cost Accounting Model:** While token consumption is counted via `tiktoken`, no verified USD pricing, model-specific cost tables, or cost-per-verdict frameworks are active.
8. **Unclassified CI Oracle:** Execution evidence cannot treat CI as a binary correctness oracle. Flaky tests, environment timeouts, missing secrets, and dependency breakages must be disentangled from true semantic regressions.

Steps 1–3 must remain frozen. The next phase must not jump directly to a complex multi-agent jury, but rather execute a staged, research-driven progression: **Evidence Schema & Ledger $\to$ CI Failure Adapter $\to$ Simple Grounded Fusion $\to$ Calibrated Confidence & Abstention $\to$ Cost-Aware Escalation $\to$ Large-Scale Disjoint Evaluation**.

---

## 2. Current Implementation vs Research Literature

### 2.1 Comparative Analysis Matrix

| Research Concept | Foundational Paper | PINOCCHIO Status | Evidence in Code | Current Gap | Priority |
|---|---|---|---|---|---|
| **Multi-Agent Evidence Aggregation** | **FURINA** | `PARTIAL` | `StructuredPatchUnderstanding` separates intent, assumptions, edge cases; `agreement.py` computes pairwise agreement | No debate/jury protocol; Step 4 is not yet built; evidence aggregation is currently an ad-hoc heuristic clamp in `overfitting.py` | `P0` |
| **Learned Representations & Calibration** | **ComPass** | `PARTIAL` | `dense.py` (BGE embeddings), `reranker.py` (MiniLM Cross-Encoder), `overfitting.py` | Score is a heuristic logit, not a calibrated probability $P(\text{correct} \mid E)$; risk of distribution shift on unseen repos | `P1` |
| **Cost-Efficient Cascaded Repair** | **CigaR** | `PARTIAL` | `ledger.py` (`BudgetLedger`), `tokens.py`, 3-layer architecture design in `Architecture.md` | No dynamic cascade gating based on accumulated dollar cost; lacks provider price lookup table and cost-per-verdict metrics | `P1` |
| **Selective Prediction & Abstention** | **Abstain and Validate** | `NOT IMPLEMENTED` | `_FORBIDDEN_VERDICTS = {"CORRECT", "OVERFITTED", "ABSTAIN"}` in `llm_understanding.py` | No dual-threshold $(\tau_{\text{low}}, \tau_{\text{high}})$ decision rule; no risk-coverage trade-off curves; cannot abstain on high epistemic uncertainty | `P1` |
| **Overfitting Pitfalls & Contamination** | **Williams et al.** | `PARTIAL` | `task 2/evaluate_benchmark.py` reports confusion matrix; contamination note in documentation | Heuristic weights tuned on benchmark; missing random baseline and simple line-count baseline; missing Wilson score confidence intervals | `P0` |
| **CI Execution & Flakiness Realism** | **CI-Repair-Bench** | `NOT IMPLEMENTED` | PRD N5 explicitly deferred execution; no CI adapter in `src/pinocchio/` | No classification of execution results (`PASS`, `TEST_FAILURE`, `BUILD_FAILURE`, `TIMEOUT`, `INFRA_FAILURE`, `DEPENDENCY_FAILURE`) | `P0` |
| **APCA Taxonomy & Label Noise** | **Patch Correctness Survey** | `PARTIAL` | 5 signal categories in `OverfittingSignalType` (`overfitting.py`) | Benchmark label noise in Defects4J/Bugs.jar unhandled; no de-duplication across projects; no gold-label verification protocol | `P2` |
| **Task-Aware Context Pruning** | **SWE-Pruner** | `PARTIAL` | `pruner.py` (deterministic priority pruning), `llm_pruner.py` (LLM rationale pruning) | Compression proven, but downstream task utility and false-negative evidence loss never measured | `P2` |
| **Selective Retrieval Gating** | **Repoformer** | `PARTIAL` | `src/pinocchio/retrieval/selective.py` defines `SelectiveRetriever` and retrieval policies | Gating decision logic unvalidated against ground-truth retrieval utility; no error analysis when gating mispredicts | `P2` |
| **Agentic Token Cost Limits** | **Bai et al.** | `IMPLEMENTED` (in Step 3) | Hard token budget in `pruner.py` (`token_budget`), budget checks in `BudgetLedger` | Token budget enforced, but lacks total dollar accounting and token-spend-versus-accuracy Pareto optimization | `P1` |

---

### 2.2 Deep Dive into Individual Research Papers

#### 1. FURINA (Multi-Agent Patch Correctness Assessment)
* **What PINOCCHIO adopted correctly:** Decomposition of patch analysis into structured facets (intent, changed behavior, affected symbols, assumptions, suspected edge cases).
* **What PINOCCHIO adopted incorrectly:** Attempted early heuristic score aggregation in Step 1 (`overfitting.py`) instead of keeping raw evidence signals pristine for an evidence jury.
* **What PINOCCHIO has not implemented yet:** Multi-agent role specialization (test reviewer, specification verifier, code reviewer), structured deliberation/voting protocol, and dynamic test execution integration.
* **What the paper actually proves:** Multi-perspective analysis over structured evidence outperforms monolithic single-prompt LLM evaluation on historical APR benchmarks.
* **What the paper does NOT prove:** That multi-agent scaling is cost-effective under tight token budgets, or that uncalibrated agent voting produces reliable posterior probabilities.
* **Evaluation methodology to borrow:** Evaluating agent agreement across disparate bug categories; testing sensitivity to agent prompt variations.
* **Failure modes to test:** Sycophantic consensus (agents agreeing on an incorrect patch because the patch looks superficially clean); prompt sensitivity to bug descriptions.

#### 2. ComPass (Learned Patch Representations & Correctness Classification)
* **What PINOCCHIO adopted correctly:** Semantic vector representation of code chunks (`BAAI/bge-small-en-v1.5`) and cross-encoder token-level interaction (`ms-marco-MiniLM-L-6-v2`) for retrieval ranking.
* **What PINOCCHIO adopted incorrectly:** Conflating heuristic risk scores ($0.0 - 1.0$) with semantic probabilities.
* **What PINOCCHIO has not implemented yet:** A supervised or calibrated classification layer mapping multimodal evidence vectors to calibrated correctness probabilities.
* **What the paper actually proves:** Learned representations capture richer semantic patterns than superficial syntax features, but suffer catastrophic performance drops when evaluated across unseen, repository-disjoint codebases.
* **What the paper does NOT prove:** That a learned classifier alone generalizes across languages or complex architectural refactorings without repository context.
* **Evaluation methodology to borrow:** Strict repository-disjoint train/validation/test splits; reporting Expected Calibration Error (ECE) and Brier scores.
* **Failure modes to test:** Performance collapse on novel repositories with unfamiliar coding idioms or DSLs.

#### 3. CigaR (Cost-Efficient Automated Program Repair)
* **What PINOCCHIO adopted correctly:** Multi-tiered verification architecture where zero-token and cheap operations precede expensive LLM invocations.
* **What PINOCCHIO adopted incorrectly:** Treating token limits as a static parameter rather than evaluating accuracy across dynamic cost tiers.
* **What PINOCCHIO has not implemented yet:** Dynamic cascade gating where unambiguous cases terminate at Layer 1/2 and only high-uncertainty cases escalate to expensive models. Missing USD pricing lookup tables.
* **What the paper actually proves:** Verification dominates total APR compute costs if unconstrained; cascaded filtering slashes median verification cost by $>60\%$ without sacrificing precision.
* **What the paper does NOT prove:** That cheap static filters alone can verify complex semantic contracts without false rejections.
* **Evaluation methodology to borrow:** Cost-versus-accuracy Pareto frontiers; cost-per-verdict accounting.
* **Failure modes to test:** Premature rejection of valid developer patches at cheap filter stages.

#### 4. Abstain and Validate (Selective Prediction & Uncertainty Filtering)
* **What PINOCCHIO adopted correctly:** Explicit prohibition of premature verdicts in Step 1 (`_FORBIDDEN_VERDICTS`).
* **What PINOCCHIO adopted incorrectly:** No implementation of abstention mechanics in pipeline decision logic.
* **What PINOCCHIO has not implemented yet:** Dual-threshold decision logic ($\tau_{\text{low}}, \tau_{\text{high}}$):
  $$\text{Verdict} = \begin{cases} \text{ACCEPT} & \text{if } P(\text{correct} \mid E) \ge \tau_{\text{high}} \\ \text{REJECT} & \text{if } P(\text{correct} \mid E) \le \tau_{\text{low}} \\ \text{ABSTAIN} & \text{otherwise (escalate to human / high-tier)} \end{cases}$$
* **What the paper actually proves:** Allowing a verifier to abstain on ambiguous patches drastically cuts false positives, converting fatal verification errors into safe human escalations.
* **What the paper does NOT prove:** Optimal thresholds without empirical tuning on a dedicated, held-out validation set.
* **Evaluation methodology to borrow:** Risk-coverage curves (plotting precision against percentage of evaluated patches at various abstention thresholds).
* **Failure modes to test:** Over-abstention (pipeline abstains on 90% of patches, becoming practically useless).

#### 5. Williams et al. (Practical Shortcomings of Patch Overfitting Detection)
* **What PINOCCHIO adopted correctly:** Acknowledging the extreme limitations of diff-only static signals (7.77% recall on 7,794 patches) and adding the evaluation contamination disclosure.
* **What PINOCCHIO adopted incorrectly:** Using the 7,794-patch benchmark for both exploratory signal design and baseline evaluation without holdout splits.
* **What PINOCCHIO has not implemented yet:** Explicit comparisons against naive baseline models: Random Guessing, Majority Class, and Weighted Path Coverage (WPC) / line-count heuristics.
* **What the paper actually proves:** Heuristic and ML overfitting detectors often capitalize on benchmark-specific artifacts (e.g., dataset curation biases) and degrade when evaluated on realistic distributions.
* **What the paper does NOT prove:** That repository context cannot bridge the gap; rather, it highlights that evaluation must be scientifically rigorous.
* **Evaluation methodology to borrow:** Cross-benchmark evaluations; testing on repository-disjoint splits; calculating 95% Wilson confidence intervals.
* **Failure modes to test:** Overfitting to benchmark quirks (e.g., Defects4J math bugs vs. enterprise web services).

#### 6. CI-Repair-Bench (CI as Execution Evidence & Environment Realism)
* **What PINOCCHIO adopted correctly:** Recognizing that static diff analysis alone cannot replace dynamic execution contracts.
* **What PINOCCHIO adopted incorrectly:** Assuming execution could be completely bypassed in early PRD design without addressing how CI signals enter the evidence bundle.
* **What PINOCCHIO has not implemented yet:** CI execution adapter; classification of exit codes into semantic categories (`PASS`, `TEST_FAILURE`, `BUILD_FAILURE`, `TIMEOUT`, `INFRASTRUCTURE_FAILURE`, `DEPENDENCY_FAILURE`, `UNKNOWN`).
* **What the paper actually proves:** CI execution is noisy, non-deterministic, and frequently fails due to environment/dependency flakes rather than code defectiveness; CI passing is a necessary but insufficient condition for patch correctness.
* **What the paper does NOT prove:** That CI pass guarantees patch generalization beyond visible test inputs.
* **Evaluation methodology to borrow:** Standardized containerized CI runners; isolating infrastructure exit codes from test assertion failures.
* **Failure modes to test:** Distinguishing a genuine test assertion failure (`AssertionError`) from an out-of-memory or network timeout during dependency resolution.

#### 7. Patch Correctness Assessment Survey (APCA / POD Taxonomy & Label Noise)
* **What PINOCCHIO adopted correctly:** Formalizing common overfitting patterns into distinct signal types (`TEST_SPECIFIC_BRANCH`, `HARDCODED_EXPECTED_OUTPUT`, `BYPASSED_GENERAL_LOGIC`, `NARROW_EQUALITY_CHECK`).
* **What PINOCCHIO adopted incorrectly:** Treating benchmark ground-truth labels as 100% infallible ground truth.
* **What PINOCCHIO has not implemented yet:** Label noise filtering or auditing; tracking contested patches in Defects4J and Bugs.jar.
* **What the paper actually proves:** Benchmarks contain up to 5–10% label noise (patches labeled "correct" that actually break undocumented specifications, or vice versa); models evaluated without label audit propagate these errors.
* **What the paper does NOT prove:** That automated patch correctness assessment can achieve 100% precision without formal specifications.
* **Evaluation methodology to borrow:** Multi-annotator agreement checks on contested benchmark samples.
* **Failure modes to test:** Impact of mislabeled benchmark ground truth on reported specificity and recall.

#### 8. SWE-Pruner (Context Pruning & Task-Aware Relevance)
* **What PINOCCHIO adopted correctly:** Enforcing strict token budgets using deterministic priority pruning; protecting core modified symbols and visible tests (`is_protected = True`).
* **What PINOCCHIO adopted incorrectly:** Evaluating pruning solely on token compression ($414 \to 147$) without measuring downstream task verification degradation.
* **What PINOCCHIO has not implemented yet:** Empirical measurement of evidence loss; comparing verification accuracy on full context vs. pruned context.
* **What the paper actually proves:** Intelligent pruning removes distractor tokens, reducing prompt cost while preventing LLM attention dilution and improving reasoning accuracy.
* **What the paper does NOT prove:** That deterministic priority ordering retains all necessary evidence for every possible subtle bug.
* **Evaluation methodology to borrow:** End-to-end task utility ablation: $Accuracy(\text{Full Context}) \text{ vs. } Accuracy(\text{Pruned Context})$.
* **Failure modes to test:** Accidental pruning of an indirect type protocol or fixture setup required to understand a subtle bug.

#### 9. Repoformer (Selective Retrieval & Retrieval Gating)
* **What PINOCCHIO adopted correctly:** Integrating lexical (BM25) and dense (BGE) retrieval channels with neural reranking (`ms-marco-MiniLM-L-6-v2`).
* **What PINOCCHIO adopted incorrectly:** Designing `selective.py` without an empirical benchmark validating the retrieval gating classifier.
* **What PINOCCHIO has not implemented yet:** Data-driven gating evaluation: measuring the false-negative rate of retrieval gating (i.e., patches where retrieval was skipped but was actually necessary).
* **What the paper actually proves:** Selectively bypassing retrieval for self-contained patches saves significant latency and token budget without hurting downstream accuracy.
* **What the paper does NOT prove:** That retrieval gating can be reliably performed by a zero-token regex heuristic without semantic analysis.
* **Evaluation methodology to borrow:** Measuring retrieval necessity across patch diff characteristics (diff size, hunk count, symbol locality).
* **Failure modes to test:** Retrieval false negatives: classifying a complex patch as self-contained and failing to retrieve critical caller context.

#### 10. Bai et al. (Agentic Token Cost & Cost Variability)
* **What PINOCCHIO adopted correctly:** Strict token budgeting enforced at the ledger and pruner level, preventing unbounded context inflation.
* **What PINOCCHIO adopted incorrectly:** Omitting per-run dollar cost tracking and model pricing metadata.
* **What PINOCCHIO has not implemented yet:** Cost-per-run ledger reporting estimated USD expenditures based on model token pricing tables.
* **What the paper actually proves:** Multi-turn autonomous agent loops exhibit super-linear token consumption and high variance in cost per task; hard budgeting is mandatory for economic viability.
* **What the paper does NOT prove:** That a single fixed token budget (e.g., 8,000 tokens) is optimal for all patches regardless of repository size.
* **Evaluation methodology to borrow:** Tracking token cost distributions (median, p90, p99) and token variance across benchmark instances.
* **Failure modes to test:** Token budget exhaustion causing truncation of critical evidence on massive multi-file patches.

---

## 3. Step 1 Audit (Patch Understanding & Scope Widening)

### 3.1 Component Inspection
* **Diff Parsing (`diff_parser.py`, `input_normalizer.py`):** Correctly handles unified diff headers (`@@ -l,s +l,s @@`), reconstructs 1-indexed pre/post line numbers, and normalizes input across Python and Java diffs.
* **AST Scope Widening (`patch_widener.py`, `dependency_analyzer.py`):** Successfully expands modified line ranges to enclosing functions and classes. Accurately extracts symbol graphs (`all_changed_symbols`, `all_referenced_symbols`, `all_callees`, `all_callers`).
* **LLM Structured Understanding (`llm_understanding.py`):** Strictly enforces Pydantic schema validation (`StructuredPatchUnderstanding`). Validates `bug_summary`, `patch_summary`, `affected_symbols`, `assumptions`, `suspected_edge_cases`, `dependencies`, and `retrieval_queries`.
* **Resilience & Fallback (`llm_client.py`):** Exponential backoff handles transient HTTP 429 and 5xx errors ($2.0s, 5.0s$). Zero-crash deterministic fallback activates when retries are exhausted.

### 3.2 Specific Scientific Investigation

1. **Are overfitting signal severity values justified?**  
   * **Finding: NO.** In `overfitting.py`, severities are assigned as ad-hoc heuristic constants:
     - `NARROW_EQUALITY_CHECK`: $0.90$
     - `TEST_SPECIFIC_BRANCH`: $0.85$
     - `TEST_SPECIFIC_CONSTANT`: $0.75$
     - `BYPASSED_GENERAL_LOGIC`: $0.70$
     - `HARDCODED_EXPECTED_OUTPUT`: $0.60$
   * These numbers were chosen intuitively and adjusted during exploratory testing on Defects4J/Bugs.jar. They are not derived from empirical log-odds, logistic regression coefficients, or Bayesian likelihood ratios.
2. **Are multiple signals correlated?**  
   * **Finding: YES, SEVERELY.** When a compound equality guard is encountered (e.g., `if a == 1 and b == 2: return 0;`), `overfitting.py` lines 158–183 appends **both** `NARROW_EQUALITY_CHECK` (0.90) and `TEST_SPECIFIC_BRANCH` (0.85). If the patch is short ($\le 3$ lines), lines 282–294 appends `BYPASSED_GENERAL_LOGIC` (0.70). If the return is `0`, lines 220–244 appends `HARDCODED_EXPECTED_OUTPUT` (0.60). A single line of code triggers 4 highly correlated signals, causing artificial score explosion.
3. **Can legitimate code trigger false positives?**  
   * **Finding: YES.** Legitimate defensive programming constructs frequently trigger signals:
     - A standard null guard: `if (x == null) return null;` or `if (str == null) return "";` triggers `TEST_SPECIFIC_BRANCH` and `HARDCODED_EXPECTED_OUTPUT`.
     - Base cases in recursion or mathematical algorithms (e.g., `if (n == 0) return 1;`) match constant return rules.
     - While lines 196–202 attempts to exempt defensive error-raising statements (`raise`, `throw`), standard defensive early exits that return default values are penalized.
4. **Is score aggregation statistically defensible?**  
   * **Finding: NO.** The score is aggregated in lines 315–318 using:
     $$\text{combined\_score} = 1.0 - \prod_{s \in \text{signals}} (1.0 - 0.6 \cdot \text{severity}(s))$$
     This formula assumes pseudo-independent Bernoulli events with an arbitrary damping factor ($0.6$). Because signals are strongly correlated, this non-linear product rapidly saturates to $1.0$, masquerading as a high-confidence overfitting verdict when it is simply redundant syntax matching.
5. **Are thresholds arbitrary?**  
   * **Finding: YES.** The classification threshold `is_suspicious = final_score >= 0.50` (line 320) is hardcoded without ROC curve analysis, Precision-Recall AUC optimization, or consideration of class balance.
6. **Is LLM understanding confidence incorrectly used anywhere as correctness confidence?**  
   * **Finding: AUDITED & ISOLATED.** In `llm_understanding.py`, the field is documented as `confidence: float = Field(default=0.85, ... description="LLM self-reported patch understanding confidence (not final PINOCCHIO verification confidence P(correct))")`. It is accessed in `markdown_writer.py` and `agreement.py`. It does **not** leak into any patch correctness classification. However, because it defaults to $0.85$ on successful LLM calls and $0.50$ on fallback, it is completely uncalibrated and must never be exposed as an automated decision metric.

---

## 4. Step 2 Audit (Multi-Stage Hybrid RAG Retrieval)

### 4.1 Component Inspection
* **AST Chunking (`chunker.py`):** Chunks code into syntactic units (functions, methods, classes) with deterministic chunk IDs (`path::symbol`). Accurately calculates token counts per chunk.
* **Dual Sparse + Dense Retrieval (`bm25.py`, `dense.py`):**
  - BM25 operates on tokenized identifiers and query keywords.
  - Dense retrieval embeds chunks via `BAAI/bge-small-en-v1.5` into 384-dimensional dense vectors indexed in FAISS with inner product similarity.
* **Reciprocal Rank Fusion (`rrf.py`):** Robustly fuses BM25 and Dense ranks using standard RRF constant $k = 60$:
  $$\text{RRF}(d) = \sum_{m \in \{\text{BM25}, \text{Dense}\}} \frac{1}{60 + \text{rank}_m(d)}$$
* **Neural Reranking (`reranker.py`):** Re-ranks top candidates using `cross-encoder/ms-marco-MiniLM-L-6-v2`. Computes full cross-attention between patch intent queries and chunk text.

### 4.2 Critical Retrieval Analysis

1. **Do the current "gold evidence" experiments constitute a genuine gold retrieval evaluation?**  
   * **Finding: NO.** Experiment B was conducted on $N = 3$ defects with 15 candidate chunks in an in-vitro fixture. The "gold" defective functions were manually specified by the author for those 3 test cases. While this conclusively verifies that the mathematical ranking mechanics of RRF and the Cross-Encoder execute properly in code, it does **not** constitute an empirical gold-retrieval evaluation.
2. **What annotation protocol is required for true gold retrieval?**  
   * A scientifically valid gold retrieval benchmark requires:
     - **Pre-Fix Repository Checkout:** Indexing the repository at the exact commit prior to patch application.
     - **Developer Fix Ground Truth:** The set of files and functions modified by the official human developer fix constitutes the gold relevant retrieval target.
     - **Test Suite Ground Truth:** The standalone regression test suite associated with the bug report constitutes the gold test evidence.
     - **Independent Annotation:** For bugs requiring external specification contracts (e.g., PR #15448 where `Comparable` was untouched by the diff but dictated the fix), an explicit annotation protocol must document why the external interface was designated as gold evidence.

---

## 5. Step 3 Audit (Context Preparation & Pruning)

### 5.1 Component Inspection
* **Deterministic Pruner (`pruner.py`):** Enforces hard token budgets using `tiktoken` (`cl100k_base`). Implements a deterministic priority hierarchy:
  $$\text{Protected Functions / Tests} > \text{Direct Callees} > \text{Type Protocols} > \text{Callers} > \text{Documentation}$$
* **Protected Chunk Invariant:** Chunks marked `is_protected = True` (modified functions and visible tests) are strictly preserved.
* **Optional LLM Pruner (`llm_pruner.py`):** Prompts an LLM to evaluate relevance with natural language rationale, falling back to deterministic pruning on failure.
* **Dual Format Emission (`markdown_writer.py`, `okf_writer.py`):** Emits monolithic `context.md` and modular OKF directory structure (7 dual `.md`/`.yaml` files).

### 5.2 Critical Pruning Analysis: What Experiments Actually Prove

| Dimension | Proven by Current Code? | Empirical Status | Detailed Finding |
|---|---|---|---|
| **A. Token Reduction** | **YES** | `PROVEN` | Experiment C proves deterministic pruning reduces 414 tokens to 147 tokens under a 150-token budget in $<1$ ms. |
| **B. Evidence Preservation** | **PARTIAL** | `PARTIAL` | Proves that explicitly designated protected chunks are 100% retained. Does not prove that relevant unprotected chunks (callees, callers) are preserved. |
| **C. Downstream Task Utility** | **NO** | `UNPROVEN` | Never tested whether downstream verification accuracy is identical, higher, or lower with pruned context versus full unpruned context. |
| **D. Retrieval Quality Post-Pruning** | **NO** | `UNPROVEN` | Precision@K, Recall@K, and nDCG were not measured on the post-pruning context bundle. |

> **Critical Rule:** Token reduction ($A$) does **not** imply evidence preservation ($B$), task utility ($C$), or post-pruning retrieval quality ($D$). Claiming that pruning is "validated" without measuring $C$ is a scientific overreach.

---

## 6. Evaluation Audit

### 6.1 Classification of Current Empirical Results

To maintain strict scientific integrity, all existing results across the project are formally classified:

| Evaluation Event | Sample Size ($N$) | Evaluation Nature | Valid Scientific Claim | Prohibited Overreach |
|---|---|---|---|---|
| **Multi-Benchmark Diff Baseline** | $N = 7,794$ patches | **DIAGNOSTIC** | Empirical evidence that zero-token diff heuristics have limited recall (7.77%) on historical APR patches. | Cannot be claimed as an unbiased estimate of generalization on unseen repositories. |
| **RAG Retrieval Ablation** | $N = 3$ defects (15 chunks) | **CONTROLLED FIXTURE** | Proof that RRF + Cross-Encoder reranker mechanics execute correctly and rank designated targets at #1 on this fixture. | Cannot be claimed as proof of general RAG retrieval superiority across large codebases. |
| **Context Pruning Mechanics** | $N = 10$ chunks | **CONTROLLED FIXTURE** | Proof that deterministic priority pruning enforces token budget ($\le 150$) and retains protected chunks in $<1$ ms. | Cannot be claimed as proof that pruning preserves downstream verification accuracy. |
| **`TheAlgorithms/Python` PR #15448** | $N = 1$ PR | **QUALITATIVE CASE STUDY** | Demonstrates end-to-end multi-file Python ingestion, protocol retrieval, and HTTP 429 fallback resilience. | Cannot be claimed as a statistical performance validation. |
| **Generalization Evaluation** | $N = 0$ | **NOT YET CONDUCTED** | None. | Any claim of general cross-repository verification accuracy is strictly prohibited. |
| **Deployment Evaluation** | $N = 0$ | **NOT YET CONDUCTED** | None. | Any claim of production CI-bot effectiveness is strictly prohibited. |

### 6.2 Vulnerabilities in the 7,794-Patch Diagnostic Baseline

1. **Development Contamination:** The benchmark files in `Multi_Benchmarks.zip` were unzipped and examined during development to identify common overfitting failure modes. Heuristic regexes were tailored to match patterns observed in these exact files.
2. **Repository Duplication:** Multiple patches originate from the same underlying repositories (e.g., Apache Commons Lang/Math in Defects4J; Camel and Flink in Bugs.jar). Overfitting patterns in one project replicate across instances.
3. **Class Imbalance & Label Noise:**
   - Bears has 750 patches with only 2 detected true positives (0.4% recall) due to disparate patch formatting and minimal literal overrides.
   - Defects4J and Bugs.jar have substantial label disputes documented in the literature (up to 8% contested ground truth).
4. **Missing Baselines & Confidence Intervals:**
   - No comparison against a **Random Baseline** (stratified random coin flip).
   - No comparison against a **Trivial Baseline** (predicting overfitting based on lines added $\le 2$).
   - Metrics are reported as point estimates without 95% Wilson score confidence intervals:
     - Reported Recall: $7.77\%$ (Point estimate) $\to$ 95% CI: $[7.07\%, 8.54\%]$ ($N = 5,121$ overfitted patches).
     - Reported Specificity: $84.85\%$ (Point estimate) $\to$ 95% CI: $[83.45\%, 86.17\%]$ ($N = 2,673$ clean patches).
5. **Throughput Interpretation:** The reported speed of 5,092 patches/second represents regex diff scanning, not full pipeline execution with AST widening, retrieval, and LLM understanding.

---

## 7. Research Claim Audit (Language Hygiene)

Every occurrence of promotional or absolute terminology in the documentation has been audited and mapped to defensible scientific phrasing:

| Dangerous Word | Current or Potential Phrasing | Flaw / Risk | Scientifically Defensible Replacement |
|---|---|---|---|
| **"proves"** | *"Proves the hybrid pipeline ranks gold functions at #1."* | $N=3$ controlled fixture cannot prove general behavior. | *"In this controlled fixture ($N=3$), the cross-encoder elevated the target function to rank #1."* |
| **"proves"** | *"Proves pruning retains protected evidence."* | Does not measure unprotected evidence loss. | *"In this controlled experiment, deterministic pruning enforced the token budget while retaining protected chunks."* |
| **"fundamentally insufficient"**| *"Diff-only analysis is fundamentally insufficient..."* | Overly broad philosophical claim. | *"Diff-only static signals have limited recall ($7.77\%$) for the overfitting patterns represented in this benchmark."* |
| **"gold"** | *"Ranked Candidate Chunks (Top-K Gold Function Evidence)"* | In a general pipeline, candidate chunks are retrieved evidence, not gold labels. | *"Ranked Candidate Chunks (Top-K Relevant Evidence)"* (Reserving 'gold' strictly for Exp B targets). |
| **"detector"** | *"Static Overfitting Detector"* | Implies an authoritative patch correctness verdict. | *"Static Overfitting Signal Detector"* (Evidence signal, not verdict). |
| **"guarantees"** | *"Guarantees zero context loss."* | Pruning by definition discards context. | *"Enforces the protected chunk invariant."* |
| **"solves"** | *"Solves context window limits."* | Compression manages budget, does not solve context limits. | *"Bounds prompt size to a fixed token budget."* |
| **"first system" / "only"** | *"PINOCCHIO is the first system to shop for evidence on a budget."* | Unsubstantiated priority claim without exhaustive survey. | *"PINOCCHIO is designed to evaluate patch correctness under explicit token and evidence constraints."* |

---

## 8. Architecture Audit: Gaps Against Proposed Research Architecture

Comparing the current frozen Steps 1–3 codebase against the comprehensive research review reveals several unbuilt or partially built architectural subsystems:

```text
CURRENT IMPLEMENTATION (Steps 1–3)            PROPOSED RESEARCH ARCHITECTURE
┌───────────────────────────────┐              ┌───────────────────────────────┐
│ Step 1: Scope Widener         │              │ Step 1: Scope Widener         │
│ Step 2: Hybrid RAG (BM25/BGE) │              │ Step 2: Hybrid RAG + RepoSync │
│ Step 3: Pruning + OKF         │              │ Step 3: Pruning + OKF         │
│                               │              ├───────────────────────────────┤
│ [FROZEN BASELINE]             │              │ MISSING SUBSYSTEMS:           │
│                               │              │ 1. Immutable Run Ledger (v1)  │
│                               │              │ 2. CI Execution Adapter       │
│                               │              │ 3. Explicit Evidence Schema   │
│                               │              │ 4. Grounded Fusion Engine     │
│                               │              │ 5. Calibrated Confidence Model│
│                               │              │ 6. Selective Abstention       │
│                               │              │ 7. Dynamic Cost Escalation    │
└───────────────────────────────┘              └───────────────────────────────┘
```

1. **Evidence Fusion Engine:** Currently absent. There is no module that ingests CI execution status, static overfitting signals, retrieved AST relationships, and LLM reasoning to produce an integrated assessment.
2. **Calibrated Confidence Layer:** Currently absent. No Platt scaling, isotonic regression, or reliability curve computation exists.
3. **Selective Abstention:** No dual-threshold logic. The system either completes or errors out; it cannot issue an `ABSTAIN` verdict with an uncertainty rationale.
4. **CI Execution Adapter:** No containerized test runner or execution status parser.
5. **Cost Accounting Engine:** No dollar cost tracking based on input/output token pricing.

---

## 9. Reproducibility & Provenance Audit

An audit was performed to determine whether a given PINOCCHIO verification run can be fully reconstructed from its serialized artifacts:

| Required Provenance Field | Present in `context.md`? | Present in `runtime.yaml`? | Present in `run_record`? | Status / Gap |
|---|---|---|---|---|
| `run_id` | **YES** | **YES** | Partial | Stable UUID generated per run. |
| `config_hash` (SHA-256) | **YES** | **YES** | Partial | Hash covers active configuration. |
| `git_commit` / `patch_hash` | Partial | **YES** | Partial | Patch hash recorded; git commit of host repo not always captured. |
| `requested_model` | **YES** | **YES** | **YES** | Captured in runtime metadata. |
| `actual_model` | **YES** | **YES** | **YES** | Captured (distinguishes route from actual serving model). |
| `provider` | **YES** | **YES** | **YES** | Captured. |
| `prompt_version` | **YES** | **YES** | **YES** | Captured (`v1.3`). |
| `fallback_used` | **YES** | **YES** | **YES** | Explicit boolean flag. |
| `retrieved_chunk_ids` | **YES** | **YES** | **YES** | Fully enumerated with scores. |
| `pruning_configuration` | **YES** | **YES** | **YES** | Token budget and algorithm captured. |
| `token_counts` (in/out) | Partial | Partial | Partial | Step 3 tracks tokens; prompt/completion token breakdown incomplete. |
| `usd_cost_estimate` | **NO** | **NO** | **NO** | **MISSING:** Dollar cost is not computed. |
| `ci_execution_metadata` | **NO** | **NO** | **NO** | **MISSING:** No CI execution record. |
| `seed` / `temperature` | Partial | **NO** | Partial | Temperature logged; random seeds not explicitly embedded in OKF. |

---

## 10. Risk Register

| Risk ID | Risk Description | Empirical Evidence | Likelihood | Impact | Proposed Mitigation | Verification Test |
|---|---|---|---|---|---|---|
| **R-01** | **Overfitting Score Inflation:** Correlated signals produce false alarm spikes on clean code. | `overfitting.py` appends 4 signals for single compound branch. | `HIGH` | `HIGH` | Replace additive severity sum with Bayesian odds or maximum-severity pooling. | Unit test verifying single branch produces single attributed signal. |
| **R-02** | **Evaluation Contamination:** Baseline metrics fail to generalize to novel repositories. | Benchmark files were inspected during heuristic rule design. | `HIGH` | `HIGH` | Freeze detector; evaluate on unseen, repository-disjoint test set with 95% CIs. | Execution on disjoint repository split. |
| **R-03** | **Uncalibrated Confidence Leakage:** Self-reported LLM confidence mistaken for $P(\text{correct})$. | `llm_understanding.py` contains `confidence = 0.85`. | `MEDIUM` | `CRITICAL` | Enforce type-level distinction; isolate understanding confidence from verification. | Schema test asserting Step 1 outputs cannot cast to verdict. |
| **R-04** | **Unprotected Evidence Stripping:** Pruning discards subtle contract chunks needed for verification. | Experiment C evaluated token compression, not task utility. | `MEDIUM` | `HIGH` | Implement task-utility ablation; measure downstream accuracy full vs pruned. | End-to-end verification accuracy test on pruned context. |
| **R-05** | **CI Oracle Fallacy:** Network flakes or environment bugs misclassified as patch failures. | CI-Repair-Bench findings on non-zero exit codes. | `HIGH` | `CRITICAL` | Build CI failure classifier separating test assertion failures from infra errors. | Unit test mocking exit 137 (OOM), exit 1 (assertion), exit 2 (syntax). |
| **R-06** | **Cost Explosion:** High-tier model invocations run unchecked on complex patches. | Bai et al. agent cost variability findings. | `MEDIUM` | `HIGH` | Implement hard USD budget cap and cost-aware cascade gating. | Ledger test asserting execution halts when budget cap hit. |
