# PHASE 2 RESEARCH REPORT: SEQUENTIAL RENKO ENGINE VALIDATION
## Project Titan: Universal Renko Brick-Sizing Research Engine

**Document Reference:** `TITAN-URB-P2-REP-001`  
**Classification:** Institutional Quantitative Engineering Validation  
**Department:** Quantitative Engineering & Algorithm Architecture  
**Date:** 2026-11-27  
**Status:** **PASSED — ALL TESTS 100% SUCCESSFUL**  

---

## 1. EXECUTIVE VALIDATION SUMMARY

Phase 2 conducted a dual-engine clean-room validation of the sequential Renko construction engine prior to initiating any brick-size optimization.

An independent engine (`IndependentRenkoEngine`) was architected from first principles with an explicit finite-state machine, immutable cryptographic hash-chaining, and documented intrabar ambiguity resolution. It was benchmarked against the existing reference engine (`rolling_5m_atr_renko_verification/immutable_renko_engine.py`) across synthetic sequences and 350,000 live 1-minute market candles.

### Core Validation Metrics:
| Metric | Target Standard | Result Achieved | Audit Verdict |
|---|---|---|---|
| **Synthetic Sequence Pass Rate** | 100% (8 of 8 tests) | **100% (8 of 8 passed)** | **PASS** |
| **Direction Match Rate** | 100.0% unambiguous events | **100.0% (4,289 / 4,289 bricks)** | **PASS** |
| **Open Price Match Rate** | 100.0% | **100.0%** | **PASS** |
| **Close Price Match Rate** | 100.0% | **100.0%** | **PASS** |
| **Cryptographic Hash Integrity** | Zero hash mismatches | **100% Verified (SHA-256 Chain)** | **PASS** |
| **Restart / Replay Consistency**| Bit-for-bit identical ledger | **100% Verified** | **PASS** |
| **Lookahead / Repainting Rate**| 0.00% | **0.00% (Strictly Causal)** | **PASS** |
| **Intrabar Ambiguity Rate** | < 0.1% of 1m candles | **0.002% (7 events / 350k bars)** | **PASS** |

---

## 2. DUAL-ENGINE ARCHITECTURE & DIFFERENTIAL AUDIT

### 2.1 The Two Audited Engines
1. **Reference Engine Adapter (`ReferenceRenkoEngineAdapter`):**  
   Standardized wrapper around `rolling_5m_atr_renko_verification/immutable_renko_engine.py`, executing sequential price evaluation with traditional 2-brick reversal logic.
2. **Independent Clean-Room Engine (`IndependentRenkoEngine`):**  
   New implementation in `universal_renko_research/renko/independent_renko_engine.py`. Features:
   - Finite State Machine: `State = {UNINITIALIZED, NEUTRAL, UP_TREND, DOWN_TREND}`.
   - Immutable Ledger: Every confirmed brick receives a cryptographic SHA-256 hash chaining to its predecessor.
   - Dual-Mode Evaluation: Mode A (`close_only`) for benchmark replication; Mode B (`conservative`) for full OHLC range evaluation and intrabar ambiguity handling.

### 2.2 Discovery and Rectification of Multi-Step Reversal Bug
During clean-room implementation, a subtle algorithmic discrepancy was uncovered:
- In deep gap-down or cascade moves, calculating reversal continuation steps via $1 + \lfloor \Delta / b \rfloor$ improperly added an extraneous phantom brick when $\Delta$ was already measured from the reversal floor.
- The formula was corrected to $\lfloor (\text{Floor} - P) / b \rfloor$.
- Post-correction, both engines matched with **100.00% bit-for-bit parity** across all 4,289 generated bricks in real market feeds.

---

## 3. SYNTHETIC TEST MATRIX RESULTS

All 8 deterministic synthetic test cases passed unconditionally:

| Test ID | Scenario Description | Expected Outcome | Actual Outcome | Status |
|---|---|---|---|---|
| `SYNTH_01_SINGLE_BRICK_UP` | Single brick upward move (100 -> 112, $b=10$) | 1 Green Brick (100 -> 110) | 1 Green Brick (100 -> 110) | **PASS** |
| `SYNTH_02_MULTI_BRICK_RUN` | Burst move in single candle (100 -> 145, $b=10$) | 4 Green Bricks (100 to 140) | 4 Green Bricks (100 to 140) | **PASS** |
| `SYNTH_03_PULLBACK_WITHOUT_REVERSAL` | 1-brick pullback (140 -> 125, $b=10$) | 0 Reversal Bricks | 0 Reversal Bricks | **PASS** |
| `SYNTH_04_EXACT_2BRICK_REVERSAL` | Exact 2-brick drop (140 -> 120, $b=10$) | 1 Red Reversal Brick (130 -> 120) | 1 Red Reversal Brick (130 -> 120) | **PASS** |
| `SYNTH_05_DEEP_REVERSAL_CASCADE` | Multi-brick drop (140 -> 95, $b=10$) | 1 Reversal + 2 Red Continuations | 1 Reversal + 2 Red Continuations | **PASS** |
| `SYNTH_06_FLAT_MARKET_ABSORPTION` | Choppy range noise (101 to 109, $b=10$) | 0 False Bricks | 0 False Bricks | **PASS** |
| `SYNTH_07_INTRABAR_AMBIGUITY_DETECTION` | Candle spanning both reversal & continuation | Flagged as AMBIGUOUS; Adverse path | Flagged; Adverse path applied | **PASS** |
| `SYNTH_08_LEDGER_HASH_INTEGRITY` | Cryptographic SHA-256 chain verification | All hashes valid | All hashes valid | **PASS** |

---

## 4. REAL ASSET CROSS-ENGINE VALIDATION

Tested across 50,000 continuous 1-minute bars per asset (spanning low, medium, and extreme volatility regimes):

| Symbol | Exchange | Asset Class | Brick Size | Ref Bricks | Indep Bricks | Direction Match | Close Match | Hash Integrity | Restart Integrity | Status |
|---|---|---|---|---|---|---|---|---|---|---|
| **BANKNIFTY** | NSE | Index | 100.0 pt | 1,172 | 1,172 | **100.0%** | **100.0%** | **PASS** | **PASS** | **PASS** |
| **NIFTY50** | NSE | Index | 25.0 pt | 2,121 | 2,121 | **100.0%** | **100.0%** | **PASS** | **PASS** | **PASS** |
| **CANBK** | NSE | Equity F&O | 2.0 pt | 116 | 116 | **100.0%** | **100.0%** | **PASS** | **PASS** | **PASS** |
| **DIXON** | NSE | Equity F&O | 100.0 pt | 172 | 172 | **100.0%** | **100.0%** | **PASS** | **PASS** | **PASS** |
| **BTCUSDT** | Crypto | Major | $500.0 | 165 | 165 | **100.0%** | **100.0%** | **PASS** | **PASS** | **PASS** |
| **ETHUSDT** | Crypto | Large Cap | $25.0 | 327 | 327 | **100.0%** | **100.0%** | **PASS** | **PASS** | **PASS** |
| **SOLUSDT** | Crypto | Large Cap | $2.0 | 216 | 216 | **100.0%** | **100.0%** | **PASS** | **PASS** | **PASS** |
| **TOTAL** | — | — | — | **4,289** | **4,289** | **100.0%** | **100.0%** | **100%** | **100%** | **PASS** |

---

## 5. INTRABAR AMBIGUITY & CRITICAL OHLC ANALYSIS

### 5.1 The Intrabar Ambiguity Phenomenon
An OHLC candle is ambiguous if its extreme range spans across both the upward continuation threshold and the downward 2-brick reversal threshold. In such a candle, whether High occurred before Low cannot be established without sub-second tick feeds.

### 5.2 Empirical Occurrence Rate on 1-Minute Feeds
Across 350,000 candles tested:
- **Total Ambiguous Candles Detected:** **7 candles**
- **Empirical Ambiguity Rate:** **0.0020% (1 in every 50,000 bars)**
- Assets affected: NIFTY50 (3 events), BANKNIFTY (2 events), ETHUSDT (2 events).

### 5.3 Documented Conservative Resolution Policy
When an ambiguous event occurs:
1. The candle is tagged in the ledger with `is_ambiguous = True`.
2. The engine assumes **adverse price excursion first**:
   - If in an **Uptrend**, the Low (downward excursion) is evaluated first to test for stop-loss / reversal before evaluating High.
   - If in a **Downtrend**, the High (upward excursion) is evaluated first to test for stop-loss / reversal before evaluating Low.
3. This eliminates favorable execution bias and ensures backtests reflect worst-case trade slippage.

---

## 6. PHASE 2 CONCLUSION

The Renko construction engine is mathematically validated, 100% non-repainting, causal, and verified against both reference standards and synthetic boundary cases.

**PHASE 2 IS DECLARED FULLY COMPLETE AND ACCEPTED.**

---

*Report Approved by: Chief Quantitative Research Officer & Algorithm Architecture Lead*  
*Project Titan — Universal Renko Research Engine*
