"""
Renko Directional Option Selling vs Buying vs Futures Benchmark
Asset: BTC and ETH (1-Year 1-Minute Granular Data)
Models:
1. Directional Option Selling (Credit Spreads):
   - Bullish Renko: Sell OTM Put Spread (Delta ~0.20-0.25, Strike 1 ATR width)
   - Bearish Renko: Sell OTM Call Spread (Delta ~0.20-0.25, Strike 1 ATR width)
2. Directional Option Buying (Debit):
   - Bullish Renko: Buy OTM Call (Delta ~0.30-0.35)
   - Bearish Renko: Buy OTM Put (Delta ~0.30-0.35)
3. Directional Linear Futures:
   - Bullish Renko: Long Futures with 1.5 ATR Stop, 2.0 ATR Target
   - Bearish Renko: Short Futures with 1.5 ATR Stop, 2.0 ATR Target
"""

import sys
import os
import math
import numpy as np
import pandas as pd
from datetime import datetime

# Standard Normal CDF approximation
def norm_cdf(x):
    return (1.0 + math.erf(x / math.sqrt(2.0))) / 2.0

def black_scholes_price(S, K, T, r, sigma, option_type='put'):
    if T <= 0.0001:
        if option_type == 'put':
            return max(0.0, K - S)
        else:
            return max(0.0, S - K)
    
    sigma = max(0.05, sigma)
    sqrt_T = math.sqrt(T)
    d1 = (math.log(S / K) + (r + 0.5 * sigma ** 2) * T) / (sigma * sqrt_T)
    d2 = d1 - sigma * sqrt_T
    
    if option_type == 'call':
        price = S * norm_cdf(d1) - K * math.exp(-r * T) * norm_cdf(d2)
    else:
        price = K * math.exp(-r * T) * norm_cdf(-d2) - S * norm_cdf(-d1)
    return max(0.0, price)

def run_renko_directional_simulation(coin='BTC', data_path=''):
    print(f"\n=======================================================")
    print(f"--- RUNNING RENKO DIRECTIONAL AUDIT FOR {coin} ---")
    print(f"Data Source: {data_path}")
    print(f"=======================================================")
    
    df = pd.read_csv(data_path)
    # Ensure correct columns
    df['open_time'] = pd.to_datetime(df['open_time'].astype(str).str[:19], utc=True)
    df = df.sort_values('open_time').reset_index(drop=True)
    
    n_bars = len(df)
    print(f"Loaded {n_bars} 1-minute bars.")
    
    # 1. Resample to 15-minute or compute ATR on 15m to establish dynamic Renko brick size
    # In practice, intraday Renko for crypto works best with an ATR-based brick size (e.g., 0.35% to 0.50% of price)
    # Let's compute rolling 24h ATR(14)
    # For speed and precision:
    close_arr = df['close'].values
    high_arr = df['high'].values
    low_arr = df['low'].values
    time_arr = df['open_time'].values
    
    # Pre-calculate daily ATR approximation (every 1440 bars)
    # Brick size: 0.30% of price for BTC (~$200 on $65k), ~0.40% for ETH (~$12 on $3k)
    brick_pct = 0.0035 if coin == 'BTC' else 0.0045
    
    # Building Renko Bricks sequentially
    print(f"Building Renko Bricks (Brick Size = {brick_pct*100:.2f}% of spot)...")
    
    renko_bricks = [] # list of (bar_idx, time, brick_type: 1 for up, -1 for down, price_level)
    curr_renko_price = close_arr[0]
    
    for i in range(1, n_bars):
        spot = close_arr[i]
        brick_size = max(10.0 if coin == 'BTC' else 1.0, curr_renko_price * brick_pct)
        
        diff = spot - curr_renko_price
        if diff >= brick_size:
            num_bricks = int(diff // brick_size)
            for _ in range(num_bricks):
                curr_renko_price += brick_size
                renko_bricks.append({
                    'bar_idx': i,
                    'time': time_arr[i],
                    'direction': 1, # Up
                    'level': curr_renko_price,
                    'spot': spot
                })
        elif diff <= -brick_size:
            num_bricks = int(abs(diff) // brick_size)
            for _ in range(num_bricks):
                curr_renko_price -= brick_size
                renko_bricks.append({
                    'bar_idx': i,
                    'time': time_arr[i],
                    'direction': -1, # Down
                    'level': curr_renko_price,
                    'spot': spot
                })
                
    renko_df = pd.DataFrame(renko_bricks)
    print(f"Generated {len(renko_df)} Renko bricks over 365 days.")
    
    # 2. Renko Trend Engine:
    # A directional signal is generated upon 2 consecutive bricks in the same direction, or after a color reversal.
    # To avoid overtrading on chop, we require a 2-brick confirmation rule:
    # Bullish Signal: Direction changes to +1 and confirms (2 consecutive green bricks)
    # Bearish Signal: Direction changes to -1 and confirms (2 consecutive red bricks)
    
    signals = []
    curr_trend = 0
    consecutive_same = 0
    last_dir = 0
    
    for idx, row in renko_df.iterrows():
        d = row['direction']
        if d == last_dir:
            consecutive_same += 1
        else:
            consecutive_same = 1
            last_dir = d
            
        if consecutive_same >= 2 and curr_trend != d:
            curr_trend = d
            signals.append({
                'bar_idx': row['bar_idx'],
                'time': row['time'],
                'signal': 'BULL' if d == 1 else 'BEAR',
                'spot': row['spot']
            })
            
    signals_df = pd.DataFrame(signals)
    print(f"Identified {len(signals_df)} confirmed Renko trend change signals.")
    
    # Filter signals so that we don't open multiple trades simultaneously.
    # Once a trade is open, it runs until:
    # 1. Target hit (Take profit)
    # 2. Opposite Renko trend reversal signal
    # 3. Maximum holding duration / End of Day (24 hours max)
    
    # Let's run backtests for all 3 modes:
    # Mode A: Renko Directional Option Selling (Credit Spread)
    # Mode B: Renko Directional Option Buying (Debit Outright/Spread)
    # Mode C: Renko Directional Linear Futures
    
    # Model Parameters:
    contract_multiplier = 1.0 if coin == 'BTC' else 10.0
    r = 0.04
    iv = 0.55 if coin == 'BTC' else 0.65 # Deribit realized IV average
    fee_rate_opt = 0.0003 # 0.03% Deribit taker fee
    fee_rate_fut = 0.0005 # 0.05% Futures taker fee
    bid_ask_opt = 0.05 # 5% bid/ask slippage
    
    # Storage for trade results
    selling_trades = []
    buying_trades = []
    futures_trades = []
    
    # Iterate through signals
    # To accurately simulate, map signal bar_idx into 1-minute execution
    current_pos_end_idx = -1
    
    for s_idx, sig in signals_df.iterrows():
        start_idx = sig['bar_idx']
        if start_idx <= current_pos_end_idx:
            continue # already in a position
            
        signal_type = sig['signal']
        entry_spot = sig['spot']
        entry_time = pd.to_datetime(sig['time'])
        
        # Max horizon: 24h = 1440 bars or until next opposite signal
        # Find next opposite signal
        next_reversals = signals_df[(signals_df['bar_idx'] > start_idx) & (signals_df['signal'] != signal_type)]
        if len(next_reversals) > 0:
            reversal_bar_idx = next_reversals.iloc[0]['bar_idx']
        else:
            reversal_bar_idx = min(n_bars - 1, start_idx + 1440)
            
        max_bar_idx = min(n_bars - 1, start_idx + 1440, reversal_bar_idx)
        
        # -------------------------------------------------------------
        # 1. SIMULATE FUTURES
        # -------------------------------------------------------------
        # Futures: Stop at 1.5% from entry, Target at 3.0% (1:2 RR)
        fut_stop_pct = 0.015
        fut_tp_pct = 0.030
        
        if signal_type == 'BULL':
            fut_stop = entry_spot * (1.0 - fut_stop_pct)
            fut_tp = entry_spot * (1.0 + fut_tp_pct)
        else:
            fut_stop = entry_spot * (1.0 + fut_stop_pct)
            fut_tp = entry_spot * (1.0 - fut_tp_pct)
            
        fut_exit_price = None
        fut_exit_bar = max_bar_idx
        fut_exit_reason = 'REVERSAL'
        
        for b in range(start_idx + 1, max_bar_idx + 1):
            b_high = high_arr[b]
            b_low = low_arr[b]
            b_close = close_arr[b]
            
            if signal_type == 'BULL':
                if b_low <= fut_stop:
                    fut_exit_price = fut_stop
                    fut_exit_bar = b
                    fut_exit_reason = 'STOP'
                    break
                elif b_high >= fut_tp:
                    fut_exit_price = fut_tp
                    fut_exit_bar = b
                    fut_exit_reason = 'TARGET'
                    break
            else:
                if b_high >= fut_stop:
                    fut_exit_price = fut_stop
                    fut_exit_bar = b
                    fut_exit_reason = 'STOP'
                    break
                elif b_low <= fut_tp:
                    fut_exit_price = fut_tp
                    fut_exit_bar = b
                    fut_exit_reason = 'TARGET'
                    break
                    
        if fut_exit_price is None:
            fut_exit_price = close_arr[fut_exit_bar]
            
        # PnL for Futures
        fut_gross_pnl = (fut_exit_price - entry_spot) if signal_type == 'BULL' else (entry_spot - fut_exit_price)
        fut_gross_pnl *= contract_multiplier
        fut_fees = (entry_spot + fut_exit_price) * fee_rate_fut * contract_multiplier
        fut_net_pnl = fut_gross_pnl - fut_fees
        
        futures_trades.append({
            'entry_time': entry_time,
            'signal': signal_type,
            'entry_spot': entry_spot,
            'exit_spot': fut_exit_price,
            'exit_reason': fut_exit_reason,
            'gross_pnl': fut_gross_pnl,
            'fees': fut_fees,
            'net_pnl': fut_net_pnl,
            'duration_bars': fut_exit_bar - start_idx
        })
        
        # -------------------------------------------------------------
        # 2. SIMULATE DIRECTIONAL OPTION BUYING (DEBIT)
        # -------------------------------------------------------------
        # Buy 0 DTE / 1 DTE OTM Option (Delta ~0.30, ~1.0% OTM)
        # Bull: Buy Call Strike = Spot * 1.01
        # Bear: Buy Put Strike = Spot * 0.99
        T_init = 1.0 / 365.0 # 1 day to expiry
        opt_type_buy = 'call' if signal_type == 'BULL' else 'put'
        buy_strike = round((entry_spot * 1.01 if signal_type == 'BULL' else entry_spot * 0.99) / (500 if coin=='BTC' else 25)) * (500 if coin=='BTC' else 25)
        
        raw_entry_prem = black_scholes_price(entry_spot, buy_strike, T_init, r, iv, opt_type_buy)
        buy_entry_prem = raw_entry_prem * (1.0 + bid_ask_opt) # Buy at ask
        buy_fees_entry = entry_spot * fee_rate_opt * contract_multiplier
        
        # Exit simulation for Option Buying:
        # TP at +100% gain, Stop at -50% loss, or exit at Reversal / End
        buy_exit_bar = max_bar_idx
        buy_exit_prem = 0.0
        buy_exit_reason = 'REVERSAL'
        
        for b in range(start_idx + 1, max_bar_idx + 1):
            elapsed_frac = (b - start_idx) / 1440.0
            T_remain = max(0.0001, T_init * (1.0 - elapsed_frac))
            b_close = close_arr[b]
            current_prem = black_scholes_price(b_close, buy_strike, T_remain, r, iv, opt_type_buy)
            
            # Check TP / SL
            if current_prem >= buy_entry_prem * 2.0: # +100% profit
                buy_exit_prem = current_prem * (1.0 - bid_ask_opt)
                buy_exit_bar = b
                buy_exit_reason = 'TARGET'
                break
            elif current_prem <= buy_entry_prem * 0.50: # -50% loss
                buy_exit_prem = current_prem * (1.0 - bid_ask_opt)
                buy_exit_bar = b
                buy_exit_reason = 'STOP'
                break
                
        if buy_exit_prem == 0.0 and buy_exit_reason == 'REVERSAL':
            elapsed_frac = (buy_exit_bar - start_idx) / 1440.0
            T_remain = max(0.0001, T_init * (1.0 - elapsed_frac))
            current_prem = black_scholes_price(close_arr[buy_exit_bar], buy_strike, T_remain, r, iv, opt_type_buy)
            buy_exit_prem = current_prem * (1.0 - bid_ask_opt)
            
        buy_gross_pnl = (buy_exit_prem - buy_entry_prem) * contract_multiplier
        buy_fees_exit = close_arr[buy_exit_bar] * fee_rate_opt * contract_multiplier if buy_exit_prem > 0.001 else 0.0
        buy_net_pnl = buy_gross_pnl - (buy_fees_entry + buy_fees_exit)
        
        buying_trades.append({
            'entry_time': entry_time,
            'signal': signal_type,
            'strike': buy_strike,
            'entry_prem': buy_entry_prem,
            'exit_prem': buy_exit_prem,
            'exit_reason': buy_exit_reason,
            'gross_pnl': buy_gross_pnl,
            'fees': buy_fees_entry + buy_fees_exit,
            'net_pnl': buy_net_pnl,
            'duration_bars': buy_exit_bar - start_idx
        })
        
        # -------------------------------------------------------------
        # 3. SIMULATE DIRECTIONAL OPTION SELLING (CREDIT SPREAD)
        # -------------------------------------------------------------
        # Bull: Sell Put Spread (Short Put at Spot * 0.985, Long Put at Spot * 0.955)
        # Bear: Sell Call Spread (Short Call at Spot * 1.015, Long Call at Spot * 1.045)
        # Defined spread width ~ 3% of spot ($2,000 for BTC, $100 for ETH)
        spread_step = 500 if coin == 'BTC' else 25
        if signal_type == 'BULL':
            opt_type_sell = 'put'
            short_strike = round((entry_spot * 0.985) / spread_step) * spread_step
            long_strike = round((entry_spot * 0.955) / spread_step) * spread_step
            if short_strike <= long_strike:
                short_strike = long_strike + spread_step
        else:
            opt_type_sell = 'call'
            short_strike = round((entry_spot * 1.015) / spread_step) * spread_step
            long_strike = round((entry_spot * 1.045) / spread_step) * spread_step
            if long_strike <= short_strike:
                long_strike = short_strike + spread_step
                
        # Premium calculation
        short_raw = black_scholes_price(entry_spot, short_strike, T_init, r, iv, opt_type_sell)
        long_raw = black_scholes_price(entry_spot, long_strike, T_init, r, iv, opt_type_sell)
        
        # Sell short at bid (raw * 0.95), Buy long at ask (raw * 1.05)
        short_credit = short_raw * (1.0 - bid_ask_opt)
        long_debit = long_raw * (1.0 + bid_ask_opt)
        net_credit = max(5.0 if coin=='BTC' else 0.5, short_credit - long_debit)
        
        spread_width = abs(short_strike - long_strike)
        max_spread_loss = spread_width - net_credit
        
        sell_fees_entry = entry_spot * fee_rate_opt * contract_multiplier * 2.0
        
        # Option Selling Exit Rules:
        # Take Profit: Spread decays to 20% of net credit (80% profit captured)
        # Stop Loss: Spread expands to 2.0x net credit OR opposite Renko reversal closes spread
        sell_exit_bar = max_bar_idx
        sell_exit_cost = 0.0
        sell_exit_reason = 'REVERSAL'
        
        for b in range(start_idx + 1, max_bar_idx + 1):
            elapsed_frac = (b - start_idx) / 1440.0
            T_remain = max(0.0001, T_init * (1.0 - elapsed_frac))
            b_close = close_arr[b]
            
            s_curr = black_scholes_price(b_close, short_strike, T_remain, r, iv, opt_type_sell) * (1.0 + bid_ask_opt)
            l_curr = black_scholes_price(b_close, long_strike, T_remain, r, iv, opt_type_sell) * (1.0 - bid_ask_opt)
            curr_spread_val = max(0.0, s_curr - l_curr)
            
            # Check TP: 80% captured
            if curr_spread_val <= net_credit * 0.20:
                sell_exit_cost = curr_spread_val
                sell_exit_bar = b
                sell_exit_reason = 'TARGET_DECAY'
                break
            # Check SL: 2.0x credit
            elif curr_spread_val >= net_credit * 2.0:
                sell_exit_cost = min(max_spread_loss, curr_spread_val)
                sell_exit_bar = b
                sell_exit_reason = 'STOP'
                break
                
        if sell_exit_cost == 0.0 and sell_exit_reason == 'REVERSAL':
            elapsed_frac = (sell_exit_bar - start_idx) / 1440.0
            T_remain = max(0.0001, T_init * (1.0 - elapsed_frac))
            s_curr = black_scholes_price(close_arr[sell_exit_bar], short_strike, T_remain, r, iv, opt_type_sell) * (1.0 + bid_ask_opt)
            l_curr = black_scholes_price(close_arr[sell_exit_bar], long_strike, T_remain, r, iv, opt_type_sell) * (1.0 - bid_ask_opt)
            sell_exit_cost = min(max_spread_loss, max(0.0, s_curr - l_curr))
            
        sell_gross_pnl = (net_credit - sell_exit_cost) * contract_multiplier
        sell_fees_exit = close_arr[sell_exit_bar] * fee_rate_opt * contract_multiplier * 2.0 if sell_exit_cost > 1.0 else 0.0
        sell_net_pnl = sell_gross_pnl - (sell_fees_entry + sell_fees_exit)
        
        selling_trades.append({
            'entry_time': entry_time,
            'signal': signal_type,
            'short_strike': short_strike,
            'long_strike': long_strike,
            'net_credit': net_credit,
            'exit_cost': sell_exit_cost,
            'exit_reason': sell_exit_reason,
            'gross_pnl': sell_gross_pnl,
            'fees': sell_fees_entry + sell_fees_exit,
            'net_pnl': sell_net_pnl,
            'duration_bars': sell_exit_bar - start_idx
        })
        
        # Advance current_pos_end_idx to the latest exit across modes or the reversal point
        # For fair comparison across all 3 modes, lock position until the Renko reversal exit
        current_pos_end_idx = max(fut_exit_bar, buy_exit_bar, sell_exit_bar)
        
    # Convert to DataFrames and calculate performance summary
    df_fut = pd.DataFrame(futures_trades)
    df_buy = pd.DataFrame(buying_trades)
    df_sell = pd.DataFrame(selling_trades)
    
    def calc_metrics(df_res, mode_name):
        n = len(df_res)
        if n == 0:
            return {}
        wins = df_res[df_res['net_pnl'] > 0]
        losses = df_res[df_res['net_pnl'] <= 0]
        win_rate = len(wins) / n * 100.0
        gross_win = wins['net_pnl'].sum()
        gross_loss = abs(losses['net_pnl'].sum())
        pf = (gross_win / gross_loss) if gross_loss > 0 else 999.0
        net_profit = df_res['net_pnl'].sum()
        total_fees = df_res['fees'].sum()
        
        # Max Drawdown
        equity = df_res['net_pnl'].cumsum()
        peak = equity.cummax()
        dd = peak - equity
        max_dd = dd.max()
        
        return {
            'Asset': coin,
            'Mode': mode_name,
            'Total Trades': n,
            'Win Rate (%)': round(win_rate, 2),
            'Gross Win ($)': round(gross_win, 2),
            'Gross Loss ($)': round(gross_loss, 2),
            'Profit Factor': round(pf, 3),
            'Total Fees ($)': round(total_fees, 2),
            'Net Profit ($)': round(net_profit, 2),
            'Max Drawdown ($)': round(max_dd, 2)
        }
        
    m_sell = calc_metrics(df_sell, 'Renko Directional Option Selling (Credit)')
    m_buy = calc_metrics(df_buy, 'Renko Directional Option Buying (Debit)')
    m_fut = calc_metrics(df_fut, 'Renko Directional Linear Futures')
    
    print("\n--- RESULTS SUMMARY ---")
    summary_df = pd.DataFrame([m_sell, m_buy, m_fut])
    print(summary_df.to_string(index=False))
    
    return summary_df, df_sell, df_buy, df_fut

if __name__ == '__main__':
    btc_path = r'F:\Antigravity Folder\COINS\BTCUSDT_1m_365d.csv'
    eth_path = r'F:\Antigravity Folder\COINS\ETHUSDT_1m_365d.csv'
    
    btc_summary, btc_sell_trades, btc_buy_trades, btc_fut_trades = run_renko_directional_simulation('BTC', btc_path)
    eth_summary, eth_sell_trades, eth_buy_trades, eth_fut_trades = run_renko_directional_simulation('ETH', eth_path)
    
    full_benchmark = pd.concat([btc_summary, eth_summary], ignore_index=True)
    out_csv = r'F:\Antigravity Folder\RENKO_DIRECTIONAL_SELLING_VS_BUYING_BENCHMARK.csv'
    full_benchmark.to_csv(out_csv, index=False)
    print(f"\nSaved Benchmark to: {out_csv}")
    
    # Save Trade Ledgers for Selling
    btc_sell_trades.to_csv(r'F:\Antigravity Folder\BTC_RENKO_OPTION_SELLING_TRADE_JOURNAL.csv', index=False)
    eth_sell_trades.to_csv(r'F:\Antigravity Folder\ETH_RENKO_OPTION_SELLING_TRADE_JOURNAL.csv', index=False)
    print(f"Saved Trade Journals for BTC and ETH.")
