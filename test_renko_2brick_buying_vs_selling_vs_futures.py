"""
Head-to-Head Benchmark: Intraday 2-Brick Renko System
OPTION BUYING vs OPTION SELLING vs LINEAR FUTURES
Assets: BTC (0.75% brick) & ETH (1.00% brick)
Data: 365 Days 1-Minute Data (525,600 candles each)

Vehicles Evaluated:
1. Option Buying (Debit Outright):
   - Bullish 2-Brick: Buy 0 DTE / 1 DTE Call (ATM Delta 0.50, OTM Delta 0.35, Far OTM Delta 0.20)
   - Bearish 2-Brick: Buy 0 DTE / 1 DTE Put (ATM Delta 0.50, OTM Delta 0.35, Far OTM Delta 0.20)
   - Exit: Invalidation when spot hits -1 brick SL, or Target when spot hits +2 bricks TP.
2. Option Buying (Debit Vertical Spread):
   - Bullish 2-Brick: Buy ATM Call, Sell OTM Call (+1 brick width)
   - Bearish 2-Brick: Buy ATM Put, Sell OTM Put (-1 brick width)
3. Option Selling (Credit Vertical Spread):
   - Bullish 2-Brick: Sell OTM Put Spread (Short at -1 brick, Long at -2 bricks)
   - Bearish 2-Brick: Sell OTM Call Spread (Short at +1 brick, Long at +2 bricks)
4. Linear Perpetual Futures:
   - Bullish 2-Brick: Long Futures with 1-brick SL, 2-brick TP
   - Bearish 2-Brick: Short Futures with 1-brick SL, 2-brick TP
"""

import sys
import os
import math
import numpy as np
import pandas as pd

def norm_cdf(x):
    return (1.0 + math.erf(x / math.sqrt(2.0))) / 2.0

def black_scholes_price(S, K, T, r, sigma, option_type='put'):
    if T <= 0.00001:
        return max(0.0, K - S) if option_type == 'put' else max(0.0, S - K)
    sigma = max(0.05, sigma)
    sqrt_T = math.sqrt(T)
    d1 = (math.log(S / K) + (r + 0.5 * sigma ** 2) * T) / (sigma * sqrt_T)
    d2 = d1 - sigma * sqrt_T
    if option_type == 'call':
        price = S * norm_cdf(d1) - K * math.exp(-r * T) * norm_cdf(d2)
    else:
        price = K * math.exp(-r * T) * norm_cdf(-d2) - S * norm_cdf(-d1)
    return max(0.0, price)

def run_head_to_head_2brick(coin='BTC', data_path='', bp=0.0075):
    print(f"\n=================================================================")
    print(f"--- RUNNING HEAD-TO-HEAD 2-BRICK AUDIT: {coin} (Brick = {bp*100:.2f}%) ---")
    print(f"=================================================================")
    
    df = pd.read_csv(data_path)
    df['open_time'] = pd.to_datetime(df['open_time'].astype(str).str[:19], utc=True)
    df = df.sort_values('open_time').reset_index(drop=True)
    
    close_arr = df['close'].values
    time_arr = df['open_time'].values
    n_bars = len(df)
    
    contract_mult = 1.0 if coin == 'BTC' else 10.0
    r = 0.04
    iv = 0.55 if coin == 'BTC' else 0.65
    fee_opt = 0.0003 # 0.03% Deribit taker fee
    fee_fut = 0.0005 # 0.05% Futures taker fee
    bid_ask_opt = 0.04 # 4% bid/ask slippage
    strike_step = 500 if coin == 'BTC' else 25
    
    # 1. Build 2-Brick Renko series
    renko_bricks = []
    curr_box = close_arr[0]
    curr_dir = 1
    
    for i in range(1, n_bars):
        spot = close_arr[i]
        bs = max(5.0 if coin == 'BTC' else 0.5, curr_box * bp)
        
        if curr_dir == 1:
            if spot >= curr_box + bs:
                num_up = int((spot - curr_box) // bs)
                for _ in range(num_up):
                    curr_box += bs
                    renko_bricks.append({'bar_idx': i, 'time': time_arr[i], 'dir': 1, 'box_price': curr_box, 'spot': spot, 'is_reversal': False})
            elif spot <= curr_box - 2.0 * bs:
                curr_box -= 2.0 * bs
                curr_dir = -1
                renko_bricks.append({'bar_idx': i, 'time': time_arr[i], 'dir': -1, 'box_price': curr_box, 'spot': spot, 'is_reversal': True})
                rem = (curr_box - spot)
                if rem >= bs:
                    for _ in range(int(rem // bs)):
                        curr_box -= bs
                        renko_bricks.append({'bar_idx': i, 'time': time_arr[i], 'dir': -1, 'box_price': curr_box, 'spot': spot, 'is_reversal': False})
        else:
            if spot <= curr_box - bs:
                num_down = int((curr_box - spot) // bs)
                for _ in range(num_down):
                    curr_box -= bs
                    renko_bricks.append({'bar_idx': i, 'time': time_arr[i], 'dir': -1, 'box_price': curr_box, 'spot': spot, 'is_reversal': False})
            elif spot >= curr_box + 2.0 * bs:
                curr_box += 2.0 * bs
                curr_dir = 1
                renko_bricks.append({'bar_idx': i, 'time': time_arr[i], 'dir': 1, 'box_price': curr_box, 'spot': spot, 'is_reversal': True})
                rem = (spot - curr_box)
                if rem >= bs:
                    for _ in range(int(rem // bs)):
                        curr_box += bs
                        renko_bricks.append({'bar_idx': i, 'time': time_arr[i], 'dir': 1, 'box_price': curr_box, 'spot': spot, 'is_reversal': False})
                        
    rb_df = pd.DataFrame(renko_bricks)
    reversals = rb_df[rb_df['is_reversal'] == True].reset_index(drop=True)
    print(f"Total Confirmed 2-Brick Reversals: {len(reversals)}")
    
    # We will test 5 distinct execution vehicles on identical signals:
    # 1. Linear Futures (1R Stop, 2R Target)
    # 2. Option Buying: ATM (Delta 0.50) Outright 1 DTE
    # 3. Option Buying: OTM (Delta 0.35) Outright 1 DTE
    # 4. Option Buying: Bull/Bear Call/Put Debit Spread
    # 5. Option Selling: Bull/Bear Credit Spread
    
    models = ['Futures (1:2 RR)', 'Option Buying (ATM Delta 0.50)', 'Option Buying (OTM Delta 0.35)', 'Option Buying (Debit Spread)', 'Option Selling (Credit Spread)']
    
    all_summaries = []
    buying_detailed_trades = []
    
    for m in models:
        trades = []
        in_pos = False
        pos_dir = 0
        entry_spot = 0.0
        entry_bar = 0
        entry_time = None
        curr_stop = 0.0
        curr_tp = 0.0
        
        # Option specific vars
        opt_k1 = 0.0
        opt_k2 = 0.0
        opt_entry_prem = 0.0
        opt_type = 'call'
        T_init = 1.0 / 365.0
        
        for b_i, b in rb_df.iterrows():
            b_spot = b['spot']
            b_idx = b['bar_idx']
            b_rev = b['is_reversal']
            b_dir = b['dir']
            b_time = pd.to_datetime(b['time'])
            bs = b['box_price'] * bp
            
            # Position Monitoring
            if in_pos:
                # Check Spot Stop Loss or Profit Target
                hit_sl = (pos_dir == 1 and b_spot <= curr_stop) or (pos_dir == -1 and b_spot >= curr_stop)
                hit_tp = (pos_dir == 1 and b_spot >= curr_tp) or (pos_dir == -1 and b_spot <= curr_tp)
                
                # Max duration 24h
                timeout = (b_idx - entry_bar) >= 1440
                
                if hit_sl or hit_tp or timeout:
                    exit_spot = curr_stop if hit_sl else (curr_tp if hit_tp else b_spot)
                    elapsed_frac = min(1.0, (b_idx - entry_bar) / 1440.0)
                    T_rem = max(0.00001, T_init * (1.0 - elapsed_frac))
                    
                    if m == 'Futures (1:2 RR)':
                        pnl = (exit_spot - entry_spot) if pos_dir == 1 else (entry_spot - exit_spot)
                        pnl *= contract_mult
                        fees = (entry_spot + exit_spot) * fee_fut * contract_mult
                        trades.append({'pnl': pnl - fees, 'win': (pnl - fees) > 0, 'dur': b_idx - entry_bar})
                        
                    elif m in ['Option Buying (ATM Delta 0.50)', 'Option Buying (OTM Delta 0.35)']:
                        # Outright Option
                        exit_raw = black_scholes_price(exit_spot, opt_k1, T_rem, r, iv, opt_type)
                        exit_prem = exit_raw * (1.0 - bid_ask_opt)
                        gross_pnl = (exit_prem - opt_entry_prem) * contract_mult
                        entry_fee = entry_spot * fee_opt * contract_mult
                        exit_fee = exit_spot * fee_opt * contract_mult if exit_prem > 0.001 else 0.0
                        net_pnl = gross_pnl - (entry_fee + exit_fee)
                        trades.append({'pnl': net_pnl, 'win': net_pnl > 0, 'dur': b_idx - entry_bar})
                        
                        if m == 'Option Buying (ATM Delta 0.50)':
                            buying_detailed_trades.append({
                                'entry_time': entry_time,
                                'exit_time': b_time,
                                'dir': 'BULL' if pos_dir==1 else 'BEAR',
                                'strike': opt_k1,
                                'entry_prem': round(opt_entry_prem, 2),
                                'exit_prem': round(exit_prem, 2),
                                'exit_reason': 'TARGET' if hit_tp else ('STOP' if hit_sl else 'TIMEOUT'),
                                'gross_pnl': round(gross_pnl, 2),
                                'fees': round(entry_fee + exit_fee, 2),
                                'net_pnl': round(net_pnl, 2)
                            })
                            
                    elif m == 'Option Buying (Debit Spread)':
                        # Buy ATM k1, Sell OTM k2
                        p1_curr = black_scholes_price(exit_spot, opt_k1, T_rem, r, iv, opt_type) * (1.0 - bid_ask_opt)
                        p2_curr = black_scholes_price(exit_spot, opt_k2, T_rem, r, iv, opt_type) * (1.0 + bid_ask_opt)
                        exit_spread_val = max(0.0, p1_curr - p2_curr)
                        gross_pnl = (exit_spread_val - opt_entry_prem) * contract_mult
                        fees = (entry_spot + exit_spot) * fee_opt * contract_mult * 2.0
                        net_pnl = gross_pnl - fees
                        trades.append({'pnl': net_pnl, 'win': net_pnl > 0, 'dur': b_idx - entry_bar})
                        
                    elif m == 'Option Selling (Credit Spread)':
                        # Short OTM k1, Long further OTM k2
                        p1_curr = black_scholes_price(exit_spot, opt_k1, T_rem, r, iv, opt_type) * (1.0 + bid_ask_opt)
                        p2_curr = black_scholes_price(exit_spot, opt_k2, T_rem, r, iv, opt_type) * (1.0 - bid_ask_opt)
                        exit_cost = max(0.0, p1_curr - p2_curr)
                        gross_pnl = (opt_entry_prem - exit_cost) * contract_mult
                        fees = (entry_spot + exit_spot) * fee_opt * contract_mult * 2.0
                        net_pnl = gross_pnl - fees
                        trades.append({'pnl': net_pnl, 'win': net_pnl > 0, 'dur': b_idx - entry_bar})
                        
                    in_pos = False
                    
            # Entry Trigger
            if not in_pos and b_rev:
                in_pos = True
                pos_dir = b_dir
                entry_spot = b_spot
                entry_bar = b_idx
                entry_time = b_time
                
                if pos_dir == 1:
                    curr_stop = entry_spot - bs
                    curr_tp = entry_spot + 2.0 * bs
                    opt_type = 'call'
                else:
                    curr_stop = entry_spot + bs
                    curr_tp = entry_spot - 2.0 * bs
                    opt_type = 'put'
                    
                if m == 'Option Buying (ATM Delta 0.50)':
                    opt_k1 = round(entry_spot / strike_step) * strike_step
                    raw_p = black_scholes_price(entry_spot, opt_k1, T_init, r, iv, opt_type)
                    opt_entry_prem = raw_p * (1.0 + bid_ask_opt)
                    
                elif m == 'Option Buying (OTM Delta 0.35)':
                    target_k = entry_spot * 1.01 if pos_dir == 1 else entry_spot * 0.99
                    opt_k1 = round(target_k / strike_step) * strike_step
                    raw_p = black_scholes_price(entry_spot, opt_k1, T_init, r, iv, opt_type)
                    opt_entry_prem = raw_p * (1.0 + bid_ask_opt)
                    
                elif m == 'Option Buying (Debit Spread)':
                    opt_k1 = round(entry_spot / strike_step) * strike_step
                    target_k2 = (entry_spot + 2.0 * bs) if pos_dir == 1 else (entry_spot - 2.0 * bs)
                    opt_k2 = round(target_k2 / strike_step) * strike_step
                    if opt_k2 == opt_k1:
                        opt_k2 = opt_k1 + (strike_step if pos_dir==1 else -strike_step)
                    raw_p1 = black_scholes_price(entry_spot, opt_k1, T_init, r, iv, opt_type) * (1.0 + bid_ask_opt)
                    raw_p2 = black_scholes_price(entry_spot, opt_k2, T_init, r, iv, opt_type) * (1.0 - bid_ask_opt)
                    opt_entry_prem = max(5.0 if coin=='BTC' else 0.5, raw_p1 - raw_p2)
                    
                elif m == 'Option Selling (Credit Spread)':
                    # Sell OTM at -1 brick (Put) or +1 brick (Call)
                    target_k1 = (entry_spot - bs) if pos_dir == 1 else (entry_spot + bs)
                    target_k2 = (entry_spot - 2.0 * bs) if pos_dir == 1 else (entry_spot + 2.0 * bs)
                    opt_k1 = round(target_k1 / strike_step) * strike_step
                    opt_k2 = round(target_k2 / strike_step) * strike_step
                    if opt_k2 == opt_k1:
                        opt_k2 = opt_k1 - (strike_step if pos_dir==1 else -strike_step)
                    opt_type_sell = 'put' if pos_dir == 1 else 'call'
                    raw_s1 = black_scholes_price(entry_spot, opt_k1, T_init, r, iv, opt_type_sell) * (1.0 - bid_ask_opt)
                    raw_s2 = black_scholes_price(entry_spot, opt_k2, T_init, r, iv, opt_type_sell) * (1.0 + bid_ask_opt)
                    opt_entry_prem = max(5.0 if coin=='BTC' else 0.5, raw_s1 - raw_s2)
                    opt_type = opt_type_sell
                    
        # Metrics
        tdf = pd.DataFrame(trades)
        n_t = len(tdf)
        wins = tdf[tdf['pnl'] > 0]
        losses = tdf[tdf['pnl'] <= 0]
        wr = len(wins) / n_t * 100.0 if n_t > 0 else 0
        gw = wins['pnl'].sum() if len(wins) > 0 else 0
        gl = abs(losses['pnl'].sum()) if len(losses) > 0 else 0
        pf = gw / gl if gl > 0 else 999.0
        npnl = tdf['pnl'].sum() if n_t > 0 else 0
        eq = tdf['pnl'].cumsum() if n_t > 0 else pd.Series([0])
        max_dd = (eq.cummax() - eq).max() if n_t > 0 else 0
        
        all_summaries.append({
            'Asset': coin,
            'Model Vehicle': m,
            'Trades': n_t,
            'Win Rate (%)': round(wr, 1),
            'Gross Win ($)': round(gw, 2),
            'Gross Loss ($)': round(gl, 2),
            'Profit Factor': round(pf, 3),
            'Net PnL ($)': round(npnl, 2),
            'Max Drawdown ($)': round(max_dd, 2)
        })
        
    res_df = pd.DataFrame(all_summaries)
    print(res_df.to_string(index=False))
    return res_df, pd.DataFrame(buying_detailed_trades)

if __name__ == '__main__':
    btc_p = r'F:\Antigravity Folder\COINS\BTCUSDT_1m_365d.csv'
    eth_p = r'F:\Antigravity Folder\COINS\ETHUSDT_1m_365d.csv'
    
    btc_res, btc_buy_j = run_head_to_head_2brick('BTC', btc_p, 0.0075)
    eth_res, eth_buy_j = run_head_to_head_2brick('ETH', eth_p, 0.0100)
    
    full_bench = pd.concat([btc_res, eth_res], ignore_index=True)
    full_bench.to_csv(r'F:\Antigravity Folder\RENKO_2BRICK_BUYING_VS_SELLING_VS_FUTURES_BENCHMARK.csv', index=False)
    
    btc_buy_j.to_csv(r'F:\Antigravity Folder\BTC_RENKO_2BRICK_OPTION_BUYING_TRADE_JOURNAL.csv', index=False)
    eth_buy_j.to_csv(r'F:\Antigravity Folder\ETH_RENKO_2BRICK_OPTION_BUYING_TRADE_JOURNAL.csv', index=False)
    print("\nSaved full benchmark & trade journals to F:\\Antigravity Folder\\.")
