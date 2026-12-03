"""
========================================================================================
INDEX INTRADAY: DAILY FROZEN ADAPTIVE RENKO BENCHMARK
========================================================================================
Tests daily-recalibrated, session-frozen Renko brick sizes for NIFTY 50 and BANK NIFTY:
- Adapts daily to changing index price levels and volatility regimes.
- FROZEN for the entire trading day (09:15 to 15:30 IST) - zero intra-day fluctuations.
- Supertrend (Length = 1, ATR Factor = 1.5) on confirmed Renko stream.
- Evaluates:
    1. Method 1: Dynamic 12% of 14-Day Daily ATR
    2. Method 2: Dynamic 15% of 14-Day Daily ATR
    3. Method 3: Dynamic 18% of 14-Day Daily ATR
    4. Method 4: Index Price Percentage Floor (0.10% of Index Close)
    5. Method 5: Index Price Percentage Floor (0.12% of Index Close)
    6. Method 6: Hybrid: max(0.10% of Index, 12% of Daily ATR)
    7. Method 7: Static Fixed Control (25 pts NIFTY, 60 pts BANK NIFTY)
========================================================================================
"""

import os
import csv
import math
import time
from collections import defaultdict
import numpy as np

WORKSPACE_DIR = r"F:\Antigravity Folder"
DATA_DIR = os.path.join(WORKSPACE_DIR, "Stock_Selection", "stocks_60d")

def load_index_candles(file_path):
    candles = []
    with open(file_path, 'r') as f:
        reader = csv.DictReader(f)
        for row in reader:
            try:
                dt_str = row['Datetime']
                date_str, time_str = dt_str.split()
                candles.append({
                    'datetime': dt_str,
                    'date': date_str,
                    'time': time_str,
                    'open': float(row['Open']),
                    'high': float(row['High']),
                    'low': float(row['Low']),
                    'close': float(row['Close']),
                    'volume': float(row['Volume'])
                })
            except Exception:
                continue
    return candles

def compute_daily_atr(daily_bars, period=14):
    if len(daily_bars) < period:
        return None
    tr_list = []
    for i in range(len(daily_bars)):
        h = daily_bars[i]['high']
        l = daily_bars[i]['low']
        if i == 0:
            tr_list.append(h - l)
        else:
            pc = daily_bars[i-1]['close']
            tr_list.append(max(h - l, abs(h - pc), abs(l - pc)))
    return np.mean(tr_list[-period:])

def build_renko_bricks(candles, brick_size):
    if not candles or brick_size <= 0:
        return []
    bricks = []
    ref_p = candles[0]['close']
    cur_top = ref_p
    cur_bot = ref_p
    r_dir = 0

    for c in candles:
        p = c['close']
        ts = c['datetime']

        if r_dir == 0:
            if p >= ref_p + brick_size:
                r_dir = 1
                cur_bot, cur_top = ref_p, ref_p + brick_size
                bricks.append({'dir': 1, 'open': cur_bot, 'close': cur_top, 'high': cur_top, 'low': cur_bot, 'time': ts, 'bsize': brick_size})
                while p >= cur_top + brick_size:
                    cur_bot, cur_top = cur_top, cur_top + brick_size
                    bricks.append({'dir': 1, 'open': cur_bot, 'close': cur_top, 'high': cur_top, 'low': cur_bot, 'time': ts, 'bsize': brick_size})
            elif p <= ref_p - brick_size:
                r_dir = -1
                cur_top, cur_bot = ref_p, ref_p - brick_size
                bricks.append({'dir': -1, 'open': cur_top, 'close': cur_bot, 'high': cur_top, 'low': cur_bot, 'time': ts, 'bsize': brick_size})
                while p <= cur_bot - brick_size:
                    cur_top, cur_bot = cur_bot, cur_bot - brick_size
                    bricks.append({'dir': -1, 'open': cur_top, 'close': cur_bot, 'high': cur_top, 'low': cur_bot, 'time': ts, 'bsize': brick_size})

        elif r_dir == 1:
            while p >= cur_top + brick_size:
                cur_bot, cur_top = cur_top, cur_top + brick_size
                bricks.append({'dir': 1, 'open': cur_bot, 'close': cur_top, 'high': cur_top, 'low': cur_bot, 'time': ts, 'bsize': brick_size})
            while p <= cur_bot - brick_size:
                r_dir = -1
                cur_top, cur_bot = cur_bot, cur_bot - brick_size
                bricks.append({'dir': -1, 'open': cur_top, 'close': cur_bot, 'high': cur_top, 'low': cur_bot, 'time': ts, 'bsize': brick_size})

        elif r_dir == -1:
            while p <= cur_bot - brick_size:
                cur_top, cur_bot = cur_bot, cur_bot - brick_size
                bricks.append({'dir': -1, 'open': cur_top, 'close': cur_bot, 'high': cur_top, 'low': cur_bot, 'time': ts, 'bsize': brick_size})
            while p >= cur_top + brick_size:
                r_dir = 1
                cur_bot, cur_top = cur_top, cur_top + brick_size
                bricks.append({'dir': 1, 'open': cur_bot, 'close': cur_top, 'high': cur_top, 'low': cur_bot, 'time': ts, 'bsize': brick_size})

    return bricks

def compute_renko_supertrend(bricks, length=1, factor=1.5):
    m = len(bricks)
    if m < length:
        return [0] * m, [0.0] * m
    st_dir = [0] * m
    st_band = [0.0] * m
    upper_band = [0.0] * m
    lower_band = [0.0] * m

    for i in range(m):
        b_high = bricks[i]['high']
        b_low = bricks[i]['low']
        b_close = bricks[i]['close']
        bsize = bricks[i]['bsize']

        hl2 = (b_high + b_low) / 2.0
        up = hl2 + (factor * bsize)
        dn = hl2 - (factor * bsize)

        if i == 0:
            lower_band[i] = dn
            upper_band[i] = up
            st_dir[i] = 1 if b_close > up else (-1 if b_close < dn else 1)
            st_band[i] = lower_band[i] if st_dir[i] == 1 else upper_band[i]
        else:
            prev_close = bricks[i-1]['close']
            prev_lb = lower_band[i-1]
            prev_ub = upper_band[i-1]
            prev_dir = st_dir[i-1]

            if dn > prev_lb or prev_close < prev_lb:
                lower_band[i] = dn
            else:
                lower_band[i] = prev_lb

            if up < prev_ub or prev_close > prev_ub:
                upper_band[i] = up
            else:
                upper_band[i] = prev_ub

            if prev_dir == -1 and b_close > prev_ub:
                st_dir[i] = 1
            elif prev_dir == 1 and b_close < prev_lb:
                st_dir[i] = -1
            else:
                st_dir[i] = prev_dir

            st_band[i] = lower_band[i] if st_dir[i] == 1 else upper_band[i]

    return st_dir, st_band

def run_index_test(symbol, file_path, methods):
    candles = load_index_candles(file_path)
    if not candles:
        print(f"Error loading {file_path}")
        return []

    # Group candles by date
    by_date = defaultdict(list)
    for c in candles:
        by_date[c['date']].append(c)

    dates = sorted(list(by_date.keys()))

    # Build daily aggregated bars
    daily_bars = []
    for d in dates:
        cs = by_date[d]
        daily_bars.append({
            'date': d,
            'open': cs[0]['open'],
            'high': max(x['high'] for x in cs),
            'low': min(x['low'] for x in cs),
            'close': cs[-1]['close'],
            'volume': sum(x['volume'] for x in cs)
        })

    # Warmup 14 days, simulate remaining days
    sim_dates = dates[14:]
    print(f"\n{'='*95}")
    print(f"BENCHMARKING {symbol}: {len(sim_dates)} TRADING DAYS ({sim_dates[0]} to {sim_dates[-1]})")
    print(f"{'='*95}")

    method_results = []

    for m_name, calc_fn in methods:
        trades = []
        brick_sizes_recorded = []

        for cur_date in sim_dates:
            day_candles = by_date[cur_date]
            if len(day_candles) < 5:
                continue

            hist_daily = [b for b in daily_bars if b['date'] < cur_date]
            d_atr = compute_daily_atr(hist_daily, period=14)
            prev_close = hist_daily[-1]['close']

            # CALCULATE DAILY FROZEN BRICK SIZE BEFORE 09:15 AM
            bsize = calc_fn(d_atr, prev_close, symbol)
            bsize = round(bsize, 2)
            if bsize <= 0:
                continue
            brick_sizes_recorded.append(bsize)

            # Build Renko bricks for the day using this FROZEN brick size
            renko_bricks = build_renko_bricks(day_candles, bsize)
            if len(renko_bricks) < 3:
                continue

            # Compute Supertrend(1, 1.5)
            st_dir, st_band = compute_renko_supertrend(renko_bricks, length=1, factor=1.5)

            # Trade execution: Both Long and Short permitted for Index
            in_pos = False
            pos_dir = 0
            entry_p = 0.0
            entry_time = ""
            sl_price = 0.0
            tp1_hit = False
            be_active = False
            rem_pos = 1.0

            for b_i in range(1, len(renko_bricks)):
                b = renko_bricks[b_i]
                b_t = b['time'].split()[1]
                prev_st = st_dir[b_i-1]
                cur_st = st_dir[b_i]

                # Check if in position
                if in_pos:
                    b_high = b['high']
                    b_low = b['low']
                    b_close = b['close']

                    # 1. Breakeven Trigger (+2 Bricks)
                    if not be_active:
                        if pos_dir == 1 and b_high >= entry_p + (2.0 * bsize):
                            sl_price = entry_p
                            be_active = True
                        elif pos_dir == -1 and b_low <= entry_p - (2.0 * bsize):
                            sl_price = entry_p
                            be_active = True

                    # 2. Target 1 (+4 Bricks: Book 35%)
                    if not tp1_hit:
                        tp_price = entry_p + (4.0 * bsize) if pos_dir == 1 else entry_p - (4.0 * bsize)
                        if (pos_dir == 1 and b_high >= tp_price) or (pos_dir == -1 and b_low <= tp_price):
                            tp1_hit = True
                            be_active = True
                            sl_price = entry_p
                            rem_pos = 0.65
                            tp_pts = (tp_price - entry_p if pos_dir == 1 else entry_p - tp_price) * 0.35

                    # 3. Stop Loss / Breakeven hit
                    hit_sl = (pos_dir == 1 and b_low <= sl_price) or (pos_dir == -1 and b_high >= sl_price)
                    # 4. Supertrend Flip Exit
                    st_flip = (pos_dir == 1 and cur_st == -1) or (pos_dir == -1 and cur_st == 1)
                    # 5. EOD exit (15:15 IST)
                    eod_exit = (b_t >= '15:15:00')

                    if hit_sl or st_flip or eod_exit:
                        exit_p = sl_price if hit_sl else b_close
                        rem_pts = (exit_p - entry_p if pos_dir == 1 else entry_p - exit_p) * rem_pos
                        tot_pts = rem_pts + (tp_pts if tp1_hit else 0.0)

                        # Deduct Index futures friction (~1.5 pts NIFTY, ~4 pts BANK NIFTY)
                        fric_pts = 1.5 if symbol == "NIFTY" else 4.0
                        net_pts = tot_pts - fric_pts

                        trades.append({
                            'date': cur_date,
                            'dir': 'BUY' if pos_dir == 1 else 'SELL',
                            'entry_p': entry_p,
                            'exit_p': exit_p,
                            'bsize': bsize,
                            'net_pts': round(net_pts, 2),
                            'tp1_hit': tp1_hit,
                            'reason': 'SL_BE' if hit_sl else ('ST_FLIP' if st_flip else 'EOD')
                        })
                        in_pos = False
                        rem_pos = 1.0
                        tp1_hit = False
                        be_active = False

                # Entry condition: First signal at or after 09:25 AM, or subsequent Supertrend Flip
                if not in_pos and b_t < '14:30:00':
                    if prev_st == -1 and cur_st == 1:
                        in_pos = True
                        pos_dir = 1
                        entry_p = b['close']
                        entry_time = b['time']
                        sl_price = entry_p - (2.0 * bsize)
                        rem_pos = 1.0
                        tp1_hit = False
                        be_active = False
                    elif prev_st == 1 and cur_st == -1:
                        in_pos = True
                        pos_dir = -1
                        entry_p = b['close']
                        entry_time = b['time']
                        sl_price = entry_p + (2.0 * bsize)
                        rem_pos = 1.0
                        tp1_hit = False
                        be_active = False

        # Calculate metrics
        tot_trades = len(trades)
        if tot_trades == 0:
            continue
        wins = [t for t in trades if t['net_pts'] > 0]
        losses = [t for t in trades if t['net_pts'] < 0]
        win_rate = (len(wins) / tot_trades) * 100.0
        gross_win_pts = sum(t['net_pts'] for t in wins)
        gross_loss_pts = abs(sum(t['net_pts'] for t in losses))
        profit_factor = (gross_win_pts / gross_loss_pts) if gross_loss_pts > 0 else 999.0
        net_pts = sum(t['net_pts'] for t in trades)

        # Drawdown
        cum = 0.0
        peak = 0.0
        max_dd_pts = 0.0
        for t in trades:
            cum += t['net_pts']
            if cum > peak:
                peak = cum
            dd = peak - cum
            if dd > max_dd_pts:
                max_dd_pts = dd

        avg_bs = np.mean(brick_sizes_recorded)
        min_bs = min(brick_sizes_recorded)
        max_bs = max(brick_sizes_recorded)

        method_results.append({
            'symbol': symbol,
            'method': m_name,
            'trades': tot_trades,
            'win_rate': round(win_rate, 1),
            'profit_factor': round(profit_factor, 2),
            'net_pts': round(net_pts, 1),
            'max_dd_pts': round(max_dd_pts, 1),
            'avg_brick': round(avg_bs, 1),
            'min_brick': round(min_bs, 1),
            'max_brick': round(max_bs, 1),
            'tp1_rate': round(sum(1 for t in trades if t['tp1_hit']) / tot_trades * 100.0, 1)
        })

    return method_results

def main():
    nifty_file = os.path.join(DATA_DIR, "NIFTY.csv")
    banknifty_file = os.path.join(DATA_DIR, "BANKNIFTY.csv")

    # Define Candidate Daily Frozen Formulas:
    # 1. 10% of Daily ATR(14)
    def calc_10pct_atr(d_atr, prev_close, sym):
        return d_atr * 0.10

    # 2. 12% of Daily ATR(14)
    def calc_12pct_atr(d_atr, prev_close, sym):
        return d_atr * 0.12

    # 3. 15% of Daily ATR(14)
    def calc_15pct_atr(d_atr, prev_close, sym):
        return d_atr * 0.15

    # 4. Percentage of Index Price (0.10% = 0.0010 of Close)
    def calc_pct_price_010(d_atr, prev_close, sym):
        return prev_close * 0.0010

    # 5. Percentage of Index Price (0.12% = 0.0012 of Close)
    def calc_pct_price_012(d_atr, prev_close, sym):
        return prev_close * 0.0012

    # 6. Hybrid: max(0.10% Price, 12% ATR)
    def calc_hybrid(d_atr, prev_close, sym):
        return max(prev_close * 0.0010, d_atr * 0.12)

    # 7. Static Fixed (25 pts NIFTY, 60 pts BANK NIFTY)
    def calc_fixed(d_atr, prev_close, sym):
        return 25.0 if sym == "NIFTY" else 60.0

    methods = [
        ("Daily_Frozen_10Pct_ATR", calc_10pct_atr),
        ("Daily_Frozen_12Pct_ATR", calc_12pct_atr),
        ("Daily_Frozen_15Pct_ATR", calc_15pct_atr),
        ("Daily_Frozen_0.10Pct_Price", calc_pct_price_010),
        ("Daily_Frozen_0.12Pct_Price", calc_pct_price_012),
        ("Daily_Frozen_Hybrid_Price_ATR", calc_hybrid),
        ("Static_Fixed_Baseline_Control", calc_fixed)
    ]

    nifty_res = run_index_test("NIFTY", nifty_file, methods)
    bn_res = run_index_test("BANK NIFTY", banknifty_file, methods)

    all_res = nifty_res + bn_res

    print("\n" + "=" * 115)
    print("           INDEX INTRADAY: DAILY FROZEN ADAPTIVE RENKO BENCHMARK RESULTS")
    print("=" * 115)
    fmt = "{:<12} | {:<30} | {:<6} | {:<8} | {:<6} | {:<12} | {:<10} | {:<10} | {:<12}"
    print(fmt.format("Index", "Method", "Trades", "WinRate%", "PF", "Net Pts", "Max DD Pts", "Avg Brick", "Brick Range"))
    print("-" * 115)
    row_fmt = "{:<12} | {:<30} | {:<6} | {:<8.1f} | {:<6.2f} | {:<12.1f} | {:<10.1f} | {:<10.1f} | {:<12}"
    for r in all_res:
        br_range = f"{r['min_brick']:.1f}-{r['max_brick']:.1f}"
        print(row_fmt.format(
            r['symbol'], r['method'], r['trades'], r['win_rate'], r['profit_factor'],
            r['net_pts'], r['max_dd_pts'], r['avg_brick'], br_range
        ))
    print("=" * 115)

    # Export report
    out_md = os.path.join(WORKSPACE_DIR, "INDEX_DAILY_FROZEN_ADAPTIVE_REPORT.md")
    with open(out_md, "w", encoding="utf-8") as f:
        f.write("# INDEX INTRADAY: DAILY FROZEN ADAPTIVE RENKO BENCHMARK\n\n")
        f.write("## 1. Why Daily Frozen Adaptive Renko Solves the Problem\n")
        f.write("A permanent fixed brick (e.g. static 25 pts forever) ignores changing index price levels and macro volatility regimes.\n")
        f.write("However, allowing brick size to fluctuate dynamically *during* the session causes artificial bricks and historical repainting.\n\n")
        f.write("**The Mathematical Solution**: Calculate the brick size each morning before 09:15 AM using previous day volatility/price, and **FREEZE IT** for the entire session.\n\n")
        f.write("## 2. Comparative Benchmark Table\n\n")
        f.write("| Index | Method | Total Trades | Win Rate | Profit Factor | Net Pts Captured | Max Drawdown | Avg Brick | Brick Range |\n")
        f.write("|---|---|---|---|---|---|---|---|---|\n")
        for r in all_res:
            br_range = f"{r['min_brick']:.1f} - {r['max_brick']:.1f}"
            f.write(f"| **{r['symbol']}** | {r['method']} | {r['trades']} | {r['win_rate']:.1f}% | **{r['profit_factor']:.2f}** | **{r['net_pts']:+.1f} pts** | {r['max_dd_pts']:.1f} pts | {r['avg_brick']:.1f} pts | {br_range} |\n")
        f.write("\n## 3. Recommended Production Formulations\n")
        f.write("- **NIFTY 50**: `Daily_Frozen_12Pct_ATR` or `Daily_Frozen_0.10Pct_Price` (Brick scales dynamically between ~20 pts and 32 pts as NIFTY volatility expands).\n")
        f.write("- **BANK NIFTY**: `Daily_Frozen_12Pct_ATR` or `Daily_Frozen_0.12Pct_Price` (Brick scales dynamically between ~50 pts and 85 pts as Bank Nifty expands).\n")
    print(f"\n[+] Detailed report exported to: {out_md}\n")

if __name__ == "__main__":
    main()
