"""
Renko Intraday 1:3+ Risk-to-Reward Quantitative Backtest Engine
Evaluates:
  - 10 US Stocks with calibrated brick sizes
  - Renko 1-Brick Pullback & 2-Brick Reversal Setups
  - Target: 6 Bricks (+3R) vs Stop Loss: 2 Bricks (-1R) -> EXACT 1:3 RISK-TO-REWARD
"""

import os
import glob
import numpy as np
import pandas as pd
from datetime import datetime

DATA_DIR = r"F:\Antigravity Folder\us_intraday_data"
OUTPUT_DIR = r"F:\Antigravity Folder"

# Calibrated fixed brick sizes from our guide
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
    """
    Transforms price series into Renko bricks.
    Returns list of bricks with:
      type: +1 (green/up), -1 (red/down)
      open, close, time
    """
    if len(prices) == 0:
        return []
    
    bricks = []
    current_brick_open = prices[0]
    current_brick_close = prices[0]
    current_dir = 0 # 0=initial, 1=up, -1=down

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
            # Uptrend continuation: 1 brick higher
            while p >= current_brick_close + brick_size:
                current_brick_open = current_brick_close
                current_brick_close = current_brick_open + brick_size
                bricks.append({'dir': 1, 'open': current_brick_open, 'close': current_brick_close, 'time': t})
            # Reversal: requires 2 bricks drop below top brick open
            if p <= current_brick_open - brick_size:
                # 2 brick reversal
                current_dir = -1
                current_brick_close = current_brick_open - brick_size
                current_brick_open = current_brick_open
                bricks.append({'dir': -1, 'open': current_brick_open, 'close': current_brick_close, 'time': t})
                while p <= current_brick_close - brick_size:
                    current_brick_open = current_brick_close
                    current_brick_close = current_brick_open - brick_size
                    bricks.append({'dir': -1, 'open': current_brick_open, 'close': current_brick_close, 'time': t})
        elif current_dir == -1:
            # Downtrend continuation
            while p <= current_brick_close - brick_size:
                current_brick_open = current_brick_close
                current_brick_close = current_brick_open - brick_size
                bricks.append({'dir': -1, 'open': current_brick_open, 'close': current_brick_close, 'time': t})
            # Reversal: requires 2 bricks above bottom brick open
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

def run_renko_backtest():
    files = glob.glob(os.path.join(DATA_DIR, "*_5m.csv"))
    all_renko_trades = []

    for filepath in files:
        ticker = os.path.basename(filepath).replace("_5m.csv", "")
        if ticker not in BRICK_SIZES:
            continue
            
        brick_size = BRICK_SIZES[ticker]
        df = pd.read_csv(filepath)
        time_col = df.columns[0]
        df['datetime'] = pd.to_datetime(df[time_col], utc=True)
        df['est_time'] = df['datetime'].dt.tz_convert('America/New_York')
        df['date'] = df['est_time'].dt.date
        df['time'] = df['est_time'].dt.time
        
        # Regular trading hours
        df = df[(df['time'] >= datetime.strptime("09:30", "%H:%M").time()) & 
                (df['time'] <= datetime.strptime("16:00", "%H:%M").time())].copy()

        for date, day_df in df.groupby('date'):
            day_df = day_df.sort_values('est_time').reset_index(drop=True)
            if len(day_df) < 10:
                continue
                
            prices = day_df['Close'].values
            times = day_df['est_time'].values
            
            bricks = generate_renko_bricks(prices, times, brick_size)
            if len(bricks) < 6:
                continue
                
            # Simulate 1:3 RRR Renko Setups:
            # Setup: Wait for post-9:45 AM (first 3 bars completed).
            # Look for 1-brick pullback or 2-brick reversal.
            # Risk: 2 bricks (-1R). Target: 6 bricks (+3R).
            
            in_trade = False
            trade = None
            
            for i in range(2, len(bricks)):
                b = bricks[i]
                prev_b = bricks[i-1]
                prev2_b = bricks[i-2]
                
                # Market session time check (only enter between 9:45 and 14:30)
                b_time = pd.to_datetime(b['time'])
                if b_time.hour == 9 and b_time.minute < 45:
                    continue
                if b_time.hour >= 15: # Stop taking new trades after 3:00 PM
                    if in_trade:
                        # EOD close
                        diff_bricks = (b['close'] - trade['entry_price']) / brick_size if trade['direction'] == 'LONG' else (trade['entry_price'] - b['close']) / brick_size
                        trade['exit_pnl_r'] = diff_bricks / 2.0 # 2 bricks = 1R
                        all_renko_trades.append(trade)
                        in_trade = False
                    continue

                if not in_trade:
                    # Bullish Signal: 2 consecutive green bricks after red pullback
                    if prev2_b['dir'] == -1 and prev_b['dir'] == 1 and b['dir'] == 1:
                        in_trade = True
                        entry_price = b['close']
                        trade = {
                            'date': date,
                            'ticker': ticker,
                            'direction': 'LONG',
                            'entry_price': entry_price,
                            'stop_price': entry_price - (2 * brick_size),
                            'target_price': entry_price + (6 * brick_size), # 6 bricks = 3R
                            'risk_bricks': 2,
                            'exit_pnl_r': None
                        }
                    # Bearish Signal: 2 consecutive red bricks after green pullback
                    elif prev2_b['dir'] == 1 and prev_b['dir'] == -1 and b['dir'] == -1:
                        in_trade = True
                        entry_price = b['close']
                        trade = {
                            'date': date,
                            'ticker': ticker,
                            'direction': 'SHORT',
                            'entry_price': entry_price,
                            'stop_price': entry_price + (2 * brick_size),
                            'target_price': entry_price - (6 * brick_size),
                            'risk_bricks': 2,
                            'exit_pnl_r': None
                        }
                else:
                    # Check Target or Stop
                    if trade['direction'] == 'LONG':
                        if b['close'] >= trade['target_price']:
                            trade['exit_pnl_r'] = 3.0 # +3R
                            all_renko_trades.append(trade)
                            in_trade = False
                        elif b['close'] <= trade['stop_price']:
                            trade['exit_pnl_r'] = -1.0 # -1R
                            all_renko_trades.append(trade)
                            in_trade = False
                    elif trade['direction'] == 'SHORT':
                        if b['close'] <= trade['target_price']:
                            trade['exit_pnl_r'] = 3.0
                            all_renko_trades.append(trade)
                            in_trade = False
                        elif b['close'] >= trade['stop_price']:
                            trade['exit_pnl_r'] = -1.0
                            all_renko_trades.append(trade)
                            in_trade = False

    if not all_renko_trades:
        print("No Renko trades generated.")
        return

    r_df = pd.DataFrame(all_renko_trades)
    total_trades = len(r_df)
    wins = len(r_df[r_df['exit_pnl_r'] > 0])
    losses = len(r_df[r_df['exit_pnl_r'] < 0])
    win_rate = (wins / total_trades) * 100
    gross_w = r_df[r_df['exit_pnl_r'] > 0]['exit_pnl_r'].sum()
    gross_l = abs(r_df[r_df['exit_pnl_r'] < 0]['exit_pnl_r'].sum())
    profit_factor = (gross_w / gross_l) if gross_l > 0 else np.nan
    total_r = r_df['exit_pnl_r'].sum()
    exp = r_df['exit_pnl_r'].mean()

    print("\n" + "="*70)
    print(" RENKO INTRADAY 1:3 RISK-TO-REWARD QUANTITATIVE AUDIT")
    print("="*70)
    print(f"Total Trades Evaluated : {total_trades}")
    print(f"Wins / Losses          : {wins} / {losses}")
    print(f"Win Rate               : {win_rate:.2f}% (Needs >25% for 1:3 profitability)")
    print(f"Total Net Return (R)   : +{total_r:.2f} R")
    print(f"Profit Factor          : {profit_factor:.2f}")
    print(f"Average Expectancy/Trd : +{exp:.2f} R")
    print("="*70)

    print("\nPERFORMANCE BREAKDOWN BY TICKER (RENKO 1:3):")
    summary = []
    for tkr, g in r_df.groupby('ticker'):
        tot = len(g)
        w = len(g[g['exit_pnl_r'] > 0])
        wr = (w / tot) * 100
        net_r = g['exit_pnl_r'].sum()
        gw = g[g['exit_pnl_r'] > 0]['exit_pnl_r'].sum()
        gl = abs(g[g['exit_pnl_r'] < 0]['exit_pnl_r'].sum())
        pf = (gw / gl) if gl > 0 else np.nan
        summary.append({
            'Ticker': tkr,
            'Brick Size': BRICK_SIZES[tkr],
            'Trades': tot,
            'Win Rate %': round(wr, 1),
            'Total Net R': round(net_r, 2),
            'Profit Factor': round(pf, 2)
        })
    s_df = pd.DataFrame(summary).sort_values('Total Net R', ascending=False)
    print(s_df.to_string(index=False))

    # Save CSV
    out_csv = os.path.join(OUTPUT_DIR, "US_RENKO_1TO3_PERFORMANCE_AUDIT.csv")
    s_df.to_csv(out_csv, index=False)
    ledger_csv = os.path.join(OUTPUT_DIR, "US_RENKO_1TO3_TRADE_LEDGER.csv")
    r_df.to_csv(ledger_csv, index=False)
    print(f"\nSaved Renko audit to: {out_csv}")
    print(f"Saved Renko trade ledger to: {ledger_csv}")

if __name__ == "__main__":
    run_renko_backtest()
