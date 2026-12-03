"""
Renko Brick Size & Trend Filter Optimization for Directional Option Selling
Investigating why small-brick Renko fails (fee drag + whipsaws) and how larger macro-Renko filters perform.
"""

import sys
import os
import math
import numpy as np
import pandas as pd

def norm_cdf(x):
    return (1.0 + math.erf(x / math.sqrt(2.0))) / 2.0

def black_scholes_price(S, K, T, r, sigma, option_type='put'):
    if T <= 0.0001:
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

def test_renko_variations(coin='BTC', data_path=''):
    df = pd.read_csv(data_path)
    df['open_time'] = pd.to_datetime(df['open_time'].astype(str).str[:19], utc=True)
    df = df.sort_values('open_time').reset_index(drop=True)
    
    close_arr = df['close'].values
    time_arr = df['open_time'].values
    n_bars = len(df)
    
    contract_multiplier = 1.0 if coin == 'BTC' else 10.0
    r = 0.04
    iv = 0.55 if coin == 'BTC' else 0.65
    fee_rate_opt = 0.0003
    bid_ask_opt = 0.05
    spread_step = 500 if coin == 'BTC' else 25
    
    # Test 4 brick size tiers:
    # 1. 0.35% (Hyper-scalping, ~1000 trades)
    # 2. 0.75% (Intraday Swing, ~400 trades)
    # 3. 1.25% (Session Trend, ~180 trades)
    # 4. 2.00% (Macro Regime, ~80 trades)
    
    brick_pcts = [0.0035, 0.0075, 0.0125, 0.0200]
    results = []
    
    for bp in brick_pcts:
        # Generate bricks
        curr_p = close_arr[0]
        bricks = []
        for i in range(1, n_bars):
            spot = close_arr[i]
            bs = max(10.0 if coin == 'BTC' else 1.0, curr_p * bp)
            diff = spot - curr_p
            if diff >= bs:
                nb = int(diff // bs)
                for _ in range(nb):
                    curr_p += bs
                    bricks.append({'bar_idx': i, 'time': time_arr[i], 'direction': 1, 'spot': spot})
            elif diff <= -bs:
                nb = int(abs(diff) // bs)
                for _ in range(nb):
                    curr_p -= bs
                    bricks.append({'bar_idx': i, 'time': time_arr[i], 'direction': -1, 'spot': spot})
                    
        # Signals: 2 brick confirmation
        sigs = []
        c_trend = 0
        c_same = 0
        last_d = 0
        for b in bricks:
            d = b['direction']
            if d == last_d:
                c_same += 1
            else:
                c_same = 1
                last_d = d
            if c_same >= 2 and c_trend != d:
                c_trend = d
                sigs.append({'bar_idx': b['bar_idx'], 'time': b['time'], 'signal': 'BULL' if d==1 else 'BEAR', 'spot': b['spot']})
                
        # Simulate Option Selling
        sig_df = pd.DataFrame(sigs)
        n_sigs = len(sig_df)
        
        pos_end_idx = -1
        trades = []
        
        for idx, sig in sig_df.iterrows():
            st_idx = sig['bar_idx']
            if st_idx <= pos_end_idx:
                continue
            
            sig_type = sig['signal']
            entry_spot = sig['spot']
            
            # Next opposite signal
            next_rev = sig_df[(sig_df['bar_idx'] > st_idx) & (sig_df['signal'] != sig_type)]
            rev_idx = next_rev.iloc[0]['bar_idx'] if len(next_rev) > 0 else min(n_bars - 1, st_idx + 1440)
            max_idx = min(n_bars - 1, st_idx + 1440, rev_idx)
            
            T_init = 1.0 / 365.0
            opt_type = 'put' if sig_type == 'BULL' else 'call'
            
            if sig_type == 'BULL':
                short_k = round((entry_spot * 0.985) / spread_step) * spread_step
                long_k = round((entry_spot * 0.955) / spread_step) * spread_step
                if short_k <= long_k: short_k = long_k + spread_step
            else:
                short_k = round((entry_spot * 1.015) / spread_step) * spread_step
                long_k = round((entry_spot * 1.045) / spread_step) * spread_step
                if long_k <= short_k: long_k = short_k + spread_step
                
            short_raw = black_scholes_price(entry_spot, short_k, T_init, r, iv, opt_type)
            long_raw = black_scholes_price(entry_spot, long_k, T_init, r, iv, opt_type)
            short_cr = short_raw * (1.0 - bid_ask_opt)
            long_db = long_raw * (1.0 + bid_ask_opt)
            net_cr = max(5.0 if coin=='BTC' else 0.5, short_cr - long_db)
            
            spread_w = abs(short_k - long_k)
            max_loss = spread_w - net_cr
            entry_fee = entry_spot * fee_rate_opt * contract_multiplier * 2.0
            
            exit_cost = 0.0
            exit_bar = max_idx
            
            for b in range(st_idx + 1, max_idx + 1):
                el_f = (b - st_idx) / 1440.0
                T_rem = max(0.0001, T_init * (1.0 - el_f))
                s_c = black_scholes_price(close_arr[b], short_k, T_rem, r, iv, opt_type) * (1.0 + bid_ask_opt)
                l_c = black_scholes_price(close_arr[b], long_k, T_rem, r, iv, opt_type) * (1.0 - bid_ask_opt)
                sp_val = max(0.0, s_c - l_c)
                
                if sp_val <= net_cr * 0.20:
                    exit_cost = sp_val
                    exit_bar = b
                    break
                elif sp_val >= net_cr * 2.0:
                    exit_cost = min(max_loss, sp_val)
                    exit_bar = b
                    break
                    
            if exit_cost == 0.0:
                el_f = (exit_bar - st_idx) / 1440.0
                T_rem = max(0.0001, T_init * (1.0 - el_f))
                s_c = black_scholes_price(close_arr[exit_bar], short_k, T_rem, r, iv, opt_type) * (1.0 + bid_ask_opt)
                l_c = black_scholes_price(close_arr[exit_bar], long_k, T_rem, r, iv, opt_type) * (1.0 - bid_ask_opt)
                exit_cost = min(max_loss, max(0.0, s_c - l_c))
                
            gross_pnl = (net_cr - exit_cost) * contract_multiplier
            exit_fee = close_arr[exit_bar] * fee_rate_opt * contract_multiplier * 2.0 if exit_cost > 1.0 else 0.0
            net_pnl = gross_pnl - (entry_fee + exit_fee)
            
            trades.append(net_pnl)
            pos_end_idx = exit_bar
            
        tdf = pd.Series(trades)
        wins = tdf[tdf > 0]
        losses = tdf[tdf <= 0]
        wr = len(wins) / len(tdf) * 100.0 if len(tdf) > 0 else 0
        gw = wins.sum()
        gl = abs(losses.sum())
        pf = (gw / gl) if gl > 0 else 999.0
        npnl = tdf.sum()
        
        results.append({
            'Coin': coin,
            'Brick Pct (%)': f"{bp*100:.2f}%",
            'Total Signals': n_sigs,
            'Trades Executed': len(tdf),
            'Win Rate (%)': round(wr, 1),
            'Gross Win ($)': round(gw, 2),
            'Gross Loss ($)': round(gl, 2),
            'Profit Factor': round(pf, 3),
            'Net PnL ($)': round(npnl, 2)
        })
        
    res_df = pd.DataFrame(results)
    print(res_df.to_string(index=False))
    return res_df

if __name__ == '__main__':
    btc_p = r'F:\Antigravity Folder\COINS\BTCUSDT_1m_365d.csv'
    eth_p = r'F:\Antigravity Folder\COINS\ETHUSDT_1m_365d.csv'
    
    print("--- BTC BRICK SIZE SENSITIVITY ---")
    b_res = test_renko_variations('BTC', btc_p)
    print("\n--- ETH BRICK SIZE SENSITIVITY ---")
    e_res = test_renko_variations('ETH', eth_p)
    
    comb = pd.concat([b_res, e_res], ignore_index=True)
    comb.to_csv(r'F:\Antigravity Folder\RENKO_BRICK_SIZE_OPTIMIZATION_BENCHMARK.csv', index=False)
