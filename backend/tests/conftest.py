"""Tests never reach the real blockchains or Binance: wallet tracking and the big traders board are off unless a test turns them on with fake data."""
import os

os.environ.setdefault("ONCHAIN_ENABLED", "0")
os.environ.setdefault("BIG_TRADERS_ENABLED", "0")  # tests never ask the real Binance for top-trader ratios
os.environ.setdefault("LIQ_FEED", "0")  # nor OKX's liquidation WebSocket
os.environ.setdefault("TOP_TRADERS_ENABLED", "0")  # nor the real Hyperliquid for top traders
os.environ.setdefault("PUBLIC_FX_ENABLED", "0")  # nor OKX / Binance for gold, silver and EUR/USD prices
