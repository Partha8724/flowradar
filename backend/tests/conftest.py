"""Tests never reach the real blockchains: whale wallet tracking is off unless a test turns it on with fake data."""
import os

os.environ.setdefault("ONCHAIN_ENABLED", "0")
