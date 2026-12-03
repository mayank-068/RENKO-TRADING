# FIXED 0.5% RENKO SPECIFICATION & VERIFICATION REPORT
## Mathematical Formulation, Microstructure Mechanics, and Test Verification

**Workspace Document**: `F:\Antigravity Folder\FIXED_RENKO_SPECIFICATION.md`  
**Automated Test Suite**: `F:\Antigravity Folder\tests\test_fixed_renko_builder.py` (5/5 Unit Tests Passing)  
**Implementation**: `F:\Antigravity Folder\Renko_Pivot_System\renko_builder.py`  
**Date**: November 25, 2026  
**Auditor**: Systematic Trading Architecture Team  

---

### 1. Mandatory Mathematical Configuration

The Fixed Renko brick size is defined strictly as:

$$\text{Fixed Brick Size} = \text{round}(\text{Previous Trading Session Close} \times 0.005, 2)$$

$$\text{Minimum Tick Constraint} = \max(0.05, \text{Fixed Brick Size})$$

#### Core Architectural Directives:
1. **Pre-Session Anchoring**: Brick size is calculated exclusively from the previous completed trading session close ($\text{PDC}$).
2. **Session-Level Freezing**: The brick size is frozen prior to the 09:15 open and remains strictly immutable throughout the entire intraday session.
3. **No Dynamic Adjustment**: Never use today's open price, current tick price, or intraday rolling ATR to alter brick size during market hours.
4. **Session Reset**: Recalculated only for the subsequent trading session using the newly finalized EOD close.

---

### 2. Microstructure & Construction Mechanics

#### A. Brick Formation & Continuity
- **Reference Anchor**: The sequence begins from the reference price (previous day close or 09:15 session open).
- **Bullish Continuation**: Once a bullish trend is established, a new green brick ($\text{dir} = +1$) is generated whenever price advances by at least $+1.0 \times \text{Brick Size}$ above the current brick top.
- **Bearish Continuation**: Once a bearish trend is established, a new red brick ($\text{dir} = -1$) is generated whenever price declines by at least $-1.0 \times \text{Brick Size}$ below the current brick bottom.
- **Price Jumps / Gaps**: If price gaps or expands across multiple brick sizes in a single tick/minute, the engine emits all intermediate discrete bricks in sequence, preserving exact step continuity.

#### B. The Classic 2-Brick Reversal Rule
To prevent false noise and whipsaw churn, Renko requires a **2-Brick Reversal Filter**:
- In an active **Bullish Trend** with top at $T$ and bottom at $B$ ($T - B = \text{Brick Size}$):
  $$\text{Bearish Reversal Price} = B - \text{Brick Size} = T - (2.0 \times \text{Brick Size})$$
  Price must decline two full bricks from the peak to establish a bearish reversal. Any price movement between $T$ and $B - \text{Brick Size}$ is considered noise and produces no new bricks.
- In an active **Bearish Trend** with bottom at $B$ and top at $T$:
  $$\text{Bullish Reversal Price} = T + \text{Brick Size} = B + (2.0 \times \text{Brick Size})$$
  Price must rise two full bricks from the trough to establish a bullish reversal.

#### C. Wick Handling & Renko Bricks
Classic Renko bricks are box-based and do not contain wicks in their core geometry:
- The brick high and low are defined identically by its structural open and close boundaries:
  - Bullish brick: $\text{Low} = \text{Open}$, $\text{High} = \text{Close}$.
  - Bearish brick: $\text{High} = \text{Open}$, $\text{Low} = \text{Close}$.
- Extraneous intra-brick fluctuations that do not complete the threshold are absorbed into the box as consolidation noise.

#### D. Intrabar vs. Candle-Close Confirmation
- **Candle-Close Mode (Standard Baseline)**: Evaluated strictly at the close of 1-minute or 5-minute bars. Eliminates false intra-candle wicks and ensures 100% reproducible historical and live data parity.
- **Tick/Intrabar Mode**: Evaluates every trade execution tick. When price crosses the threshold, the brick forms immediately. Both modes use identical mathematical boundary checking.

#### E. Session Transitions & Gap Openings
- At 09:15 IST each morning, the engine calculates the new brick size from the previous day's close ($\text{PDC}$).
- The opening gap (between PDC and 09:15 Open) is evaluated sequentially against the new frozen brick size. If the stock gaps up by 3 brick sizes, 3 consecutive bullish bricks are cleanly formed at 09:15:00, establishing opening direction.

#### F. Missing Candle Handling
- If a data vendor drops a candle or illiquid periods occur, the next received valid tick compares against the last finalized Renko boundary. No artificial bricks are interpolated until actual traded prices cross the boundary.

---

### 3. Automated Unit Test Verification

The test suite in `F:\Antigravity Folder\tests\test_fixed_renko_builder.py` validates five mandatory invariant properties:

```
----------------------------------------------------------------------
Ran 5 tests in 0.000s

OK
```

1. **`test_01_correct_05pct_calculation`**: Verified exact 0.5% calculation across diverse price ranges (₹10 to ₹2542.50) with 0.05 tick floor.
2. **`test_02_anchoring_and_freezing`**: Verified that extreme intraday price swings cannot alter the session-frozen brick size.
3. **`test_03_bullish_brick_formation`**: Verified sequential single and multi-brick continuation.
4. **`test_04_bearish_reversal_two_brick_rule`**: Verified that 2 full bricks drop are mandatory to trigger a direction flip from bullish to bearish.
5. **`test_05_historical_vs_live_parity`**: Verified 100% identical brick outputs between streaming live ticks and batch historical data.
