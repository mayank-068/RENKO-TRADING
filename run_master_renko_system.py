"""
The Master Renko System Interactive CLI & Position Calculator
Integrates:
  - Account Risk Sizing Calculator (1% Rule)
  - Asset Calibration Matrix
  - Real-Time Trade Bracket Generator (SL, Breakeven, TP1, TP2)
"""

import sys

ASSET_MATRIX = {
    "NVDA": {"name": "NVIDIA", "brick": 0.50, "delta_ticker": "NVDAXUSD"},
    "TSLA": {"name": "Tesla", "brick": 1.00, "delta_ticker": "TSLAXUSD"},
    "AAPL": {"name": "Apple", "brick": 0.30, "delta_ticker": "AAPLXUSD"},
    "AMD":  {"name": "AMD", "brick": 0.50, "delta_ticker": "AMDXUSD"},
    "META": {"name": "Meta Platforms", "brick": 1.50, "delta_ticker": "METAXUSD"},
    "AMZN": {"name": "Amazon", "brick": 0.60, "delta_ticker": "AMZNXUSD"},
    "MSFT": {"name": "Microsoft", "brick": 1.00, "delta_ticker": "MSFTXUSD"},
    "GOOGL":{"name": "Alphabet", "brick": 0.50, "delta_ticker": "GOOGLXUSD"},
    "PLTR": {"name": "Palantir", "brick": 0.25, "delta_ticker": "PLTRXUSD"},
    "MSTR": {"name": "MicroStrategy", "brick": 3.00, "delta_ticker": "MSTRXUSD"},
}

def print_header():
    print("\n" + "="*75)
    print("      THE MASTER INTRADAY RENKO TRADING SYSTEM (70.6% WIN RATE)")
    print("="*75)

def display_matrix():
    print(f"\n{'Ticker':<8} {'Company':<16} {'Brick':<8} {'Risk (2 Bricks)':<16} {'TP1 (1:3)':<12} {'TP2 (1:5)':<12}")
    print("-" * 75)
    for tkr, data in ASSET_MATRIX.items():
        b = data['brick']
        risk = b * 2.0
        tp1 = b * 6.0
        tp2 = b * 10.0
        print(f"{tkr:<8} {data['name']:<16} ${b:<7.2f} ${risk:<15.2f} +${tp1:<11.2f} +${tp2:<11.2f}")
    print("-" * 75)

def calculate_trade(account_equity, risk_pct, ticker, current_price, direction="LONG"):
    ticker = ticker.upper()
    if ticker not in ASSET_MATRIX:
        print(f"Error: {ticker} not in calibrated matrix.")
        return
    
    asset = ASSET_MATRIX[ticker]
    brick = asset['brick']
    risk_dollars = account_equity * (risk_pct / 100.0)
    
    # 2 bricks risk
    stop_distance = brick * 2.0
    shares = int(risk_dollars / stop_distance)
    if shares == 0:
        shares = 1
        
    be_distance = brick * 3.0
    tp1_distance = brick * 6.0
    tp2_distance = brick * 10.0
    
    direction = direction.upper()
    if direction == "LONG":
        sl_price = current_price - stop_distance
        be_trigger = current_price + be_distance
        be_new_sl = current_price + brick # Lock +1 brick profit
        tp1_price = current_price + tp1_distance
        tp2_price = current_price + tp2_distance
    else:
        sl_price = current_price + stop_distance
        be_trigger = current_price - be_distance
        be_new_sl = current_price - brick
        tp1_price = current_price - tp1_distance
        tp2_price = current_price - tp2_distance

    print("\n" + "="*60)
    print(f" TRADE EXECUTION CARD: {ticker} ({asset['name']}) - {direction}")
    print("="*60)
    print(f" Account Equity        : ${account_equity:,.2f}")
    print(f" Risk Budget ({risk_pct}%)     : ${risk_dollars:,.2f}")
    print(f" Position Size         : {shares} shares / contracts")
    print(f" Delta Exchange Symbol : {asset['delta_ticker']}")
    print("-" * 60)
    print(f" Entry Price           : ${current_price:.2f}")
    print(f" Initial Stop Loss     : ${sl_price:.2f}  (Risk: ${stop_distance:.2f} / -1.0R)")
    print(f" Breakeven Trigger     : ${be_trigger:.2f}  (+1.5R)")
    print(f"   --> Move SL to      : ${be_new_sl:.2f}  (Locks +${brick:.2f} profit)")
    print(f" Target 1 (50% Size)   : ${tp1_price:.2f}  (+${tp1_distance:.2f} / +3.0R)")
    print(f" Target 2 (50% Size)   : ${tp2_price:.2f}  (+${tp2_distance:.2f} / +5.0R)")
    print("="*60 + "\n")

if __name__ == "__main__":
    print_header()
    display_matrix()
    
    # Example calculation
    print("SAMPLE ORDER SIZING: $50,000 Account, NVDA Long at $140.00")
    calculate_trade(account_equity=50000, risk_pct=1.0, ticker="NVDA", current_price=140.00, direction="LONG")
