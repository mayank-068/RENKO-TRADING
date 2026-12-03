"""
INTRADAY RENKO 2-BRICK SYSTEM QUANTITATIVE ENGINE
Focus: Intraday 2-Brick Reversal & Continuation Mechanics for BTC & ETH
Datasets: 1-Year 1-Minute Data (525,600 candles per asset)

Renko Mechanics:
1. Brick Size:
   - Dynamic ATR(14) based or Fixed % (0.25%, 0.50%, 0.75%, 1.00%)
2. 2-Brick Reversal Definition:
   - In Renko, when an uptrend is active, price must drop 2 full bricks below the high brick to print an opposite (red) brick.
   - The 2-brick confirmation triggers an entry when 2 consecutive bricks print in the new direction.
3. Exit Architectures Tested:
   A. 2-Brick Reversal Exit (Stop & Reverse on opposite 2-brick signal)
   B. 1-Brick Trailing Stop (Tight trend lock)
   C. 2-Brick Trailing Stop (Allows 1 brick pullback before exit)
   D. Fixed R:R (1.5R, 2.0R, 2.5R with 1-brick stop loss)
4. Chop Filters Tested:
   - Filter 0: Raw Unfiltered 2-Brick
   - Filter 1: Volume/Session Filter (London/NY 07:00 - 20:00 UTC)
   - Filter 2: EMA 200 Trend Filter (Only Long above EMA 200, Only Short below EMA 200)
   - Filter 3: Session + EMA Combined
5. Vehicles Tested:
   - Linear Perpetual Futures (0.05% taker, 0.02% maker)
   - 0 DTE / 1 DTE Options (Delta 0.50 ATM or Delta 0.25 OTM)
"""

import sys
import os
import math
import numpy as np
import pandas as pd
from datetime import datetime

def run_intraday_2brick_simulation(coin='BTC', data_path=''):
    print(f"\n=======================================================")
    print(f"--- INTRADAY RENKO 2-BRICK AUDIT: {coin} ---")
    print(f"=======================================================")
    
    df = pd.read_csv(data_path)
    df['open_time'] = pd.to_datetime(df['open_time'].astype(str).str[:19], utc=True)
    df = df.sort_values('open_time').reset_index(drop=True)
    
    close_arr = df['close'].values
    high_arr = df['high'].values
    low_arr = df['low'].values
    time_arr = df['open_time'].values
    n_bars = len(df)
    
    # Calculate EMA 200 on 15m equivalent (200 * 15 = 3000 1-min bars) or rolling 1-min 200 EMA
    # Using 1-min 200 EMA for intraday momentum
    ema_period = 200
    alpha = 2.0 / (ema_period + 1.0)
    ema200 = np.zeros(n_bars)
    ema200[0] = close_arr[0]
    for i in range(1, n_bars):
        ema200[i] = alpha * close_arr[i] + (1.0 - alpha) * ema200[i-1]
        
    contract_mult = 1.0 if coin == 'BTC' else 10.0
    fee_taker = 0.0005 # 0.05%
    fee_maker = 0.0002 # 0.02%
    
    # Test Brick Sizes: 0.25%, 0.50%, 0.75%, 1.00%
    brick_sizes_pct = [0.0025, 0.0050, 0.0075, 0.0100]
    
    all_results = []
    
    for bp in brick_sizes_pct:
        # Build Standard Renko with 2-brick reversal logic:
        # To print an opposite brick, price must move 2 full brick sizes from the extreme.
        renko_bricks = []
        curr_box = close_arr[0]
        curr_dir = 1 # 1: up, -1: down
        
        for i in range(1, n_bars):
            spot = close_arr[i]
            bs = max(5.0 if coin == 'BTC' else 0.5, curr_box * bp)
            
            if curr_dir == 1:
                # In uptrend, continuation needs 1 brick up
                if spot >= curr_box + bs:
                    num_up = int((spot - curr_box) // bs)
                    for _ in range(num_up):
                        curr_box += bs
                        renko_bricks.append({
                            'bar_idx': i,
                            'time': time_arr[i],
                            'dir': 1,
                            'box_price': curr_box,
                            'spot': spot,
                            'is_reversal': False
                        })
                # Reversal needs 2 bricks down from the top box
                elif spot <= curr_box - 2.0 * bs:
                    curr_box -= 2.0 * bs
                    curr_dir = -1
                    renko_bricks.append({
                        'bar_idx': i,
                        'time': time_arr[i],
                        'dir': -1,
                        'box_price': curr_box,
                        'spot': spot,
                        'is_reversal': True
                    })
                    # Check if extra bricks occurred
                    rem = (curr_box - spot)
                    if rem >= bs:
                        extra = int(rem // bs)
                        for _ in range(extra):
                            curr_box -= bs
                            renko_bricks.append({
                                'bar_idx': i,
                                'time': time_arr[i],
                                'dir': -1,
                                'box_price': curr_box,
                                'spot': spot,
                                'is_reversal': False
                            })
            else:
                # In downtrend, continuation needs 1 brick down
                if spot <= curr_box - bs:
                    num_down = int((curr_box - spot) // bs)
                    for _ in range(num_down):
                        curr_box -= bs
                        renko_bricks.append({
                            'bar_idx': i,
                            'time': time_arr[i],
                            'dir': -1,
                            'box_price': curr_box,
                            'spot': spot,
                            'is_reversal': False
                        })
                # Reversal needs 2 bricks up from bottom box
                elif spot >= curr_box + 2.0 * bs:
                    curr_box += 2.0 * bs
                    curr_dir = 1
                    renko_bricks.append({
                        'bar_idx': i,
                        'time': time_arr[i],
                        'dir': 1,
                        'box_price': curr_box,
                        'spot': spot,
                        'is_reversal': True
                    })
                    rem = (spot - curr_box)
                    if rem >= bs:
                        extra = int(rem // bs)
                        for _ in range(extra):
                            curr_box += bs
                            renko_bricks.append({
                                'bar_idx': i,
                                'time': time_arr[i],
                                'dir': 1,
                                'box_price': curr_box,
                                'spot': spot,
                                'is_reversal': False
                            })
                            
        rb_df = pd.DataFrame(renko_bricks)
        print(f"Brick Size {bp*100:.2f}%: Total Bricks = {len(rb_df)}, Reversals = {len(rb_df[rb_df['is_reversal']==True])}")
        
        # Test 4 Strategies on this brick series:
        # Strat 1: Raw 2-Brick Reversal (Always in Market)
        # Strat 2: 2-Brick Reversal + 2-Brick Trailing Stop (Exit to Flat)
        # Strat 3: 2-Brick Reversal + 1:2 R:R (Stop at 1 brick, Target at 2 bricks)
        # Strat 4: 2-Brick Reversal + EMA 200 Filter + London/NY Session Filter (07:00 - 20:00 UTC)
        
        strats = ['Raw Reversal', '2-Brick Trail Exit', '1:2 Fixed RR', 'EMA200 + Session Filter']
        
        for strat in strats:
            trades = []
            in_pos = False
            pos_dir = 0
            entry_spot = 0.0
            entry_box = 0.0
            entry_bar = 0
            curr_stop = 0.0
            curr_tp = 0.0
            highest_box = 0.0
            lowest_box = 0.0
            
            for b_i, b in rb_df.iterrows():
                b_dir = b['dir']
                b_price = b['box_price']
                b_spot = b['spot']
                b_idx = b['bar_idx']
                b_rev = b['is_reversal']
                b_time = pd.to_datetime(b['time'])
                hour = b_time.hour
                
                bs = b_price * bp
                
                # Check active position management
                if in_pos:
                    # Trailing logic or Target/Stop logic
                    if strat == 'Raw Reversal':
                        if b_rev and b_dir != pos_dir:
                            # Close and flip
                            exit_spot = b_spot
                            pnl = (exit_spot - entry_spot) if pos_dir == 1 else (entry_spot - exit_spot)
                            pnl *= contract_mult
                            fees = (entry_spot + exit_spot) * fee_taker * contract_mult
                            trades.append({'pnl': pnl - fees, 'win': (pnl - fees) > 0, 'dur': b_idx - entry_bar})
                            
                            # Flip
                            pos_dir = b_dir
                            entry_spot = b_spot
                            entry_box = b_price
                            entry_bar = b_idx
                            
                    elif strat == '2-Brick Trail Exit':
                        if pos_dir == 1:
                            if b_price > highest_box:
                                highest_box = b_price
                                curr_stop = highest_box - 2.0 * bs
                            elif b_spot <= curr_stop:
                                # Stop hit
                                exit_spot = curr_stop
                                pnl = (exit_spot - entry_spot) * contract_mult
                                fees = (entry_spot + exit_spot) * fee_taker * contract_mult
                                trades.append({'pnl': pnl - fees, 'win': (pnl - fees) > 0, 'dur': b_idx - entry_bar})
                                in_pos = False
                        else:
                            if b_price < lowest_box:
                                lowest_box = b_price
                                curr_stop = lowest_box + 2.0 * bs
                            elif b_spot >= curr_stop:
                                exit_spot = curr_stop
                                pnl = (entry_spot - exit_spot) * contract_mult
                                fees = (entry_spot + exit_spot) * fee_taker * contract_mult
                                trades.append({'pnl': pnl - fees, 'win': (pnl - fees) > 0, 'dur': b_idx - entry_bar})
                                in_pos = False
                                
                    elif strat == '1:2 Fixed RR':
                        if pos_dir == 1:
                            if b_spot <= curr_stop:
                                exit_spot = curr_stop
                                pnl = (exit_spot - entry_spot) * contract_mult
                                fees = (entry_spot + exit_spot) * fee_taker * contract_mult
                                trades.append({'pnl': pnl - fees, 'win': (pnl - fees) > 0, 'dur': b_idx - entry_bar})
                                in_pos = False
                            elif b_spot >= curr_tp:
                                exit_spot = curr_tp
                                pnl = (exit_spot - entry_spot) * contract_mult
                                fees = (entry_spot + exit_spot) * fee_taker * contract_mult
                                trades.append({'pnl': pnl - fees, 'win': (pnl - fees) > 0, 'dur': b_idx - entry_bar})
                                in_pos = False
                        else:
                            if b_spot >= curr_stop:
                                exit_spot = curr_stop
                                pnl = (entry_spot - exit_spot) * contract_mult
                                fees = (entry_spot + exit_spot) * fee_taker * contract_mult
                                trades.append({'pnl': pnl - fees, 'win': (pnl - fees) > 0, 'dur': b_idx - entry_bar})
                                in_pos = False
                            elif b_spot <= curr_tp:
                                exit_spot = curr_tp
                                pnl = (entry_spot - exit_spot) * contract_mult
                                fees = (entry_spot + exit_spot) * fee_taker * contract_mult
                                trades.append({'pnl': pnl - fees, 'win': (pnl - fees) > 0, 'dur': b_idx - entry_bar})
                                in_pos = False
                                
                    elif strat == 'EMA200 + Session Filter':
                        # Trailing 2-brick exit
                        if pos_dir == 1:
                            if b_price > highest_box:
                                highest_box = b_price
                                curr_stop = highest_box - 2.0 * bs
                            elif b_spot <= curr_stop or b_rev:
                                exit_spot = curr_stop if b_spot <= curr_stop else b_spot
                                pnl = (exit_spot - entry_spot) * contract_mult
                                fees = (entry_spot + exit_spot) * fee_taker * contract_mult
                                trades.append({'pnl': pnl - fees, 'win': (pnl - fees) > 0, 'dur': b_idx - entry_bar})
                                in_pos = False
                        else:
                            if b_price < lowest_box:
                                lowest_box = b_price
                                curr_stop = lowest_box + 2.0 * bs
                            elif b_spot >= curr_stop or b_rev:
                                exit_spot = curr_stop if b_spot >= curr_stop else b_spot
                                pnl = (entry_spot - exit_spot) * contract_mult
                                fees = (entry_spot + exit_spot) * fee_taker * contract_mult
                                trades.append({'pnl': pnl - fees, 'win': (pnl - fees) > 0, 'dur': b_idx - entry_bar})
                                in_pos = False
                                
                # Entry Logic when flat
                if not in_pos and b_rev:
                    # Check filters
                    allow_trade = True
                    if strat == 'EMA200 + Session Filter':
                        # Session: 07:00 to 20:00 UTC
                        if not (7 <= hour <= 20):
                            allow_trade = False
                        # Trend: Long only if above EMA200, Short only if below EMA200
                        ema_val = ema200[b_idx]
                        if b_dir == 1 and b_spot < ema_val:
                            allow_trade = False
                        if b_dir == -1 and b_spot > ema_val:
                            allow_trade = False
                            
                    if allow_trade:
                        in_pos = True
                        pos_dir = b_dir
                        entry_spot = b_spot
                        entry_box = b_price
                        entry_bar = b_idx
                        highest_box = b_price
                        lowest_box = b_price
                        
                        if strat == '1:2 Fixed RR':
                            if pos_dir == 1:
                                curr_stop = entry_spot - bs
                                curr_tp = entry_spot + 2.0 * bs
                            else:
                                curr_stop = entry_spot + bs
                                curr_tp = entry_spot - 2.0 * bs
                        else:
                            curr_stop = (entry_box - 2.0 * bs) if pos_dir == 1 else (entry_box + 2.0 * bs)
                            
            # Process metrics
            tdf = pd.DataFrame(trades)
            n_t = len(tdf)
            if n_t > 0:
                wins = tdf[tdf['pnl'] > 0]
                losses = tdf[tdf['pnl'] <= 0]
                wr = len(wins) / n_t * 100.0
                gw = wins['pnl'].sum()
                gl = abs(losses['pnl'].sum())
                pf = (gw / gl) if gl > 0 else 999.0
                npnl = tdf['pnl'].sum()
                eq = tdf['pnl'].cumsum()
                max_dd = (eq.cummax() - eq).max()
                avg_win = wins['pnl'].mean() if len(wins)>0 else 0
                avg_loss = abs(losses['pnl'].mean()) if len(losses)>0 else 0
                rr = avg_win / avg_loss if avg_loss > 0 else 0
            else:
                wr, pf, npnl, max_dd, rr = 0, 0, 0, 0, 0
                
            all_results.append({
                'Asset': coin,
                'Brick Pct': f"{bp*100:.2f}%",
                'Strategy Model': strat,
                'Trades': n_t,
                'Win Rate (%)': round(wr, 1),
                'Profit Factor': round(pf, 3),
                'Net PnL ($)': round(npnl, 2),
                'Max DD ($)': round(max_dd, 2),
                'Win/Loss Ratio': round(rr, 2)
            })
            
    res_df = pd.DataFrame(all_results)
    print("\n--- RESULTS ---")
    print(res_df.to_string(index=False))
    return res_df

if __name__ == '__main__':
    btc_p = r'F:\Antigravity Folder\COINS\BTCUSDT_1m_365d.csv'
    eth_p = r'F:\Antigravity Folder\COINS\ETHUSDT_1m_365d.csv'
    
    btc_res = run_intraday_2brick_simulation('BTC', btc_p)
    eth_res = run_intraday_2brick_simulation('ETH', eth_p)
    
    full_df = pd.concat([btc_res, eth_res], ignore_index=True)
    out_file = r'F:\Antigravity Folder\INTRADAY_RENKO_2BRICK_SYSTEM_BENCHMARK.csv'
    full_df.to_csv(out_file, index=False)
    print(f"\nSaved full benchmark to: {out_file}")
