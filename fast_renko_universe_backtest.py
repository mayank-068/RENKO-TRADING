import os
import sys
import glob
from pathlib import Path
import pandas as pd
import numpy as np

DATA_DIR = Path(r"F:\Antigravity Folder\Chart_Data_Master\stocks_1m_3y")
OUTPUT_DIR = Path(r"F:\Antigravity Folder\Chart_Data_Master")

NIFTY50_CONSTITUENTS = {
    'ADANIENT', 'ADANIPORTS', 'APOLLOHOSP', 'ASIANPAINT', 'AXISBANK', 'BAJAJ-AUTO',
    'BAJFINANCE', 'BAJAJFINSV', 'BEL', 'BHARTIARTL', 'BPCL', 'BRITANNIA', 'CIPLA',
    'COALINDIA', 'DRREDDY', 'EICHERMOT', 'GRASIM', 'HCLTECH', 'HDFCBANK', 'HDFCLIFE',
    'HEROMOTOCO', 'HINDALCO', 'HINDUNILVR', 'ICICIBANK', 'INDUSINDBK', 'INFY', 'ITC',
    'JSWSTEEL', 'KOTAKBANK', 'LT', 'M&M', 'MARUTI', 'NESTLEIND', 'NTPC', 'ONGC',
    'POWERGRID', 'RELIANCE', 'SBILIFE', 'SBIN', 'SHRIRAMFIN', 'SUNPHARMA', 'TATACONSUM',
    'TATAMOTORS', 'TATASTEEL', 'TCS', 'TECHM', 'TITAN', 'TRENT', 'ULTRACEMCO', 'WIPRO'
}

top_35_file = OUTPUT_DIR / "TOP_35_HIGH_BETA_INTRADAY_WATCHLIST.csv"
df_top35 = pd.read_csv(top_35_file)
TOP_35_SET = set(df_top35['symbol'].tolist())

csv_files = list(DATA_DIR.glob("*.csv"))
print(f"Total F&O CSVs: {len(csv_files)}", flush=True)

# Settings
SL_PCT = 0.006     # 0.6% Stop Loss
TARGET_PCT = 0.012 # 1.2% Target (1:2 R:R)
COST_PCT = 0.0005  # 0.05% Friction
TEST_DAYS = 250    # Past 250 trading days (~1 year)

print("Step 1: Pre-computing Renko Morning Bricks & Trade Outcomes per stock...", flush=True)
all_stock_days = []

for i, f in enumerate(csv_files, 1):
    sym = f.name.replace("_1m_3y.csv", "")
    if i % 50 == 0 or i == len(csv_files):
        print(f"  Processed {i}/{len(csv_files)} stocks...", flush=True)
        
    try:
        # Load only tail bars (~250 trading days * 375 bars ≈ 95,000 bars)
        df = pd.read_csv(f)
        if len(df) < 500:
            continue
        df = df.tail(TEST_DAYS * 380).copy()
        
        df['dt_str'] = df['datetime'].astype(str)
        df['date'] = df['dt_str'].str[:10]
        df['time'] = df['dt_str'].str[11:16]
        
        for dt, group in df.groupby('date'):
            # 09:15 to 09:30 morning block
            m15 = group[(group['time'] >= '09:15') & (group['time'] <= '09:30')]
            if len(m15) < 10:
                continue
            
            open_915 = m15.iloc[0]['open']
            close_930 = m15.iloc[-1]['close']
            
            brick_size = open_915 * 0.004
            net_bricks = (close_930 - open_915) / brick_size
            
            # Post 09:30 trade window (09:31 to 15:15)
            post_930 = group[(group['time'] >= '09:31') & (group['time'] <= '15:15')]
            if post_930.empty:
                continue
            
            # Long Outcome
            long_stop = close_930 * (1 - SL_PCT)
            long_target = close_930 * (1 + TARGET_PCT)
            long_exit = None
            long_reason = None
            
            # Short Outcome
            short_stop = close_930 * (1 + SL_PCT)
            short_target = close_930 * (1 - TARGET_PCT)
            short_exit = None
            short_reason = None
            
            for _, bar in post_930.iterrows():
                h, l = bar['high'], bar['low']
                
                # Check Long
                if not long_exit:
                    if l <= long_stop:
                        long_exit = long_stop
                        long_reason = "SL"
                    elif h >= long_target:
                        long_exit = long_target
                        long_reason = "TARGET"
                        
                # Check Short
                if not short_exit:
                    if h >= short_stop:
                        short_exit = short_stop
                        short_reason = "SL"
                    elif l <= short_target:
                        short_exit = short_target
                        short_reason = "TARGET"
                        
                if long_exit and short_exit:
                    break
                    
            eod_c = post_930.iloc[-1]['close']
            if not long_exit:
                long_exit = eod_c
                long_reason = "EOD"
            if not short_exit:
                short_exit = eod_c
                short_reason = "EOD"
                
            long_ret = ((long_exit - close_930) / close_930) - COST_PCT
            short_ret = ((close_930 - short_exit) / close_930) - COST_PCT
            
            all_stock_days.append({
                "date": dt,
                "symbol": sym,
                "net_bricks": net_bricks,
                "long_ret_pct": long_ret * 100.0,
                "long_win": long_ret > 0,
                "long_reason": long_reason,
                "short_ret_pct": short_ret * 100.0,
                "short_win": short_ret > 0,
                "short_reason": short_reason
            })
    except Exception as e:
        continue

df_pool = pd.DataFrame(all_stock_days)
print(f"\nStep 1 Complete! Generated pool of {len(df_pool):,} stock-day opportunities across {df_pool['date'].nunique()} trading days.\n", flush=True)

# Step 2: Simulate Renko Selection across Universes
def evaluate_universe(filter_set, name):
    df_univ = df_pool if filter_set is None else df_pool[df_pool['symbol'].isin(filter_set)].copy()
    
    trades = []
    for dt, group in df_univ.groupby('date'):
        # Pick Top 2 Longs (highest net bricks >= 1.5)
        top_longs = group[group['net_bricks'] >= 1.5].sort_values(by="net_bricks", ascending=False).head(2)
        # Pick Top 2 Shorts (lowest net bricks <= -1.5)
        top_shorts = group[group['net_bricks'] <= -1.5].sort_values(by="net_bricks", ascending=True).head(2)
        
        for _, r in top_longs.iterrows():
            trades.append({
                "date": dt, "symbol": r['symbol'], "side": "LONG",
                "ret_pct": r['long_ret_pct'], "is_win": r['long_win'], "reason": r['long_reason']
            })
        for _, r in top_shorts.iterrows():
            trades.append({
                "date": dt, "symbol": r['symbol'], "side": "SHORT",
                "ret_pct": r['short_ret_pct'], "is_win": r['short_win'], "reason": r['short_reason']
            })
            
    df_t = pd.DataFrame(trades)
    total_trades = len(df_t)
    wins = len(df_t[df_t['is_win']])
    win_rate = (wins / total_trades) * 100.0 if total_trades > 0 else 0
    total_pnl = df_t['ret_pct'].sum()
    gross_win = df_t[df_t['ret_pct'] > 0]['ret_pct'].sum()
    gross_loss = abs(df_t[df_t['ret_pct'] < 0]['ret_pct'].sum())
    profit_factor = gross_win / gross_loss if gross_loss > 0 else np.nan
    target_hits = len(df_t[df_t['reason'] == 'TARGET'])
    target_hit_rate = (target_hits / total_trades) * 100.0 if total_trades > 0 else 0
    sl_hits = len(df_t[df_t['reason'] == 'SL'])
    eod_exits = len(df_t[df_t['reason'] == 'EOD'])
    
    return {
        "Universe": name,
        "Universe Stock Count": df_univ['symbol'].nunique(),
        "Total Trades": total_trades,
        "Win Rate (%)": round(win_rate, 2),
        "Profit Factor": round(profit_factor, 2),
        "Target Hit Rate (%)": round(target_hit_rate, 2),
        "SL Hit Rate (%)": round((sl_hits / total_trades) * 100, 2),
        "EOD Exit Rate (%)": round((eod_exits / total_trades) * 100, 2),
        "Total Net Return (%)": round(total_pnl, 2),
        "Avg Trade Return (%)": round(total_pnl / total_trades, 3) if total_trades > 0 else 0
    }

non_nifty_set = set([s for s in df_pool['symbol'].unique() if s not in NIFTY50_CONSTITUENTS])

res1 = evaluate_universe(None, "All F&O (Full 218 Universe)")
res2 = evaluate_universe(non_nifty_set, "All F&O Exclude Nifty 50 (169 Stocks)")
res3 = evaluate_universe(TOP_35_SET, "Top 35 High-Beta Curated Watchlist")

print("="*95)
print("HEAD-TO-HEAD COMPARISON: RENKO-BASED INTRADAY STOCK SELECTION")
print("="*95)
df_final = pd.DataFrame([res1, res2, res3])
print(df_final.to_string(index=False))

df_final.to_csv(OUTPUT_DIR / "RENKO_STOCK_SELECTION_UNIVERSE_COMPARISON.csv", index=False)
print(f"\nSaved comparison report to: RENKO_STOCK_SELECTION_UNIVERSE_COMPARISON.csv")
