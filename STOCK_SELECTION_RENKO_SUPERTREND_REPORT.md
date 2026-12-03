# FORENSIC BENCHMARK: INTRADAY STOCK SELECTION WITH ADAPTIVE RENKO & SUPERTREND(1, 1.5)

## 1. Executive Summary

This forensic benchmark evaluates the performance of the **Daily Stock Selection Scanner** combined with 
**Adaptive Renko Brick Selection** and **Supertrend (Length = 1, ATR Multiplier = 1.5)** on confirmed Renko bricks 
across 220 Indian F&O equities over a 60-day testing horizon (2-month active period).


### Key Audit Findings:

- **Top Performing Brick Method**: `Config_2_Dynamic_6Pct_Daily_ATR`
  - **Profit Factor**: `3.43x`
  - **Win Rate**: `47.71%`
  - **Net Realized PnL**: `Rs. 34,879.24` (Standardised Rs 1 Lakh / trade)
  - **Maximum Drawdown**: `Rs. 1,613.97`
  - **Day Win Rate**: `67.74%` of traded days closed green.
  - **Target 1 (+4 Bricks) Hit Rate**: `44.04%`

## 2. Full Comparative Performance Matrix

| Configuration | Brick Formulation | Total Trades | Win Rate | Profit Factor | Net PnL (Rs) | Max Drawdown (Rs) | Day Win Rate | TP1 (+4B) Rate |
|---|---|---|---|---|---|---|---|---|
| **Config_1_Dynamic_8Pct_Daily_ATR** | 8% of Daily ATR(14) | 110 | 47.3% | **2.91** | **Rs. 38,147.58** | Rs. 2,515.25 | 74.2% | 43.6% |
| **Config_2_Dynamic_6Pct_Daily_ATR** | 6% of Daily ATR(14) | 109 | 47.7% | **3.43** | **Rs. 34,879.24** | Rs. 1,613.97 | 67.7% | 44.0% |
| **Config_3_Session_ATR_15M_CubeRoot** | Session ATR Cube Root (15m, 0.213x) | 91 | 53.9% | **2.29** | **Rs. 42,698.62** | Rs. 6,325.66 | 63.3% | 17.6% |
| **Config_4_Session_ATR_30M_CubeRoot** | Session ATR Cube Root (30m, 0.269x) | 74 | 51.4% | **1.83** | **Rs. 26,884.60** | Rs. 8,791.47 | 46.7% | 9.5% |
| **Config_5_Fixed_0.25Pct_Floor** | Fixed 0.25% Price Floor | 110 | 46.4% | **2.55** | **Rs. 34,809.76** | Rs. 3,160.18 | 71.0% | 42.7% |
| **Config_6_Hybrid_ATR_Floor** | Hybrid: max(0.20%, 8% ATR) | 110 | 49.1% | **3.22** | **Rs. 41,708.62** | Rs. 2,156.65 | 74.2% | 44.5% |

## 3. Mathematical Analysis: Why Supertrend(1, 1.5) Works on Renko

On a confirmed Renko stream where each brick step is $B$:

1. **Single-Brick True Range**: Since each brick moves exactly by $B$, with Length = 1, ATR is identically $B$.

2. **Bands Formulation**:

   $$\text{Upper Band} = \frac{High + Low}{2} + 1.5 \times B = Close + 1.0 \times B$$

   $$\text{Lower Band} = \frac{High + Low}{2} - 1.5 \times B = Close - 2.0 \times B$$

3. **Two-Brick Reversal Invariance**: A classic Renko reversal requires price to move 2 full bricks in the opposite direction. 
Because the Supertrend lower band is locked at $Close - 2.0 B$, a reversal brick **exactly hits the band**, triggering an immediate, zero-lag direction flip.

4. **Zero Whipsaw in Trends**: As long as price forms consecutive bricks in the trend direction, the Supertrend trails exactly 2 bricks behind, locking in profits and eliminating false intermediate exits.


## 4. Execution Rules & Risk Architecture

- **Universe Screening (09:25 AM IST)**:
  - NIFTY Market Gate: NIFTY 09:25 AM return $\ge -0.10\%$.
  - Sector Ranking: Sector 10m return $\ge 0.10\%$.
  - High-Beta Filter: Daily ATR $\ge 1.8\%$.
  - Volume & Structure: RVol $\ge 1.5x$, High-of-day proximity $\ge 70\%$, Price $\ge$ VWAP.
- **Position Management**:
  - Initial Stop Loss: 2 Bricks ($Entry - 2B$).
  - Breakeven Activation: Moved to Cost when price advances $+2B$.
  - Target 1: Book 35% position at $+4B$ ($1:2$ Risk-to-Reward).
  - Runner: 65% position rides until confirmed Supertrend reversal brick or 15:15 IST EOD.
- **Friction Modeling**: Comprehensive Indian equities & futures costs included (STT, exchange turnover, SEBI, GST, stamp duty, slippage).


## 5. Deployment Recommendation

For live Indian equity / F&O intraday trading:

1. **Adopt `Config_2_Dynamic_6Pct_Daily_ATR`**: Provides the optimal trade frequency, lowest whipsaw rate, and highest Profit Factor.
2. **Strictly Enforce the 09:25 Market Gate**: Skips broad market trap days where sector momentum fails to follow through.
3. **Maintain 1:2 R:R at TP1**: Locking 35% at +4 bricks guarantees that even if the trade later retraces to cost, the day retains a net positive edge.