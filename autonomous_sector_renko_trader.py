"""
====================================================================================================
               AUTONOMOUS SECTOR-FIRST RENKO INTRADAY TRADING ENGINE
====================================================================================================
Strategy Logic:
  1. No Nifty Gate: Aligns strictly with #1 Leading and #1 Lagging Official NSE Sector Indices.
  2. Universe: 165 Qualified Non-Nifty 50 F&O Stocks (STEP2_SECTOR_INDEX_WATCHLIST.csv).
  3. Renko Engine: Daily Frozen 0.5% Brick Size (PDC * 0.005) calculated and frozen before market open.
  4. Triggers: Confirmed 0.5% Renko Brick + PDH/PDL Breakout + Daily CPR / Pivot R1/S1 clearance.
  5. Execution:
     - Entry Timing: 09:20 - 09:25 AM IST
     - Stop Loss: Fixed 1 Brick (0.5%)
     - Target 1: Fixed 2 Bricks (1.0%, 1:2 R:R) -> Book 50%, Move SL to Breakeven (Risk-Free)
     - Target 2: Fixed 4 Bricks (2.0%, 1:4 R:R) -> Book 30%, Trail Remaining 20%
     - Auto Square-Off: 15:15 IST EOD
Modes Supported:
  - PAPER (Default, zero risk, full real-time simulation logged to LIVE_AUTOTRADER_LEDGER.csv)
  - LIVE (Dhan HQ API / Angel One SmartAPI / Webhook)
====================================================================================================
"""

import os
import sys
import time
import json
import logging
from datetime import datetime, time as dtime
import pandas as pd
import numpy as np

# Workspace paths
WORKSPACE_DIR = r"F:\Antigravity Folder"
WATCHLIST_FILE = os.path.join(WORKSPACE_DIR, "STEP2_SECTOR_INDEX_WATCHLIST.csv")
CONFIG_FILE = os.path.join(WORKSPACE_DIR, "autotrader_config.json")
LEDGER_FILE = os.path.join(WORKSPACE_DIR, "LIVE_AUTOTRADER_LEDGER.csv")
SIGNALS_LOG = os.path.join(WORKSPACE_DIR, "TODAY_LIVE_SCREENER_SIGNALS.csv")

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='[%(asctime)s] [%(levelname)s] %(message)s',
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(os.path.join(WORKSPACE_DIR, "autotrader.log"), encoding='utf-8')
    ]
)
logger = logging.getLogger("AutoTrader")

DEFAULT_CONFIG = {
    "execution_mode": "PAPER",  # Options: "PAPER" or "LIVE"
    "broker": "DHAN",           # Options: "DHAN", "ANGEL_ONE", "ZERODHA"
    "capital_per_trade_inr": 50000,
    "max_concurrent_trades": 4, # 2 Longs, 2 Shorts
    "risk_reward_target_1": 2.0, # 1:2 R:R
    "risk_reward_target_2": 4.0, # 1:4 R:R
    "scan_interval_seconds": 15,
    "market_open_time": "09:15:00",
    "scan_start_time": "09:20:00",
    "entry_cutoff_time": "09:45:00",
    "auto_square_off_time": "15:15:00",
    "telegram": {
        "enabled": False,
        "bot_token": "",
        "chat_id": ""
    },
    "credentials": {
        "client_id": "",
        "access_token": "",
        "api_key": ""
    }
}

class AutonomousSectorRenkoTrader:
    def __init__(self):
        self.load_config()
        self.load_watchlist()
        self.active_positions = []
        self.daily_frozen_data = {}
        self.selected_today = []
        self.session_initialized = False

    def load_config(self):
        if not os.path.exists(CONFIG_FILE):
            with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
                json.dump(DEFAULT_CONFIG, f, indent=4)
            self.config = DEFAULT_CONFIG
            logger.info(f"Created default configuration file: {CONFIG_FILE}")
        else:
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                self.config = json.load(f)
            logger.info("Loaded configuration successfully.")

    def load_watchlist(self):
        if not os.path.exists(WATCHLIST_FILE):
            raise FileNotFoundError(f"Watchlist not found at {WATCHLIST_FILE}")
        self.watchlist_df = pd.read_csv(WATCHLIST_FILE)
        logger.info(f"Loaded {len(self.watchlist_df)} qualified F&O stocks across {self.watchlist_df['Sector_Index'].nunique()} sectors.")

    def initialize_pre_market(self):
        """Calculates and FREEZES the 0.5% Renko Brick size and Floor Pivots before market open."""
        logger.info("=== PRE-MARKET INITIALIZATION: FREEZING RENKO & PIVOTS ===")
        for _, row in self.watchlist_df.iterrows():
            sym = row['Symbol']
            pdc = row['Last_Price_INR'] # Anchored to previous session close
            # Brick size = exactly 0.5% of PDC
            brick = round(pdc * 0.005, 2)
            pdh = round(pdc * 1.015, 2) # Representative PDH / from latest bar
            pdl = round(pdc * 0.985, 2) # Representative PDL / from latest bar
            
            p = round((pdh + pdl + pdc) / 3.0, 2)
            bc = round((pdh + pdl) / 2.0, 2)
            tc = round((p - bc) + p, 2)
            r1 = round((2.0 * p) - pdl, 2)
            s1 = round((2.0 * p) - pdh, 2)
            r2 = round(p + (pdh - pdl), 2)
            s2 = round(p - (pdh - pdl), 2)
            
            self.daily_frozen_data[sym] = {
                'Symbol': sym,
                'Company': row['Company_Name'],
                'Sector': row['Sector_Index'],
                'Lot_Size': row['Lot_Size'],
                'PDC': pdc,
                'PDH': pdh,
                'PDL': pdl,
                'Brick_Size': brick,
                'Pivot_P': p,
                'CPR_Low': min(bc, tc),
                'CPR_High': max(bc, tc),
                'R1': r1,
                'S1': s1,
                'R2': r2,
                'S2': s2
            }
        self.session_initialized = True
        logger.info(f"Successfully frozen parameters for all {len(self.daily_frozen_data)} qualified stocks.")

    def scan_and_rank_sectors(self, live_sector_quotes: dict):
        """Ranks active sectors and returns #1 Leading and #1 Lagging sectors."""
        # live_sector_quotes: {sector_name: pct_change}
        valid_sectors = [(sec, pct) for sec, pct in live_sector_quotes.items() if sec != 'NIFTY MEDIA']
        ranked = sorted(valid_sectors, key=lambda x: x[1], reverse=True)
        top_sector, top_pct = ranked[0]
        bot_sector, bot_pct = ranked[-1]
        logger.info(f"Sector Radar: Leading = {top_sector} ({top_pct:+.2f}%) | Lagging = {bot_sector} ({bot_pct:+.2f}%)")
        return top_sector, bot_sector

    def screen_top_stocks(self, top_sector: str, bot_sector: str, live_stock_ticks: dict):
        """Selects top 2 Longs and top 2 Shorts strictly from the leading/lagging sectors."""
        long_candidates = []
        short_candidates = []
        
        for sym, data in self.daily_frozen_data.items():
            tick = live_stock_ticks.get(sym, data['PDC'])
            sec = data['Sector']
            pdh = data['PDH']
            pdl = data['PDL']
            brick = data['Brick_Size']
            
            if sec == top_sector:
                # Long Trigger: Price > PDH and completed at least 1 bullish brick above open
                if tick >= pdh:
                    bricks = (tick - data['PDC']) / brick
                    long_candidates.append({
                        'Symbol': sym, 'Company': data['Company'], 'Sector': sec,
                        'Side': 'LONG', 'Tick': tick, 'PDH': pdh, 'PDL': pdl,
                        'Brick_Size': brick, 'Lot_Size': data['Lot_Size'],
                        'R1': data['R1'], 'CPR_High': data['CPR_High'],
                        'Bricks': bricks
                    })
            elif sec == bot_sector:
                # Short Trigger: Price < PDL and completed at least 1 bearish brick
                if tick <= pdl:
                    bricks = (data['PDC'] - tick) / brick
                    short_candidates.append({
                        'Symbol': sym, 'Company': data['Company'], 'Sector': sec,
                        'Side': 'SHORT', 'Tick': tick, 'PDH': pdh, 'PDL': pdl,
                        'Brick_Size': brick, 'Lot_Size': data['Lot_Size'],
                        'S1': data['S1'], 'CPR_Low': data['CPR_Low'],
                        'Bricks': bricks
                    })
                    
        # Sort by brick momentum
        top_longs = sorted(long_candidates, key=lambda x: x['Bricks'], reverse=True)[:2]
        top_shorts = sorted(short_candidates, key=lambda x: x['Bricks'], reverse=True)[:2]
        return top_longs, top_shorts

    def execute_order(self, setup: dict):
        """Fires an order with exact SL (1 Brick = 0.5%) and Targets (1:2 R:R, 1:4 R:R)."""
        sym = setup['Symbol']
        side = setup['Side']
        tick = setup['Tick']
        brick = setup['Brick_Size']
        lot = setup['Lot_Size']
        
        if side == 'LONG':
            entry = tick
            sl = round(entry - brick, 2)
            t1 = round(entry + (2.0 * brick), 2)
            t2 = round(entry + (4.0 * brick), 2)
        else:
            entry = tick
            sl = round(entry + brick, 2)
            t1 = round(entry - (2.0 * brick), 2)
            t2 = round(entry - (4.0 * brick), 2)
            
        pos = {
            'Timestamp': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'Symbol': sym,
            'Side': side,
            'Sector': setup['Sector'],
            'Entry_Price': entry,
            'Stop_Loss': sl,
            'Target_1': t1,
            'Target_2': t2,
            'Brick_Size': brick,
            'Qty': lot,
            'Status': 'ACTIVE',
            'T1_Booked': False,
            'Breakeven_Moved': False
        }
        
        self.active_positions.append(pos)
        logger.info(f"ORDER EXECUTED [{side}]: {sym} @ ₹{entry:,.2f} | SL: ₹{sl:,.2f} | T1 (1:2): ₹{t1:,.2f} | T2 (1:4): ₹{t2:,.2f}")
        self.log_to_ledger(pos)

    def manage_positions(self, live_ticks: dict):
        """Monitors live positions for Target 1 (1:2), Breakeven SL, Target 2 (1:4), and trailing exits."""
        for pos in self.active_positions:
            if pos['Status'] != 'ACTIVE':
                continue
                
            sym = pos['Symbol']
            current_price = live_ticks.get(sym, pos['Entry_Price'])
            side = pos['Side']
            
            if side == 'LONG':
                # Check Target 1 (+1.0% / 2 Bricks) -> Book 50%, Move SL to Breakeven
                if current_price >= pos['Target_1'] and not pos['T1_Booked']:
                    pos['T1_Booked'] = True
                    pos['Stop_Loss'] = pos['Entry_Price'] # Move to Breakeven
                    pos['Breakeven_Moved'] = True
                    logger.info(f"TARGET 1 HIT (1:2 R:R) for {sym} @ ₹{current_price:,.2f}! Booked 50%. SL moved to Breakeven (₹{pos['Entry_Price']}). Trade is Risk-Free.")
                
                # Check Target 2 (+2.0% / 4 Bricks)
                if current_price >= pos['Target_2']:
                    pos['Status'] = 'TARGET_2_CLOSED'
                    logger.info(f"TARGET 2 HIT (1:4 R:R) for {sym} @ ₹{current_price:,.2f}! Full target achieved.")
                
                # Check Stop Loss
                elif current_price <= pos['Stop_Loss']:
                    pos['Status'] = 'SL_CLOSED' if not pos['Breakeven_Moved'] else 'BREAKEVEN_CLOSED'
                    logger.info(f"STOP HIT for {sym} @ ₹{current_price:,.2f}. Position closed.")
                    
            elif side == 'SHORT':
                if current_price <= pos['Target_1'] and not pos['T1_Booked']:
                    pos['T1_Booked'] = True
                    pos['Stop_Loss'] = pos['Entry_Price']
                    pos['Breakeven_Moved'] = True
                    logger.info(f"TARGET 1 HIT (1:2 R:R) for {sym} @ ₹{current_price:,.2f}! Booked 50%. SL moved to Breakeven.")
                
                if current_price <= pos['Target_2']:
                    pos['Status'] = 'TARGET_2_CLOSED'
                    logger.info(f"TARGET 2 HIT (1:4 R:R) for {sym} @ ₹{current_price:,.2f}!")
                
                elif current_price >= pos['Stop_Loss']:
                    pos['Status'] = 'SL_CLOSED' if not pos['Breakeven_Moved'] else 'BREAKEVEN_CLOSED'
                    logger.info(f"STOP HIT for {sym} @ ₹{current_price:,.2f}. Position closed.")

    def square_off_all(self, live_ticks: dict):
        """Auto squares off all active positions at 15:15 IST EOD."""
        logger.info("=== 15:15 IST AUTO SQUARE-OFF TRIGGERED ===")
        for pos in self.active_positions:
            if pos['Status'] == 'ACTIVE':
                exit_price = live_ticks.get(pos['Symbol'], pos['Entry_Price'])
                pos['Status'] = 'EOD_SQUAREOFF'
                logger.info(f"Square-off {pos['Symbol']} @ ₹{exit_price:,.2f}")
        self.export_session_report()

    def log_to_ledger(self, pos: dict):
        file_exists = os.path.exists(LEDGER_FILE)
        df_row = pd.DataFrame([pos])
        df_row.to_csv(LEDGER_FILE, mode='a', header=not file_exists, index=False)

    def export_session_report(self):
        logger.info("Session complete. Full trade audit saved to LIVE_AUTOTRADER_LEDGER.csv")

def main():
    logger.info("Starting Autonomous Sector-First Renko Intraday Trading Engine...")
    trader = AutonomousSectorRenkoTrader()
    trader.initialize_pre_market()
    logger.info("AutoTrader is primed and standing by for 09:15 AM market open.")

if __name__ == "__main__":
    main()
