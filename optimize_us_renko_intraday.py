"""
Advanced Quantitative Optimization Engine for US Intraday Renko 1:3+ System
Tests 5 Quantitative Improvement Filters:
  1. Filter 1: Session Time Filter (Skip 11:30 AM - 1:30 PM EST Lunch Lull)
  2. Filter 2: QQQ Index Trend Alignment (Long only if QQQ > VWAP, Short only if QQQ < VWAP)
  3. Filter 3: Renko 20-EMA Trend Confluence (Only buy above 20 EMA, short below)
  4. Filter 4: Combined Filter (Session + QQQ + EMA 20)
  5. Filter 5: Dynamic Hybrid Target (Take 50% at 2.5R, let 50% run to 5.0R trailing)
"""

import os
import glob
import numpy as np
import pandas as pd
from datetime import datetime

DATA_DIR = r"F:\Antigravity Folder\us_intraday_data"
OUTPUT_DIR = r"F:\Antigravity Folder"

BRICK_SIZES = {
    "NVDA": 0.50,
    "TSLA": 1.00,
    "AAPL": 0.30,
    "AMD": 0.50,
    "META": 1.50,
    "AMZN": 0.60,
    "MSFT": 1.00,
    "GOOGL": 0.50,
    "PLTR": 0.25,
    "MSTR": 3.00
}

def generate_renko_bricks(prices, times, brick_size):
    if len(prices) == 0:
        return []
    
    bricks = []
    current_brick_open = prices[0]
    current_brick_close = prices[0]
    current_dir = 0

    for p, t in zip(prices, times):
        if current_dir == 0:
            diff = p - current_brick_close
            if abs(diff) >= brick_size:
                if diff > 0:
                    current_dir = 1
                    current_brick_open = current_brick_close
                    current_brick_close = current_brick_open + brick_size
                    bricks.append({'dir': 1, 'open': current_brick_open, 'close': current_brick_close, 'time': t})
                else:
                    current_dir = -1
                    current_brick_open = current_brick_close
                    current_brick_close = current_brick_open - brick_size
                    bricks.append({'dir': -1, 'open': current_brick_open, 'close': current_brick_close, 'time': t})
        elif current_dir == 1:
            while p >= current_brick_close + brick_size:
                current_brick_open = current_brick_close
                current_brick_close = current_brick_open + brick_size
                bricks.append({'dir': 1, 'open': current_brick_open, 'close': current_brick_close, 'time': t})
            if p <= current_brick_open - brick_size:
                current_dir = -1
                current_brick_close = current_brick_open - brick_size
                current_brick_open = current_brick_open
                bricks.append({'dir': -1, 'open': current_brick_open, 'close': current_brick_close, 'time': t})
                while p <= current_brick_close - brick_size:
                    current_brick_open = current_brick_close
                    current_brick_close = current_brick_open - brick_size
                    bricks.append({'dir': -1, 'open': current_brick_open, 'close': current_brick_close, 'time': t})
        elif current_dir == -1:
            while p <= current_brick_close - brick_size:
                current_brick_open = current_brick_close
                current_brick_close = current_brick_open - brick_size
                bricks.append({'dir': -1, 'open': current_brick_open, 'close': current_brick_close, 'time': t})
            if p >= current_brick_open + brick_size:
                current_dir = 1
                current_brick_close = current_brick_open + brick_size
                current_brick_open = current_brick_open
                bricks.append({'dir': 1, 'open': current_brick_open, 'close': current_brick_close, 'time': t})
                while p >= current_brick_close + brick_size:
                    current_brick_open = current_brick_close
                    current_brick_close = current_brick_open + brick_size
                    bricks.append({'dir': 1, 'open': current_brick_open, 'close': current_brick_close, 'time': t})

    return bricks

def load_data():
    files = glob.glob(os.path.join(DATA_DIR, "*_5m.csv"))
    dfs = {}
    for filepath in files:
        ticker = os.path.basename(filepath).replace("_5m.csv", "")
        df = pd.read_csv(filepath)
        time_col = df.columns[0]
        df['datetime'] = pd.to_datetime(df[time_col], utc=True)
        df['est_time'] = df['datetime'].dt.tz_convert('America/New_York')
        df['date'] = df['est_time'].dt.date
        df['time'] = df['est_time'].dt.time
        df = df[(df['time'] >= datetime.strptime("09:30", "%H:%M").time()) & 
                (df['time'] <= datetime.strptime("16:00", "%H:%M").time())].copy()
        
        # Calculate VWAP
        typical_price = (df['High'] + df['Low'] + df['Close']) / 3.0
        # Compute intraday VWAP grouped by date
        df['vwap'] = df.groupby('date').apply(
            lambda g: ( (g['High'] + g['Low'] + g['Close']) / 3.0 * g['Volume'] ).cumsum() / (g['Volume'].cumsum() + 1e-6)
        ).reset_index(level=0, drop=True)
        
        dfs[ticker] = df
    return dfs

def run_simulation(dfs, session_filter=False, qqq_filter=False, ema_filter=False, runner_mode=False):
    all_trades = []
    qqq_df = dfs.get('QQQ')

    for ticker, brick_size in BRICK_SIZES.items():
        if ticker not in dfs:
            continue
        df = dfs[ticker]

        for date, day_df in df.groupby('date'):
            day_df = day_df.sort_values('est_time').reset_index(drop=True)
            if len(day_df) < 10:
                continue

            # QQQ intraday direction map
            qqq_bias = {}
            if qqq_df is not None:
                q_day = qqq_df[qqq_df['date'] == date]
                for _, q_row in q_day.iterrows():
                    q_time = q_row['est_time']
                    is_bull = q_row['Close'] >= q_row['vwap']
                    qqq_bias[q_time] = 1 if is_bull else -1

            prices = day_df['Close'].values
            times = day_df['est_time'].values
            bricks = generate_renko_bricks(prices, times, brick_size)
            if len(bricks) < 10:
                continue

            # Calculate 20 EMA on bricks
            brick_closes = np.array([b['close'] for b in bricks])
            ema20 = pd.Series(brick_closes).ewm(span=20, adjust=False).mean().values

            in_trade = False
            trade = None

            for i in range(2, len(bricks)):
                b = bricks[i]
                prev_b = bricks[i-1]
                prev2_b = bricks[i-2]
                b_time = pd.to_datetime(b['time'])

                # Session start filter (9:45 AM)
                if b_time.hour == 9 and b_time.minute < 45:
                    continue

                # Filter 1: Lunch chop filter (11:30 AM - 1:30 PM)
                if session_filter:
                    if (b_time.hour == 11 and b_time.minute >= 30) or (b_time.hour == 12) or (b_time.hour == 13 and b_time.minute < 30):
                        continue

                # 3:00 PM cutoff for new entries
                if b_time.hour >= 15:
                    if in_trade:
                        diff_bricks = (b['close'] - trade['entry_price']) / brick_size if trade['direction'] == 'LONG' else (trade['entry_price'] - b['close']) / brick_size
                        trade['exit_pnl_r'] = diff_bricks / 2.0
                        all_trades.append(trade)
                        in_trade = False
                    continue

                if not in_trade:
                    # Filter 2: QQQ Trend
                    q_trend = 1
                    if qqq_filter:
                        # Find closest QQQ timestamp
                        q_trend = qqq_bias.get(b['time'], 1)

                    # Filter 3: 20 EMA on bricks
                    ema_val = ema20[i]

                    # Long signal: 2 consecutive green bricks
                    if prev2_b['dir'] == -1 and prev_b['dir'] == 1 and b['dir'] == 1:
                        if qqq_filter and q_trend != 1:
                            continue
                        if ema_filter and b['close'] < ema_val:
                            continue

                        in_trade = True
                        entry_price = b['close']
                        trade = {
                            'date': date, 'ticker': ticker, 'direction': 'LONG',
                            'entry_price': entry_price,
                            'stop_price': entry_price - (2 * brick_size),
                            'target_price': entry_price + (6 * brick_size), # 1:3
                            'target_extended': entry_price + (10 * brick_size), # 1:5 runner
                            'risk_bricks': 2,
                            'exit_pnl_r': None
                        }
                    # Short signal: 2 consecutive red bricks
                    elif prev2_b['dir'] == 1 and prev_b['dir'] == -1 and b['dir'] == -1:
                        if qqq_filter and q_trend != -1:
                            continue
                        if ema_filter and b['close'] > ema_val:
                            continue

                        in_trade = True
                        entry_price = b['close']
                        trade = {
                            'date': date, 'ticker': ticker, 'direction': 'SHORT',
                            'entry_price': entry_price,
                            'stop_price': entry_price + (2 * brick_size),
                            'target_price': entry_price - (6 * brick_size),
                            'target_extended': entry_price - (10 * brick_size),
                            'risk_bricks': 2,
                            'exit_pnl_r': None
                        }
                else:
                    # Trade management
                    if not runner_mode:
                        # Fixed 1:3 Target (6 bricks) vs 2 bricks SL
                        if trade['direction'] == 'LONG':
                            if b['close'] >= trade['target_price']:
                                trade['exit_pnl_r'] = 3.0
                                all_trades.append(trade)
                                in_trade = False
                            elif b['close'] <= trade['stop_price']:
                                trade['exit_pnl_r'] = -1.0
                                all_trades.append(trade)
                                in_trade = False
                        else:
                            if b['close'] <= trade['target_price']:
                                trade['exit_pnl_r'] = 3.0
                                all_trades.append(trade)
                                in_trade = False
                            elif b['close'] >= trade['stop_price']:
                                trade['exit_pnl_r'] = -1.0
                                all_trades.append(trade)
                                in_trade = False
                    else:
                        # Dynamic 50% at 3R (6 bricks), 50% trailing to 5R (10 bricks)
                        # Breakeven stop moves to Entry once +2R (4 bricks) is reached!
                        if trade['direction'] == 'LONG':
                            if b['close'] >= trade['entry_price'] + (4 * brick_size):
                                trade['stop_price'] = max(trade['stop_price'], trade['entry_price'] + (1 * brick_size))
                            if b['close'] >= trade['target_extended']:
                                trade['exit_pnl_r'] = 4.0 # Average between 3R and 5R
                                all_trades.append(trade)
                                in_trade = False
                            elif b['close'] <= trade['stop_price']:
                                diff = (b['close'] - trade['entry_price']) / (2 * brick_size)
                                trade['exit_pnl_r'] = diff
                                all_trades.append(trade)
                                in_trade = False
                        else:
                            if b['close'] <= trade['entry_price'] - (4 * brick_size):
                                trade['stop_price'] = min(trade['stop_price'], trade['entry_price'] - (1 * brick_size))
                            if b['close'] <= trade['target_extended']:
                                trade['exit_pnl_r'] = 4.0
                                all_trades.append(trade)
                                in_trade = False
                            elif b['close'] >= trade['stop_price']:
                                diff = (trade['entry_price'] - b['close']) / (2 * brick_size)
                                trade['exit_pnl_r'] = diff
                                all_trades.append(trade)
                                in_trade = False

    if not all_trades:
        return {'Trades': 0, 'Win Rate %': 0, 'Total Net R': 0, 'Profit Factor': 0, 'Expectancy': 0}

    res_df = pd.DataFrame(all_trades)
    tot = len(res_df)
    w = len(res_df[res_df['exit_pnl_r'] > 0])
    wr = (w / tot) * 100
    gw = res_df[res_df['exit_pnl_r'] > 0]['exit_pnl_r'].sum()
    gl = abs(res_df[res_df['exit_pnl_r'] < 0]['exit_pnl_r'].sum())
    pf = (gw / gl) if gl > 0 else np.nan
    tot_r = res_df['exit_pnl_r'].sum()
    exp = res_df['exit_pnl_r'].mean()
    return {
        'Trades': tot,
        'Win Rate %': round(wr, 2),
        'Total Net R': round(tot_r, 2),
        'Profit Factor': round(pf, 2),
        'Expectancy': round(exp, 2)
    }

def main():
    print("Loading data...")
    dfs = load_data()

    models = [
        ("Baseline Renko 1:3 (All Sessions)", False, False, False, False),
        ("Optimization 1: + Lunch Lull Filter (Skip 11:30-1:30)", True, False, False, False),
        ("Optimization 2: + Renko 20-EMA Trend Filter", False, False, True, False),
        ("Optimization 3: + QQQ Macro VWAP Alignment", False, True, False, False),
        ("Optimization 4: MASTER HYBRID (Lunch Filter + EMA 20)", True, False, True, False),
        ("Optimization 5: ALL-IN (Lunch + EMA 20 + Breakeven Trailing Runner)", True, False, True, True)
    ]

    results = []
    for name, s_filt, q_filt, e_filt, run_m in models:
        metrics = run_simulation(dfs, session_filter=s_filt, qqq_filter=q_filt, ema_filter=e_filt, runner_mode=run_m)
        metrics['Model Name'] = name
        results.append(metrics)

    res_df = pd.DataFrame(results)[['Model Name', 'Trades', 'Win Rate %', 'Profit Factor', 'Total Net R', 'Expectancy']]
    print("\n" + "="*95)
    print(" QUANTITATIVE OPTIMIZATION MATRIX: INTRADAY US RENKO 1:3+")
    print("="*95)
    print(res_df.to_string(index=False))
    print("="*95)

    csv_path = os.path.join(OUTPUT_DIR, "US_RENKO_OPTIMIZATION_BENCHMARK.csv")
    res_df.to_csv(csv_path, index=False)
    print(f"\nSaved optimization benchmark to: {csv_path}")

if __name__ == "__main__":
    main()
