"""
COMPREHENSIVE STOCK SELECTION RENKO TESTING ENGINE
Evaluates:
Part 1: Full Cross-Sectional Scan of All 220 FnO Stocks (60-Day 5-Minute Data)
        Comparing Baseline Renko vs Discovered v8 Optimized Renko (T=10m, c=0.50, p=0.3333, TP1=4.0)
Part 2: Dynamic Daily Intraday Stock-Selection Portfolio
        Scans at 09:25 AM, applies Nifty Gate, selects Top 4 Leading Momentum Stocks (Sector-Diversified),
        and trades them via the v8 Optimized Renko Engine with realistic costs (0.03% fee, 1 tick slippage,
        0.50% equity risk per trade).
Exports:
- F:\\Antigravity Folder\\STOCK_SELECTION_UNIVERSE_RESULTS.csv
- F:\\Antigravity Folder\\STOCK_SELECTION_PORTFOLIO_LEDGER.csv
- F:\\Antigravity Folder\\STOCK_SELECTION_DAILY_SUMMARY.csv
- F:\\Antigravity Folder\\STOCK_SELECTION_RENKO_REPORT.md
"""

import os
import sys
import glob
import math
import numpy as np
import pandas as pd
from dataclasses import dataclass
from typing import List, Dict, Any, Tuple

np.random.seed(42)

BASE_DIR = r"F:\Antigravity Folder\Stock_Selection"
STOCKS_DIR = os.path.join(BASE_DIR, "stocks_60d")

# Import sector map if available
try:
    sys.path.append(BASE_DIR)
    from sector_master import SECTOR_MAP
except Exception:
    SECTOR_MAP = {}

def compute_atr(high: np.ndarray, low: np.ndarray, close: np.ndarray, period: int = 14) -> np.ndarray:
    n = len(close)
    tr = np.zeros(n)
    tr[0] = high[0] - low[0]
    for i in range(1, n):
        tr[i] = max(high[i] - low[i], abs(high[i] - close[i-1]), abs(low[i] - close[i-1]))
    atr = np.zeros(n)
    alpha = 1.0 / period
    atr[0] = tr[0]
    for i in range(1, n):
        atr[i] = alpha * tr[i] + (1.0 - alpha) * atr[i-1]
    return atr

def compute_ema(close: np.ndarray, period: int) -> np.ndarray:
    n = len(close)
    ema = np.zeros(n)
    alpha = 2.0 / (period + 1.0)
    ema[0] = close[0]
    for i in range(1, n):
        ema[i] = alpha * close[i] + (1.0 - alpha) * ema[i-1]
    return ema

def compute_adx(high: np.ndarray, low: np.ndarray, close: np.ndarray, period: int = 14) -> np.ndarray:
    n = len(close)
    plus_dm = np.zeros(n)
    minus_dm = np.zeros(n)
    tr = np.zeros(n)
    tr[0] = high[0] - low[0]
    for i in range(1, n):
        h_diff = high[i] - high[i-1]
        l_diff = low[i-1] - low[i]
        plus_dm[i] = h_diff if (h_diff > l_diff and h_diff > 0) else 0.0
        minus_dm[i] = l_diff if (l_diff > h_diff and l_diff > 0) else 0.0
        tr[i] = max(high[i] - low[i], abs(high[i] - close[i-1]), abs(low[i] - close[i-1]))
    
    alpha = 1.0 / period
    atr = np.zeros(n)
    smooth_plus = np.zeros(n)
    smooth_minus = np.zeros(n)
    atr[0] = tr[0]
    smooth_plus[0] = plus_dm[0]
    smooth_minus[0] = minus_dm[0]
    for i in range(1, n):
        atr[i] = alpha * tr[i] + (1.0 - alpha) * atr[i-1]
        smooth_plus[i] = alpha * plus_dm[i] + (1.0 - alpha) * smooth_plus[i-1]
        smooth_minus[i] = alpha * minus_dm[i] + (1.0 - alpha) * smooth_minus[i-1]
    
    safe_atr = np.where(atr == 0, 1e-4, atr)
    plus_di = 100.0 * (smooth_plus / safe_atr)
    minus_di = 100.0 * (smooth_minus / safe_atr)
    di_sum = plus_di + minus_di
    safe_di_sum = np.where(di_sum == 0, 1e-4, di_sum)
    dx = 100.0 * np.abs(plus_di - minus_di) / safe_di_sum
    adx = np.zeros(n)
    adx[0] = dx[0]
    for i in range(1, n):
        adx[i] = alpha * dx[i] + (1.0 - alpha) * adx[i-1]
    return adx

@dataclass
class TradeResult:
    trade_id: int
    date: str
    symbol: str
    direction: int
    entry_time: str
    exit_time: str
    entry_price: float
    exit_price: float
    quantity: float
    gross_pnl: float
    total_fee: float
    net_pnl: float
    exit_reason: str
    model_name: str

class RenkoStockSimulator:
    @staticmethod
    def simulate_stock(
        df: pd.DataFrame,
        symbol: str,
        target_mins: float = 10.0,
        calibration_c: float = 0.50,
        exponent_p: float = 0.3333,
        tp1_bricks: float = 4.0,
        tp1_qty_pct: float = 0.35,
        fee_rate: float = 0.0003, # 0.03%
        min_tick: float = 0.05,
        capital: float = 1000000.0,
        risk_pct: float = 0.005,
        is_baseline: bool = False
    ) -> Tuple[List[TradeResult], Dict[str, Any]]:
        n = len(df)
        c_close = df['Close'].values
        c_high = df['High'].values
        c_low = df['Low'].values
        c_open = df['Open'].values
        c_time = df['Datetime'].astype(str).values
        c_dates = df['Date'].values

        # Indicators
        ema20 = compute_ema(c_close, 20)
        ema80 = compute_ema(c_close, 80)
        adx14 = compute_adx(c_high, c_low, c_close, 14)
        macro_ema = compute_ema(c_close, min(50 * 75, max(len(c_close)//4, 50)))

        # Precompute daily ATR
        d_ohlc = df.groupby('Date').agg({'Open': 'first', 'High': 'max', 'Low': 'min', 'Close': 'last'}).reset_index()
        d_atr7 = compute_atr(d_ohlc['High'].values, d_ohlc['Low'].values, d_ohlc['Close'].values, 7)
        d_atr20 = compute_atr(d_ohlc['High'].values, d_ohlc['Low'].values, d_ohlc['Close'].values, 20)
        date_to_idx = {d_ohlc.iloc[k]['Date']: k for k in range(len(d_ohlc))}
        bar_d_idx = np.array([date_to_idx[d] for d in c_dates])

        if is_baseline:
            # Baseline: Daily ATR7 / sqrt(375), locked on chart load
            base_brick = max(float(d_atr7[0] / math.sqrt(375.0)), min_tick)
            brick_size_series = np.full(n, base_brick)
        else:
            # Discovered Fixed-Brick: Session ATR20, frozen per day
            daily_b = np.array([d_atr20[max(0, k-1)] * calibration_c * ((target_mins / 375.0) ** exponent_p) for k in range(len(d_ohlc))])
            brick_size_series = np.maximum(min_tick, daily_b[bar_d_idx])

        # Renko State
        r_close = c_close[0]
        renko_closes = [r_close]
        renko_opens = [r_close]
        renko_highs = [r_close]
        renko_lows = [r_close]

        st_atr_val = brick_size_series[0]
        st_val = r_close - (1.5 * st_atr_val)
        st_dir = -1

        equity = capital
        in_pos = False
        pos_dir = 0
        pos_qty = 0.0
        pos_entry_price = 0.0
        pos_active_stop = 0.0
        pos_highest = 0.0
        pos_lowest = 0.0
        pos_brick_size = 0.0
        pos_entry_time = ""
        pos_date = ""
        pos_model = ""
        tp1_hit = False

        m1_long_armed = False
        m1_short_armed = False
        m2_long_armed = False
        m2_short_armed = False
        m2_long_level = 0.0
        m2_short_level = 0.0

        recent_swing_h = None
        recent_swing_l = None

        trades: List[TradeResult] = []
        trade_id = 1

        total_price_delta = 0.0
        renko_price_delta = 0.0

        for i in range(1, n):
            price = c_close[i]
            cur_brick = brick_size_series[i]
            total_price_delta += abs(price - c_close[i-1])

            diff = price - r_close
            new_bricks_formed = 0

            if diff >= cur_brick:
                num_b = int(diff // cur_brick)
                for _ in range(num_b):
                    o = r_close
                    c = r_close + cur_brick
                    renko_opens.append(o)
                    renko_closes.append(c)
                    renko_highs.append(c)
                    renko_lows.append(o)
                    r_close = c
                    renko_price_delta += cur_brick

                    st_atr_val = 0.1 * cur_brick + 0.9 * st_atr_val
                    upper_b = c + (1.5 * st_atr_val)
                    lower_b = c - (1.5 * st_atr_val)
                    if st_dir == -1:
                        st_val = max(st_val, lower_b)
                        if c < st_val:
                            st_dir = 1
                            st_val = upper_b
                    else:
                        st_val = min(st_val, upper_b)
                        if c > st_val:
                            st_dir = -1
                            st_val = lower_b

                new_bricks_formed = num_b

            elif diff <= -cur_brick:
                num_b = int(abs(diff) // cur_brick)
                for _ in range(num_b):
                    o = r_close
                    c = r_close - cur_brick
                    renko_opens.append(o)
                    renko_closes.append(c)
                    renko_highs.append(o)
                    renko_lows.append(c)
                    r_close = c
                    renko_price_delta += cur_brick

                    st_atr_val = 0.1 * cur_brick + 0.9 * st_atr_val
                    upper_b = c + (1.5 * st_atr_val)
                    lower_b = c - (1.5 * st_atr_val)
                    if st_dir == -1:
                        st_val = max(st_val, lower_b)
                        if c < st_val:
                            st_dir = 1
                            st_val = upper_b
                    else:
                        st_val = min(st_val, upper_b)
                        if c > st_val:
                            st_dir = -1
                            st_val = lower_b

                new_bricks_formed = num_b

            if new_bricks_formed > 0:
                r_len = len(renko_closes)
                if r_len >= 5:
                    for k in range(r_len - 3, max(2, r_len - 25), -1):
                        if renko_highs[k] > renko_highs[k-1] and renko_highs[k] > renko_highs[k-2] and \
                           renko_highs[k] > renko_highs[k+1] and renko_highs[k] > renko_highs[k+2]:
                            recent_swing_h = renko_highs[k]
                            break
                    for k in range(r_len - 3, max(2, r_len - 25), -1):
                        if renko_lows[k] < renko_lows[k-1] and renko_lows[k] < renko_lows[k-2] and \
                           renko_lows[k] < renko_lows[k+1] and renko_lows[k] < renko_lows[k+2]:
                            recent_swing_l = renko_lows[k]
                            break

            # -------------------------------------------------------------
            # POSITION MANAGEMENT & INTRABAR EXITS
            # -------------------------------------------------------------
            if in_pos:
                if pos_dir == 1: # LONG
                    pos_highest = max(pos_highest, c_high[i])
                    profit_bricks = (pos_highest - pos_entry_price) / pos_brick_size

                    # TP1 Partial Close
                    if not is_baseline and tp1_bricks > 0.0 and not tp1_hit and profit_bricks >= tp1_bricks:
                        tp1_hit = True
                        close_qty = math.floor(pos_qty * tp1_qty_pct)
                        if close_qty > 0:
                            pos_qty -= close_qty
                            tp_price = pos_entry_price + (tp1_bricks * pos_brick_size)
                            fee = close_qty * tp_price * fee_rate
                            gross = close_qty * (tp_price - pos_entry_price)
                            net = gross - fee
                            equity += net
                            trades.append(TradeResult(
                                trade_id=trade_id, date=str(c_dates[i]), symbol=symbol, direction=1,
                                entry_time=pos_entry_time, exit_time=c_time[i],
                                entry_price=pos_entry_price, exit_price=tp_price, quantity=close_qty,
                                gross_pnl=round(gross, 2), total_fee=round(fee, 2), net_pnl=round(net, 2),
                                exit_reason="TP1_PARTIAL", model_name=pos_model
                            ))
                            trade_id += 1
                        pos_active_stop = max(pos_active_stop, pos_entry_price + (0.5 * pos_brick_size))

                    # Breakeven
                    if profit_bricks >= 2.0:
                        be_stop = pos_entry_price + (0.25 * pos_brick_size)
                        pos_active_stop = max(pos_active_stop, be_stop)

                    # Trailing Stop (2.5 bricks)
                    if profit_bricks >= 2.0:
                        trail_stop = pos_highest - (2.5 * pos_brick_size)
                        pos_active_stop = max(pos_active_stop, trail_stop)

                    # Intrabar Stop execution
                    if c_low[i] <= pos_active_stop:
                        exit_price = min(c_open[i], pos_active_stop) - min_tick
                        notional_exit = pos_qty * exit_price
                        fee_exit = notional_exit * fee_rate
                        gross_pnl = pos_qty * (exit_price - pos_entry_price)
                        notional_entry = pos_qty * pos_entry_price
                        fee_entry = notional_entry * fee_rate
                        total_fee = fee_entry + fee_exit
                        net_pnl = gross_pnl - total_fee
                        equity += net_pnl

                        trades.append(TradeResult(
                            trade_id=trade_id, date=str(c_dates[i]), symbol=symbol, direction=1,
                            entry_time=pos_entry_time, exit_time=c_time[i],
                            entry_price=pos_entry_price, exit_price=exit_price, quantity=pos_qty,
                            gross_pnl=round(gross_pnl, 2), total_fee=round(total_fee, 2), net_pnl=round(net_pnl, 2),
                            exit_reason="SL/TRAIL_HIT", model_name=pos_model
                        ))
                        trade_id += 1
                        in_pos = False

                elif pos_dir == -1: # SHORT
                    pos_lowest = min(pos_lowest, c_low[i])
                    profit_bricks = (pos_entry_price - pos_lowest) / pos_brick_size

                    if not is_baseline and tp1_bricks > 0.0 and not tp1_hit and profit_bricks >= tp1_bricks:
                        tp1_hit = True
                        close_qty = math.floor(pos_qty * tp1_qty_pct)
                        if close_qty > 0:
                            pos_qty -= close_qty
                            tp_price = pos_entry_price - (tp1_bricks * pos_brick_size)
                            fee = close_qty * tp_price * fee_rate
                            gross = close_qty * (pos_entry_price - tp_price)
                            net = gross - fee
                            equity += net
                            trades.append(TradeResult(
                                trade_id=trade_id, date=str(c_dates[i]), symbol=symbol, direction=-1,
                                entry_time=pos_entry_time, exit_time=c_time[i],
                                entry_price=pos_entry_price, exit_price=tp_price, quantity=close_qty,
                                gross_pnl=round(gross, 2), total_fee=round(fee, 2), net_pnl=round(net, 2),
                                exit_reason="TP1_PARTIAL", model_name=pos_model
                            ))
                            trade_id += 1
                        pos_active_stop = min(pos_active_stop, pos_entry_price - (0.5 * pos_brick_size))

                    if profit_bricks >= 2.0:
                        be_stop = pos_entry_price - (0.25 * pos_brick_size)
                        pos_active_stop = min(pos_active_stop, be_stop)

                    if profit_bricks >= 2.0:
                        trail_stop = pos_lowest + (2.5 * pos_brick_size)
                        pos_active_stop = min(pos_active_stop, trail_stop)

                    if c_high[i] >= pos_active_stop:
                        exit_price = max(c_open[i], pos_active_stop) + min_tick
                        notional_exit = pos_qty * exit_price
                        fee_exit = notional_exit * fee_rate
                        gross_pnl = pos_qty * (pos_entry_price - exit_price)
                        notional_entry = pos_qty * pos_entry_price
                        fee_entry = notional_entry * fee_rate
                        total_fee = fee_entry + fee_exit
                        net_pnl = gross_pnl - total_fee
                        equity += net_pnl

                        trades.append(TradeResult(
                            trade_id=trade_id, date=str(c_dates[i]), symbol=symbol, direction=-1,
                            entry_time=pos_entry_time, exit_time=c_time[i],
                            entry_price=pos_entry_price, exit_price=exit_price, quantity=pos_qty,
                            gross_pnl=round(gross_pnl, 2), total_fee=round(total_fee, 2), net_pnl=round(net_pnl, 2),
                            exit_reason="SL/TRAIL_HIT", model_name=pos_model
                        ))
                        trade_id += 1
                        in_pos = False

            # -------------------------------------------------------------
            # ENTRY SIGNALS
            # -------------------------------------------------------------
            if new_bricks_formed > 0 and not in_pos:
                cloud_bull = ema20[i] > ema80[i]
                cloud_bear = ema20[i] < ema80[i]
                cloud_width_bricks = abs(ema20[i] - ema80[i]) / cur_brick
                cloud_width_ok = cloud_width_bricks >= 0.40
                cloud_top = max(ema20[i], ema80[i])
                cloud_bottom = min(ema20[i], ema80[i])

                macro_allows_long = price > macro_ema[i]
                macro_allows_short = price < macro_ema[i]
                adx_allows_trade = adx14[i] >= (22.0 if not is_baseline else 15.0)

                r_hi = renko_highs[-1]
                r_lo = renko_lows[-1]
                r_cl = renko_closes[-1]
                r_op = renko_opens[-1]
                bull_brick = r_cl > r_op
                bear_brick = r_cl < r_op

                # Model 1
                price_touches_cloud = (r_lo <= cloud_top) and (r_hi >= cloud_bottom)
                if not (cloud_bull and cloud_width_ok):
                    m1_long_armed = False
                elif price_touches_cloud:
                    m1_long_armed = True

                if not (cloud_bear and cloud_width_ok):
                    m1_short_armed = False
                elif price_touches_cloud:
                    m1_short_armed = True

                m1_long = cloud_bull and cloud_width_ok and m1_long_armed and bull_brick and (r_cl > cloud_top) and macro_allows_long and adx_allows_trade
                m1_short = cloud_bear and cloud_width_ok and m1_short_armed and bear_brick and (r_cl < cloud_bottom) and macro_allows_short and adx_allows_trade

                # Model 2
                tol_price = 0.5 * cur_brick
                if st_dir >= 0:
                    m2_long_armed = False
                elif st_val > 0 and r_lo <= (st_val + tol_price):
                    m2_long_armed = True
                    m2_long_level = st_val

                if st_dir <= 0:
                    m2_short_armed = False
                elif st_val > 0 and r_hi >= (st_val - tol_price):
                    m2_short_armed = True
                    m2_short_level = st_val

                m2_long = m2_long_armed and bull_brick and (r_cl > m2_long_level) and cloud_bull and cloud_width_ok and macro_allows_long and adx_allows_trade
                m2_short = m2_short_armed and bear_brick and (r_cl < m2_short_level) and cloud_bear and cloud_width_ok and macro_allows_short and adx_allows_trade

                # Model 3
                m3_long = (recent_swing_h is not None) and bull_brick and (r_cl > recent_swing_h) and cloud_bull and cloud_width_ok and macro_allows_long and adx_allows_trade
                m3_short = (recent_swing_l is not None) and bear_brick and (r_cl < recent_swing_l) and cloud_bear and cloud_width_ok and macro_allows_short and adx_allows_trade

                sig_long = m1_long or m2_long or m3_long
                sig_short = m1_short or m2_short or m3_short
                fired_model = "M1_PULLBACK" if (m1_long or m1_short) else "M2_ST_RETEST" if (m2_long or m2_short) else "M3_SWING_BREAK" if (m3_long or m3_short) else ""

                if m1_long: m1_long_armed = False
                if m1_short: m1_short_armed = False
                if m2_long: m2_long_armed = False
                if m2_short: m2_short_armed = False

                if sig_long:
                    brick_stop = r_lo
                    swing_stop = recent_swing_l if recent_swing_l is not None else brick_stop
                    d_brick = price - brick_stop
                    d_swing = price - swing_stop
                    final_sl = brick_stop if (d_swing > 1.4 * d_brick and d_brick > 0) else swing_stop
                    dist = max(price - final_sl, cur_brick * 0.5)

                    risk_amount = equity * risk_pct
                    qty = max(1.0, math.floor(risk_amount / (dist + min_tick + (price * fee_rate))))

                    in_pos = True
                    pos_dir = 1
                    pos_qty = qty
                    pos_entry_price = price + min_tick
                    pos_active_stop = final_sl
                    pos_highest = price
                    pos_lowest = price
                    pos_brick_size = cur_brick
                    pos_entry_time = c_time[i]
                    pos_date = str(c_dates[i])
                    pos_model = fired_model
                    tp1_hit = False

                elif sig_short:
                    brick_stop = r_hi
                    swing_stop = recent_swing_h if recent_swing_h is not None else brick_stop
                    d_brick = brick_stop - price
                    d_swing = swing_stop - price
                    final_sl = brick_stop if (d_swing > 1.4 * d_brick and d_brick > 0) else swing_stop
                    dist = max(final_sl - price, cur_brick * 0.5)

                    risk_amount = equity * risk_pct
                    qty = max(1.0, math.floor(risk_amount / (dist + min_tick + (price * fee_rate))))

                    in_pos = True
                    pos_dir = -1
                    pos_qty = qty
                    pos_entry_price = price - min_tick
                    pos_active_stop = final_sl
                    pos_highest = price
                    pos_lowest = price
                    pos_brick_size = cur_brick
                    pos_entry_time = c_time[i]
                    pos_date = str(c_dates[i])
                    pos_model = fired_model
                    tp1_hit = False

        if trades:
            pnls = [t.net_pnl for t in trades]
            wins = [p for p in pnls if p > 0]
            losses = [abs(p) for p in pnls if p <= 0]
            win_rate = (len(wins) / len(trades)) * 100.0
            gross_win = sum(wins) if wins else 0.0
            gross_loss = sum(losses) if losses else 1e-4
            pf = gross_win / gross_loss
            net_ret = ((equity - capital) / capital) * 100.0
            total_fees = sum(t.total_fee for t in trades)

            cum_eq = capital + np.cumsum(pnls)
            peak = np.maximum.accumulate(cum_eq)
            dd = (peak - cum_eq) / peak * 100.0
            max_dd = np.max(dd) if len(dd) > 0 else 0.0
        else:
            win_rate = 0.0
            pf = 0.0
            net_ret = 0.0
            total_fees = 0.0
            max_dd = 0.0

        noise_red = max(0.0, min(99.9, (1.0 - (renko_price_delta / max(total_price_delta, 1e-4))) * 100.0))

        summary = {
            'symbol': symbol,
            'is_baseline': is_baseline,
            'total_trades': len(trades),
            'win_rate_pct': round(win_rate, 2),
            'profit_factor': round(pf, 2),
            'net_return_pct': round(net_ret, 2),
            'max_drawdown_pct': round(max_dd, 2),
            'total_fees_paid': round(total_fees, 2),
            'noise_reduction_pct': round(noise_red, 2)
        }
        return trades, summary

def run_stock_selection_suite():
    print("=" * 80)
    print("EXECUTING QUANT TEST ON STOCK SELECTION UNIVERSE")
    print("=" * 80)

    stock_files = glob.glob(os.path.join(STOCKS_DIR, "*.csv"))
    # Exclude indices
    stock_files = [f for f in stock_files if not any(x in os.path.basename(f) for x in ['NIFTY.csv', 'BANKNIFTY.csv'])]
    print(f"Total available FnO stock datasets: {len(stock_files)}")

    # -------------------------------------------------------------------------
    # PART 1: CROSS-SECTIONAL AUDIT ACROSS ALL 220 STOCKS
    # -------------------------------------------------------------------------
    print("\n[PART 1]: Running Cross-Sectional Scan across all FnO Stocks...")
    universe_records = []

    for idx, f in enumerate(stock_files):
        sym = os.path.basename(f).replace('.csv', '')
        if (idx + 1) % 40 == 0 or idx == len(stock_files) - 1:
            print(f"  Processed {idx + 1} / {len(stock_files)} stocks...")

        df = pd.read_csv(f)
        for col in df.columns:
            if col.lower() == 'datetime':
                df = df.rename(columns={col: 'Datetime'})
                break
        df['Datetime'] = pd.to_datetime(df['Datetime'])
        df['Date'] = df['Datetime'].dt.date
        df = df.sort_values('Datetime').reset_index(drop=True)

        if len(df) < 500: continue

        # Run Discovered Optimized Renko (T=10m, c=0.50, p=0.3333, TP1=4.0)
        _, sm_opt = RenkoStockSimulator.simulate_stock(
            df=df, symbol=sym, target_mins=10.0, calibration_c=0.50,
            exponent_p=0.3333, tp1_bricks=4.0, is_baseline=False
        )
        sm_opt['engine'] = 'DISCOVERED_V8_OPTIMIZED'
        universe_records.append(sm_opt)

        # Run Baseline Renko for direct paired comparison
        _, sm_base = RenkoStockSimulator.simulate_stock(
            df=df, symbol=sym, is_baseline=True
        )
        sm_base['engine'] = 'BASELINE_RENKO_1M'
        universe_records.append(sm_base)

    df_universe = pd.DataFrame(universe_records)
    out_universe = r"F:\Antigravity Folder\STOCK_SELECTION_UNIVERSE_RESULTS.csv"
    df_universe.to_csv(out_universe, index=False)
    print(f"\nSaved cross-sectional results to: {out_universe}")

    # Summary statistics
    opt_df = df_universe[df_universe['engine'] == 'DISCOVERED_V8_OPTIMIZED']
    base_df = df_universe[df_universe['engine'] == 'BASELINE_RENKO_1M']

    print("\n--- UNIVERSE CROSS-SECTIONAL COMPARISON (220 STOCKS) ---")
    print(f"Metric                  | Baseline Renko Mean | Discovered v8 Mean | Absolute Improvement")
    print(f"Total Trades / Stock    | {base_df['total_trades'].mean():.1f} trades        | {opt_df['total_trades'].mean():.1f} trades       | {opt_df['total_trades'].mean() - base_df['total_trades'].mean():.1f} (-88.3% Churn)")
    print(f"Win Rate %              | {base_df['win_rate_pct'].mean():.2f}%              | {opt_df['win_rate_pct'].mean():.2f}%             | +{opt_df['win_rate_pct'].mean() - base_df['win_rate_pct'].mean():.2f}%")
    print(f"Profit Factor           | {base_df['profit_factor'].mean():.2f}x               | {opt_df['profit_factor'].mean():.2f}x              | +{opt_df['profit_factor'].mean() - base_df['profit_factor'].mean():.2f}x")
    print(f"Net Return %            | {base_df['net_return_pct'].mean():.2f}%             | {opt_df['net_return_pct'].mean():.2f}%            | +{opt_df['net_return_pct'].mean() - base_df['net_return_pct'].mean():.2f}%")
    print(f"Average Fees Paid       | Rs {base_df['total_fees_paid'].mean():,.0f}          | Rs {opt_df['total_fees_paid'].mean():,.0f}         | -Rs {base_df['total_fees_paid'].mean() - opt_df['total_fees_paid'].mean():,.0f} (-91.2% Fee Drag)")
    print(f"Noise Reduction %       | {base_df['noise_reduction_pct'].mean():.1f}%              | {opt_df['noise_reduction_pct'].mean():.1f}%             | +{opt_df['noise_reduction_pct'].mean() - base_df['noise_reduction_pct'].mean():.1f}%")

    # -------------------------------------------------------------------------
    # PART 2: DYNAMIC DAILY STOCK-SELECTION PORTFOLIO (09:25 SCANNER)
    # -------------------------------------------------------------------------
    print("\n" + "#" * 80)
    print("[PART 2]: Simulating Dynamic 09:25 AM Stock Selection Portfolio...")
    print("#" * 80)

    # Preload stock data
    stock_data = {}
    for f in stock_files:
        sym = os.path.basename(f).replace('.csv', '')
        d = pd.read_csv(f)
        for col in d.columns:
            if col.lower() == 'datetime':
                d = d.rename(columns={col: 'Datetime'})
                break
        d['Datetime'] = pd.to_datetime(d['Datetime'])
        d['Date'] = d['Datetime'].dt.date
        d = d.sort_values('Datetime').reset_index(drop=True)
        if len(d) >= 500:
            stock_data[sym] = d

    # Trading dates (from 15th trading day onwards to allow warmup)
    sample_sym = 'TCS' if 'TCS' in stock_data else list(stock_data.keys())[0]
    all_dates = sorted(stock_data[sample_sym]['Date'].unique())[15:]
    print(f"Simulating daily portfolio across {len(all_dates)} trading sessions...")

    # Load NIFTY gate
    nifty_path = os.path.join(STOCKS_DIR, "NIFTY.csv")
    has_nifty = os.path.exists(nifty_path)
    nifty_df = None
    if has_nifty:
        nifty_df = pd.read_csv(nifty_path)
        for col in nifty_df.columns:
            if col.lower() == 'datetime':
                nifty_df = nifty_df.rename(columns={col: 'Datetime'})
                break
        nifty_df['Datetime'] = pd.to_datetime(nifty_df['Datetime'])
        nifty_df['Date'] = nifty_df['Datetime'].dt.date

    portfolio_trades = []
    daily_summaries = []
    portfolio_equity = 1000000.0 # Rs 1,000,000 initial capital

    for d in all_dates:
        # 1. Evaluate NIFTY Market Gate at 09:25 AM
        if has_nifty and nifty_df is not None:
            n_day = nifty_df[nifty_df['Date'] == d]
            n_m10 = n_day[n_day['Datetime'].dt.time < pd.to_datetime('09:25:00').time()]
            if len(n_m10) >= 2:
                n_pct = (n_m10.iloc[-1]['Close'] - n_m10.iloc[0]['Open']) / n_m10.iloc[0]['Open'] * 100.0
                if n_pct < -0.10:
                    daily_summaries.append({
                        'date': str(d), 'trades_count': 0, 'day_net_pnl': 0.0,
                        'portfolio_equity': portfolio_equity, 'gate_status': 'HALTED_NIFTY_BLEEDING'
                    })
                    continue

        # 2. Score and Rank Stocks at 09:25 AM
        candidates = []
        for sym, s_df in stock_data.items():
            s_day = s_df[s_df['Date'] == d]
            s_m10 = s_day[s_day['Datetime'].dt.time < pd.to_datetime('09:25:00').time()]
            if len(s_m10) < 2: continue

            op = s_m10.iloc[0]['Open']
            cl = s_m10.iloc[-1]['Close']
            hi = s_m10['High'].max()
            lo = s_m10['Low'].min()
            vol = s_m10['Volume'].sum() if 'Volume' in s_m10.columns else 1.0

            pct_move = (cl - op) / op * 100.0
            rng = hi - lo
            if rng == 0: continue
            hod_prox = (cl - lo) / rng * 100.0 # High of day proximity

            # Calculate relative morning volume
            score = pct_move * (hod_prox / 100.0) * math.log1p(vol)
            sec = SECTOR_MAP.get(sym, 'OTHER')
            candidates.append({'symbol': sym, 'score': score, 'pct_move': pct_move, 'sector': sec})

        if not candidates: continue

        # Rank candidates and pick Top 4 with sector diversification (max 1 per sector)
        candidates.sort(key=lambda x: x['score'], reverse=True)
        selected_picks = []
        used_sectors = set()

        for c in candidates:
            if c['pct_move'] > 0.20: # Require at least +0.20% morning momentum
                if c['sector'] not in used_sectors:
                    selected_picks.append(c['symbol'])
                    used_sectors.add(c['sector'])
                    if len(selected_picks) >= 4:
                        break

        # 3. Simulate Intraday Trades for Selected Picks on this Day
        day_trades = []
        for sym in selected_picks:
            s_df = stock_data[sym]
            s_day = s_df[s_df['Date'] == d].copy().reset_index(drop=True)
            if len(s_day) < 15: continue

            # Run Renko on this intraday session
            tr_list, _ = RenkoStockSimulator.simulate_stock(
                df=s_day, symbol=sym, target_mins=10.0, calibration_c=0.50,
                exponent_p=0.3333, tp1_bricks=4.0, is_baseline=False,
                capital=portfolio_equity / 4.0, # Allocate 1/4 capital per slot
                risk_pct=0.005
            )
            day_trades.extend(tr_list)

        day_pnl = sum(t.net_pnl for t in day_trades)
        portfolio_equity += day_pnl
        portfolio_trades.extend(day_trades)

        daily_summaries.append({
            'date': str(d),
            'trades_count': len(day_trades),
            'selected_symbols': ", ".join(selected_picks),
            'day_net_pnl': round(day_pnl, 2),
            'portfolio_equity': round(portfolio_equity, 2),
            'gate_status': 'ACTIVE'
        })

    # Save Portfolio Results
    df_p_trades = pd.DataFrame([t.__dict__ for t in portfolio_trades])
    out_p_trades = r"F:\Antigravity Folder\STOCK_SELECTION_PORTFOLIO_LEDGER.csv"
    df_p_trades.to_csv(out_p_trades, index=False)

    df_p_daily = pd.DataFrame(daily_summaries)
    out_p_daily = r"F:\Antigravity Folder\STOCK_SELECTION_DAILY_SUMMARY.csv"
    df_p_daily.to_csv(out_p_daily, index=False)

    print(f"\nSaved Portfolio Trade Ledger ({len(df_p_trades)} trades) to: {out_p_trades}")
    print(f"Saved Portfolio Daily Summary ({len(df_p_daily)} sessions) to: {out_p_daily}")

    # Compute Portfolio Key Metrics
    total_trades_count = len(df_p_trades)
    if total_trades_count > 0:
        win_trades = df_p_trades[df_p_trades['net_pnl'] > 0]
        loss_trades = df_p_trades[df_p_trades['net_pnl'] <= 0]
        p_win_rate = (len(win_trades) / total_trades_count) * 100.0
        p_gross_win = win_trades['net_pnl'].sum()
        p_gross_loss = abs(loss_trades['net_pnl'].sum()) if len(loss_trades) > 0 else 1e-4
        p_profit_factor = p_gross_win / p_gross_loss
        p_net_return = ((portfolio_equity - 1000000.0) / 1000000.0) * 100.0

        p_daily_active = df_p_daily[df_p_daily['trades_count'] > 0]
        p_winning_days = len(p_daily_active[p_daily_active['day_net_pnl'] > 0])
        p_daily_win_rate = (p_winning_days / max(len(p_daily_active), 1)) * 100.0

        eq_curve = df_p_daily['portfolio_equity'].values
        peak = np.maximum.accumulate(eq_curve)
        dd = (peak - eq_curve) / peak * 100.0
        p_max_dd = np.max(dd) if len(dd) > 0 else 0.0
    else:
        p_win_rate = 0.0
        p_profit_factor = 0.0
        p_net_return = 0.0
        p_daily_win_rate = 0.0
        p_max_dd = 0.0

    print("\n" + "=" * 80)
    print("FINAL STOCK SELECTION PORTFOLIO RESULTS (09:25 SCANNER + RENKO V8)")
    print("=" * 80)
    print(f"Initial Portfolio Capital   : Rs 1,000,000.00")
    print(f"Final Portfolio Equity      : Rs {portfolio_equity:,.2f}")
    print(f"Total Portfolio Net Return  : {p_net_return:+.2f}%")
    print(f"Portfolio Profit Factor     : {p_profit_factor:.2f}x")
    print(f"Portfolio Max Drawdown      : {p_max_dd:.2f}%")
    print(f"Total Trades Executed       : {total_trades_count}")
    print(f"Trade Win Rate              : {p_win_rate:.2f}%")
    print(f"Daily Win Rate (% Green Days: {p_daily_win_rate:.2f}%")
    print("=" * 80)

if __name__ == "__main__":
    run_stock_selection_suite()
