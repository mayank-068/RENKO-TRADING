"""
Analysis of Fee Structure & Delta Selection for Renko Directional Option Selling
Comparing:
1. Taker Fees (0.03%) vs Maker Orders (0.00% Deribit Option Maker)
2. Delta 0.10 (Far OTM, Thin Credit) vs Delta 0.20-0.25 (Sweet Spot, Thicker Credit)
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

def run_fee_and_delta_sweep(coin='BTC', data_path=''):
    df = pd.read_csv(data_path)
    df['open_time'] = pd.to_datetime(df['open_time'].astype(str).str[:19], utc=True)
    df = df.sort_values('open_time').reset_index(drop=True)
    df['date'] = df['open_time'].dt.date
    daily_groups = df.groupby('date')
    
    daily_candles = []
    for d, g in daily_groups:
        if len(g) < 1400: continue
        daily_candles.append({
            'date': d,
            'open': g['open'].iloc[0],
            'high': g['high'].max(),
            'low': g['low'].min(),
            'close': g['close'].iloc[-1],
            'bars': g
        })
        
    curr_renko_p = daily_candles[0]['close']
    daily_renko_trend = []
    c_trend = 1; c_same = 0; last_d = 1
    
    for day in daily_candles:
        c = day['close']
        bs = curr_renko_p * 0.015
        diff = c - curr_renko_p
        if diff >= bs:
            nb = int(diff // bs)
            for _ in range(nb):
                curr_renko_p += bs
                if last_d == 1: c_same += 1
                else: c_same = 1; last_d = 1
                if c_same >= 2: c_trend = 1
        elif diff <= -bs:
            nb = int(abs(diff) // bs)
            for _ in range(nb):
                curr_renko_p -= bs
                if last_d == -1: c_same += 1
                else: c_same = 1; last_d = -1
                if c_same >= 2: c_trend = -1
        daily_renko_trend.append(c_trend)
        
    contract_mult = 1.0 if coin == 'BTC' else 10.0
    r = 0.04
    iv = 0.55 if coin == 'BTC' else 0.65
    spread_step = 500 if coin == 'BTC' else 25
    bid_ask = 0.04
    
    # Grid:
    # Delta Multiplier: 0.35x ATR (Closer, Delta ~0.25) vs 0.75x ATR (Delta ~0.12)
    # Execution: Taker (0.03%) vs Maker (0.00%)
    
    scenarios = [
        {'name': 'Delta 0.12 (Far OTM) - Taker (0.03%)', 'atr_mult': 0.75, 'fee_rate': 0.0003},
        {'name': 'Delta 0.12 (Far OTM) - Maker (0.00%)', 'atr_mult': 0.75, 'fee_rate': 0.0000},
        {'name': 'Delta 0.22 (Optimal) - Taker (0.03%)', 'atr_mult': 0.35, 'fee_rate': 0.0003},
        {'name': 'Delta 0.22 (Optimal) - Maker (0.00%)', 'atr_mult': 0.35, 'fee_rate': 0.0000},
    ]
    
    res = []
    for sc in scenarios:
        trades = []
        atr_m = sc['atr_mult']
        fee_rt = sc['fee_rate']
        
        for i in range(14, len(daily_candles)):
            day = daily_candles[i]
            prev_day = daily_candles[i-1]
            bars = day['bars']
            
            highs = [daily_candles[k]['high'] for k in range(i-14, i)]
            lows = [daily_candles[k]['low'] for k in range(i-14, i)]
            closes = [daily_candles[k]['close'] for k in range(i-14, i)]
            trs = [max(highs[k] - lows[k], abs(highs[k] - closes[k-1]), abs(lows[k] - closes[k-1])) for k in range(1, 14)]
            atr14 = np.mean(trs)
            
            spot_00 = bars['open'].iloc[0]
            trend = daily_renko_trend[i-1]
            
            T_init = 1.0 / 365.0
            dynamic_width = round(atr14 / spread_step) * spread_step
            dynamic_width = max(spread_step * 2, dynamic_width)
            
            if trend == 1:
                target_short = spot_00 - atr_m * atr14
                short_k = round(target_short / spread_step) * spread_step
                long_k = short_k - dynamic_width
                opt_type = 'put'
            else:
                target_short = spot_00 + atr_m * atr14
                short_k = round(target_short / spread_step) * spread_step
                long_k = short_k + dynamic_width
                opt_type = 'call'
                
            short_raw = black_scholes_price(spot_00, short_k, T_init, r, iv, opt_type)
            long_raw = black_scholes_price(spot_00, long_k, T_init, r, iv, opt_type)
            
            short_cr = short_raw * (1.0 - bid_ask)
            long_db = long_raw * (1.0 + bid_ask)
            net_credit = max(10.0 if coin=='BTC' else 1.0, short_cr - long_db)
            
            max_loss = dynamic_width - net_credit
            entry_fees = spot_00 * fee_rt * contract_mult * 2.0
            
            # Monitoring
            close_vals = bars['close'].values
            exit_cost = 0.0
            
            for b_idx in range(len(close_vals)):
                b_spot = close_vals[b_idx]
                el_f = b_idx / 1440.0
                T_rem = max(0.00001, T_init * (1.0 - el_f))
                s_c = black_scholes_price(b_spot, short_k, T_rem, r, iv, opt_type) * (1.0 + bid_ask)
                l_c = black_scholes_price(b_spot, long_k, T_rem, r, iv, opt_type) * (1.0 - bid_ask)
                sp_val = max(0.0, s_c - l_c)
                
                if sp_val >= net_credit * 2.5:
                    exit_cost = min(max_loss, sp_val)
                    break
                    
            if exit_cost == 0.0:
                settle_spot = close_vals[-1]
                if opt_type == 'put':
                    s_pay = max(0.0, short_k - settle_spot)
                    l_pay = max(0.0, long_k - settle_spot)
                else:
                    s_pay = max(0.0, settle_spot - short_k)
                    l_pay = max(0.0, settle_spot - long_k)
                exp_cost = max(0.0, s_pay - l_pay)
                exit_cost = min(max_loss, exp_cost)
                
            gross_pnl = (net_credit - exit_cost) * contract_mult
            exit_fees = close_vals[-1] * fee_rt * contract_mult * 2.0 if exit_cost > 0.0 else 0.0
            net_pnl = gross_pnl - (entry_fees + exit_fees)
            trades.append(net_pnl)
            
        tdf = pd.Series(trades)
        wins = tdf[tdf > 0]
        losses = tdf[tdf <= 0]
        wr = len(wins) / len(tdf) * 100.0
        gw = wins.sum()
        gl = abs(losses.sum())
        pf = gw / gl if gl > 0 else 999.0
        npnl = tdf.sum()
        eq = tdf.cumsum()
        max_dd = (eq.cummax() - eq).max()
        
        res.append({
            'Coin': coin,
            'Scenario': sc['name'],
            'Win Rate (%)': round(wr, 1),
            'Gross Win ($)': round(gw, 2),
            'Gross Loss ($)': round(gl, 2),
            'Profit Factor': round(pf, 3),
            'Net Profit ($)': round(npnl, 2),
            'Max Drawdown ($)': round(max_dd, 2)
        })
        
    res_df = pd.DataFrame(res)
    print(f"\n--- RESULTS FOR {coin} ---")
    print(res_df.to_string(index=False))
    return res_df

if __name__ == '__main__':
    btc_p = r'F:\Antigravity Folder\COINS\BTCUSDT_1m_365d.csv'
    eth_p = r'F:\Antigravity Folder\COINS\ETHUSDT_1m_365d.csv'
    
    b_df = run_fee_and_delta_sweep('BTC', btc_p)
    e_df = run_fee_and_delta_sweep('ETH', eth_p)
    
    full = pd.concat([b_df, e_df], ignore_index=True)
    full.to_csv(r'F:\Antigravity Folder\RENKO_MAKER_VS_TAKER_DELTA_OPTIMIZATION.csv', index=False)
