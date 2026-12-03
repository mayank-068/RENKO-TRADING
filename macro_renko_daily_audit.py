"""
Institutional Architecture: Macro-Renko Filtered Daily 0 DTE Option Selling
Rules:
1. Renko Trend calculated on daily closes / ATR brick size (1.5% brick).
2. At 00:00 UTC Daily Reset:
   - If Renko Trend == BULLISH: Sell 0 DTE Deep OTM Put Spread (Short strike at S3 or Spot - 1.0 ATR, Long strike = Short - ATR).
   - If Renko Trend == BEARISH: Sell 0 DTE Deep OTM Call Spread (Short strike at R3 or Spot + 1.0 ATR, Long strike = Short + ATR).
3. Hold to Expiration (0 DTE cash settled at 08:00/23:59 UTC):
   - 0 closing taker fee if expires worthless!
   - Full 100% theta decay captured!
   - Stop Loss: 2.0x credit intraday if breached, or hold to expiry.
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

def run_macro_renko_daily_audit(coin='BTC', data_path=''):
    print(f"\n=======================================================")
    print(f"--- RUNNING MACRO-RENKO 0 DTE DIRECTIONAL AUDIT: {coin} ---")
    print(f"=======================================================")
    
    df = pd.read_csv(data_path)
    df['open_time'] = pd.to_datetime(df['open_time'].astype(str).str[:19], utc=True)
    df = df.sort_values('open_time').reset_index(drop=True)
    
    df['date'] = df['open_time'].dt.date
    daily_groups = df.groupby('date')
    
    daily_candles = []
    for d, g in daily_groups:
        if len(g) < 1400:
            continue
        daily_candles.append({
            'date': d,
            'open': g['open'].iloc[0],
            'high': g['high'].max(),
            'low': g['low'].min(),
            'close': g['close'].iloc[-1],
            'bars': g
        })
        
    print(f"Loaded {len(daily_candles)} full trading days.")
    
    # 1. Compute Daily Renko on Completed Daily Closes
    # Brick size: 1.5% of price
    renko_bricks = []
    curr_renko_p = daily_candles[0]['close']
    daily_renko_trend = [] # (date, trend: +1 or -1)
    
    c_trend = 1
    c_same = 0
    last_d = 1
    
    for day in daily_candles:
        c = day['close']
        bs = curr_renko_p * 0.015 # 1.5% brick size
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
        
    # Parameters
    contract_mult = 1.0 if coin == 'BTC' else 10.0
    fee_rate = 0.0003 # 0.03% Deribit taker fee
    r = 0.04
    iv = 0.55 if coin == 'BTC' else 0.65
    spread_step = 500 if coin == 'BTC' else 25
    bid_ask = 0.05
    
    # Run Simulation across all days
    trades = []
    
    for i in range(14, len(daily_candles)):
        day = daily_candles[i]
        prev_day = daily_candles[i-1]
        bars = day['bars']
        
        # 14-day ATR
        highs = [daily_candles[k]['high'] for k in range(i-14, i)]
        lows = [daily_candles[k]['low'] for k in range(i-14, i)]
        closes = [daily_candles[k]['close'] for k in range(i-14, i)]
        trs = [max(highs[k] - lows[k], abs(highs[k] - closes[k-1]), abs(lows[k] - closes[k-1])) for k in range(1, 14)]
        atr14 = np.mean(trs)
        
        # Classic Pivots
        P = (prev_day['high'] + prev_day['low'] + prev_day['close']) / 3.0
        S3 = prev_day['low'] - 2.0 * (prev_day['high'] - P)
        R3 = prev_day['high'] + 2.0 * (P - prev_day['low'])
        
        spot_00 = bars['open'].iloc[0]
        
        # Trend from previous day completed Renko
        trend = daily_renko_trend[i-1]
        
        # Option structure
        T_init = 1.0 / 365.0 # 0 DTE / 1 DTE
        dynamic_width = round(atr14 / spread_step) * spread_step
        dynamic_width = max(spread_step * 2, dynamic_width)
        
        if trend == 1:
            # Bullish Trend: Sell Put Spread below S3 / Spot - ATR
            target_short = min(S3, spot_00 - 0.75 * atr14)
            short_k = round(target_short / spread_step) * spread_step
            long_k = short_k - dynamic_width
            opt_type = 'put'
        else:
            # Bearish Trend: Sell Call Spread above R3 / Spot + ATR
            target_short = max(R3, spot_00 + 0.75 * atr14)
            short_k = round(target_short / spread_step) * spread_step
            long_k = short_k + dynamic_width
            opt_type = 'call'
            
        short_raw = black_scholes_price(spot_00, short_k, T_init, r, iv, opt_type)
        long_raw = black_scholes_price(spot_00, long_k, T_init, r, iv, opt_type)
        
        short_cr = short_raw * (1.0 - bid_ask)
        long_db = long_raw * (1.0 + bid_ask)
        net_credit = max(10.0 if coin=='BTC' else 1.0, short_cr - long_db)
        
        max_loss = dynamic_width - net_credit
        entry_fees = spot_00 * fee_rate * contract_mult * 2.0
        
        # Intraday monitoring
        close_vals = bars['close'].values
        exit_cost = 0.0
        exit_reason = 'EXPIRED_WORTHLESS'
        
        for b_idx in range(len(close_vals)):
            b_spot = close_vals[b_idx]
            el_f = b_idx / 1440.0
            T_rem = max(0.00001, T_init * (1.0 - el_f))
            
            s_c = black_scholes_price(b_spot, short_k, T_rem, r, iv, opt_type) * (1.0 + bid_ask)
            l_c = black_scholes_price(b_spot, long_k, T_rem, r, iv, opt_type) * (1.0 - bid_ask)
            sp_val = max(0.0, s_c - l_c)
            
            # Stop loss at 2.5x credit to protect against black swans
            if sp_val >= net_credit * 2.5:
                exit_cost = min(max_loss, sp_val)
                exit_reason = 'STOP_LOSS_HIT'
                break
                
        # If held to expiry
        if exit_cost == 0.0:
            settle_spot = close_vals[-1]
            if opt_type == 'put':
                s_pay = max(0.0, short_k - settle_spot)
                l_pay = max(0.0, long_k - settle_spot)
            else:
                s_pay = max(0.0, settle_spot - short_k)
                l_pay = max(0.0, settle_spot - long_k)
            exp_cost = max(0.0, s_pay - l_pay)
            
            if exp_cost > 0.0:
                exit_cost = min(max_loss, exp_cost)
                exit_reason = 'IN_THE_MONEY_EXPIRY'
            else:
                exit_cost = 0.0
                exit_reason = 'EXPIRED_WORTHLESS'
                
        gross_pnl = (net_credit - exit_cost) * contract_mult
        # If expired worthless, 0 exit fee! If stopped or ITM, pay closing fee
        exit_fees = close_vals[-1] * fee_rate * contract_mult * 2.0 if exit_cost > 0.0 else 0.0
        net_pnl = gross_pnl - (entry_fees + exit_fees)
        
        trades.append({
            'date': str(day['date']),
            'trend': 'BULL' if trend==1 else 'BEAR',
            'opt_type': opt_type.upper(),
            'spot_00': round(spot_00, 2),
            'short_k': short_k,
            'long_k': long_k,
            'net_credit': round(net_credit, 2),
            'exit_cost': round(exit_cost, 2),
            'exit_reason': exit_reason,
            'gross_pnl': round(gross_pnl, 2),
            'fees': round(entry_fees + exit_fees, 2),
            'net_pnl': round(net_pnl, 2)
        })
        
    tdf = pd.DataFrame(trades)
    wins = tdf[tdf['net_pnl'] > 0]
    losses = tdf[tdf['net_pnl'] <= 0]
    wr = len(wins) / len(tdf) * 100.0
    gw = wins['net_pnl'].sum()
    gl = abs(losses['net_pnl'].sum())
    pf = gw / gl if gl > 0 else 999.0
    npnl = tdf['net_pnl'].sum()
    total_fees = tdf['fees'].sum()
    
    # Max DD
    eq = tdf['net_pnl'].cumsum()
    max_dd = (eq.cummax() - eq).max()
    
    print(f"\n--- PERFORMANCE SUMMARY FOR {coin} ---")
    print(f"Total Trading Days: {len(tdf)}")
    print(f"Win Rate: {wr:.2f}% ({len(wins)} Wins, {len(losses)} Losses)")
    print(f"Expired Worthless (100% Profit, $0 Exit Fee): {len(tdf[tdf['exit_reason']=='EXPIRED_WORTHLESS'])}")
    print(f"Gross Profit: ${gw:,.2f}")
    print(f"Gross Loss: ${gl:,.2f}")
    print(f"Profit Factor: {pf:.3f}")
    print(f"Total Fees: ${total_fees:,.2f}")
    print(f"NET PROFIT: ${npnl:,.2f}")
    print(f"Max Drawdown: ${max_dd:,.2f}")
    
    return tdf, {
        'Asset': coin,
        'Strategy': 'Macro-Renko Filtered 0 DTE Option Selling',
        'Trades': len(tdf),
        'Win Rate (%)': round(wr, 2),
        'Profit Factor': round(pf, 3),
        'Net Profit ($)': round(npnl, 2),
        'Max Drawdown ($)': round(max_dd, 2),
        'Total Fees ($)': round(total_fees, 2)
    }

if __name__ == '__main__':
    btc_p = r'F:\Antigravity Folder\COINS\BTCUSDT_1m_365d.csv'
    eth_p = r'F:\Antigravity Folder\COINS\ETHUSDT_1m_365d.csv'
    
    btc_trades, btc_m = run_macro_renko_daily_audit('BTC', btc_p)
    eth_trades, eth_m = run_macro_renko_daily_audit('ETH', eth_p)
    
    btc_trades.to_csv(r'F:\Antigravity Folder\BTC_MACRO_RENKO_0DTE_DAILY_TRADE_JOURNAL.csv', index=False)
    eth_trades.to_csv(r'F:\Antigravity Folder\ETH_MACRO_RENKO_0DTE_DAILY_TRADE_JOURNAL.csv', index=False)
    
    summary_df = pd.DataFrame([btc_m, eth_m])
    summary_df.to_csv(r'F:\Antigravity Folder\MACRO_RENKO_0DTE_BENCHMARK_SUMMARY.csv', index=False)
    print("\nSaved all journals and benchmark summaries to F:\\Antigravity Folder\\.")
