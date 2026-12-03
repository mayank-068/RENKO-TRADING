import os
import sys
import glob
from pathlib import Path
import pandas as pd
import numpy as np

DATA_DIR = Path(r"F:\Antigravity Folder\Chart_Data_Master\stocks_1m_3y")
OUTPUT_DIR = Path(r"F:\Antigravity Folder\Chart_Data_Master")

# 1. Define Constituent Universes
NIFTY50_CONSTITUENTS = {
    'ADANIENT', 'ADANIPORTS', 'APOLLOHOSP', 'ASIANPAINT', 'AXISBANK', 'BAJAJ-AUTO',
    'BAJFINANCE', 'BAJAJFINSV', 'BEL', 'BHARTIARTL', 'BPCL', 'BRITANNIA', 'CIPLA',
    'COALINDIA', 'DRREDDY', 'EICHERMOT', 'GRASIM', 'HCLTECH', 'HDFCBANK', 'HDFCLIFE',
    'HEROMOTOCO', 'HINDALCO', 'HINDUNILVR', 'ICICIBANK', 'INDUSINDBK', 'INFY', 'ITC',
    'JSWSTEEL', 'KOTAKBANK', 'LT', 'M&M', 'MARUTI', 'NESTLEIND', 'NTPC', 'ONGC',
    'POWERGRID', 'RELIANCE', 'SBILIFE', 'SBIN', 'SHRIRAMFIN', 'SUNPHARMA', 'TATACONSUM',
    'TATAMOTORS', 'TATASTEEL', 'TCS', 'TECHM', 'TITAN', 'TRENT', 'ULTRACEMCO', 'WIPRO'
}

# Load Top 35 Watchlist
top_35_file = OUTPUT_DIR / "TOP_35_HIGH_BETA_INTRADAY_WATCHLIST.csv"
df_top35 = pd.read_csv(top_35_file)
TOP_35_SET = set(df_top35['symbol'].tolist())

all_csv_files = list(DATA_DIR.glob("*.csv"))
ALL_FNO_SYMBOLS = [f.name.replace("_1m_3y.csv", "") for f in all_csv_files]
NON_NIFTY50_SYMBOLS = [s for s in ALL_FNO_SYMBOLS if s not in NIFTY50_CONSTITUENTS]

print(f"Total All F&O Stocks: {len(ALL_FNO_SYMBOLS)}")
print(f"Non-NIFTY 50 F&O Stocks: {len(NON_NIFTY50_SYMBOLS)}")
print(f"Top 35 High-Beta Watchlist: {len(TOP_35_SET)}")

# 2. Fast Renko Metric Calculation
# For 1-minute bars between 09:15 and 09:30:
# Brick size = 0.4% of 09:15 Open price
# Net Bricks = (Close_930 - Open_915) / (0.004 * Open_915)
# This gives the exact number of directional bricks formed in the opening 15 minutes!

# Backtest Settings
SL_PCT = 0.006     # 0.6% Stop Loss
TARGET_PCT = 0.012 # 1.2% Target (1:2 R:R)
COST_PCT = 0.0005  # 0.05% round-trip brokerage & taxes

# To run a robust simulation, test across 250 trading days (~1 year)
TEST_DAYS = 250

print(f"\nLoading and simulating Renko Stock Selection across {TEST_DAYS} trading days...", flush=True)

# Load daily data across all stocks to align dates
all_stock_data = {}
for f in all_csv_files:
    sym = f.name.replace("_1m_3y.csv", "")
    df = pd.read_csv(f)
    df['dt_str'] = df['datetime'].astype(str)
    df['date'] = df['dt_str'].str[:10]
    df['time'] = df['dt_str'].str[11:16]
    all_stock_data[sym] = df

# Get trading dates from a liquid reference stock (e.g. SBIN or RELIANCE)
ref_dates = all_stock_data['SBIN']['date'].unique()[-TEST_DAYS:]

def run_renko_simulation(universe_symbols, universe_name):
    print(f"\nTesting: {universe_name} ({len(universe_symbols)} stocks)...", flush=True)
    trades = []
    
    for dt in ref_dates:
        # Step 1: Morning Renko Screening (09:15 to 09:30)
        day_candidates = []
        
        for sym in universe_symbols:
            if sym not in all_stock_data:
                continue
            df_sym = all_stock_data[sym]
            day_bars = df_sym[df_sym['date'] == dt]
            if len(day_bars) < 60:
                continue
            
            m15 = day_bars[(day_bars['time'] >= '09:15') & (day_bars['time'] <= '09:30')]
            if len(m15) < 10:
                continue
            
            open_915 = m15.iloc[0]['open']
            close_930 = m15.iloc[-1]['close']
            high_930 = m15['high'].max()
            low_930 = m15['low'].min()
            
            # Brick size = 0.4%
            brick_size = open_915 * 0.004
            net_bricks = (close_930 - open_915) / brick_size
            
            day_candidates.append({
                "symbol": sym,
                "net_bricks": net_bricks,
                "high_930": high_930,
                "low_930": low_930,
                "close_930": close_930,
                "open_915": open_915
            })
        
        if not day_candidates:
            continue
        
        df_c = pd.DataFrame(day_candidates)
        # Select Top 2 Longs (highest positive Renko bricks >= 2.0 bricks)
        top_longs = df_c[df_c['net_bricks'] >= 1.5].sort_values(by="net_bricks", ascending=False).head(2)
        # Select Top 2 Shorts (highest negative Renko bricks <= -2.0 bricks)
        top_shorts = df_c[df_c['net_bricks'] <= -1.5].sort_values(by="net_bricks", ascending=True).head(2)
        
        selected_trades = []
        for _, row in top_longs.iterrows():
            selected_trades.append((row['symbol'], "LONG", row['close_930']))
        for _, row in top_shorts.iterrows():
            selected_trades.append((row['symbol'], "SHORT", row['close_930']))
            
        # Step 2: Trade Execution from 09:31 to 15:15
        for sym, side, entry_p in selected_trades:
            df_sym = all_stock_data[sym]
            post_930 = df_sym[(df_sym['date'] == dt) & (df_sym['time'] >= '09:31') & (df_sym['time'] <= '15:15')]
            if post_930.empty:
                continue
            
            if side == "LONG":
                stop_p = entry_p * (1 - SL_PCT)
                target_p = entry_p * (1 + TARGET_PCT)
            else:
                stop_p = entry_p * (1 + SL_PCT)
                target_p = entry_p * (1 - TARGET_PCT)
                
            exit_p = None
            reason = None
            
            for _, bar in post_930.iterrows():
                h = bar['high']
                l = bar['low']
                c = bar['close']
                t = bar['time']
                
                if side == "LONG":
                    if l <= stop_p:
                        exit_p = stop_p
                        reason = "SL"
                        break
                    elif h >= target_p:
                        exit_p = target_p
                        reason = "TARGET"
                        break
                elif side == "SHORT":
                    if h >= stop_p:
                        exit_p = stop_p
                        reason = "SL"
                        break
                    elif l <= target_p:
                        exit_p = target_p
                        reason = "TARGET"
                        break
            
            if not exit_p:
                exit_p = post_930.iloc[-1]['close']
                reason = "EOD"
                
            if side == "LONG":
                net_ret = ((exit_p - entry_p) / entry_p) - COST_PCT
            else:
                net_ret = ((entry_p - exit_p) / entry_p) - COST_PCT
                
            trades.append({
                "date": dt,
                "symbol": sym,
                "side": side,
                "net_pnl_pct": net_ret * 100.0,
                "is_win": net_ret > 0,
                "reason": reason
            })
            
    df_res = pd.DataFrame(trades)
    total_t = len(df_res)
    wins = len(df_res[df_res['is_win']])
    win_rate = (wins / total_t) * 100.0 if total_t > 0 else 0
    total_pnl = df_res['net_pnl_pct'].sum()
    gross_win = df_res[df_res['net_pnl_pct'] > 0]['net_pnl_pct'].sum()
    gross_loss = abs(df_res[df_res['net_pnl_pct'] < 0]['net_pnl_pct'].sum())
    profit_factor = gross_win / gross_loss if gross_loss > 0 else np.nan
    target_hits = len(df_res[df_res['reason'] == 'TARGET'])
    target_hit_rate = (target_hits / total_t) * 100.0 if total_t > 0 else 0
    
    return {
        "Universe": universe_name,
        "Total Stocks in Universe": len(universe_symbols),
        "Total Trades Executed": total_t,
        "Win Rate (%)": round(win_rate, 2),
        "Profit Factor": round(profit_factor, 2),
        "Target Hit Rate (%)": round(target_hit_rate, 2),
        "Total Net Return (%)": round(total_pnl, 2),
        "Avg Trade Return (%)": round(total_pnl / total_t, 3) if total_t > 0 else 0
    }

# Run backtests
res_all = run_renko_simulation(ALL_FNO_SYMBOLS, "All F&O (Full 218 Stocks)")
res_ex_nifty = run_renko_simulation(NON_NIFTY50_SYMBOLS, "All F&O Exclude Nifty 50 (168 Stocks)")
res_top35 = run_renko_simulation(list(TOP_35_SET), "Top 35 High-Beta Curated Watchlist")

print("\n" + "="*95)
print("FINAL VERDICT: RENKO STOCK SELECTION ACROSS 3 DIFFERENT UNIVERSES")
print("="*95)
df_final = pd.DataFrame([res_all, res_ex_nifty, res_top35])
print(df_final.to_string(index=False))

# Save results to CSV
out_summary = OUTPUT_DIR / "RENKO_STOCK_SELECTION_UNIVERSE_COMPARISON.csv"
df_final.to_csv(out_summary, index=False)
print(f"\nSaved comparison to {out_summary.name}!")
