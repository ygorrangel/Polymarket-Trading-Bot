"""
Polymarket Arbitrage Bot Configuration File

Telegram: @qntrade
"""
import os
from dotenv import load_dotenv

load_dotenv()

# API endpoints
GAMMA_API_URL = "https://gamma-api.polymarket.com"
CLOB_API_URL = "https://clob.polymarket.com"
DATA_API_URL = "https://data-api.polymarket.com"

# WebSocket endpoints (for real-time data)
WS_CLOB_URL = "wss://clob-ws.polymarket.com"

# Bot settings
MIN_PROFIT_MARGIN = float(os.getenv("MIN_PROFIT_MARGIN", "0.01"))  # Minimum 1% profit margin
SCAN_INTERVAL = float(os.getenv("SCAN_INTERVAL", "1.0"))  # Scan interval (seconds)
MAX_MARKETS_TO_MONITOR = int(os.getenv("MAX_MARKETS_TO_MONITOR", "100"))  # Number of markets to monitor simultaneously

# Web3 settings (for actual trading)
PRIVATE_KEY = os.getenv("PRIVATE_KEY", "")  # Wallet private key (loaded from environment variable)
POLYGON_RPC_URL = os.getenv("POLYGON_RPC_URL", "https://polygon-rpc.com")

# Data logger settings
ENABLE_DATA_LOGGING = os.getenv("ENABLE_DATA_LOGGING", "true").lower() == "true"
LOG_DIR = os.getenv("LOG_DIR", "./logs")
CSV_LOG_FILE = os.path.join(LOG_DIR, "price_data.csv")
DB_LOG_FILE = os.path.join(LOG_DIR, "price_data.db")

# Trading settings
MIN_TRADE_SIZE = float(os.getenv("MIN_TRADE_SIZE", "0.01"))  # Minimum trade amount
MAX_SLIPPAGE = float(os.getenv("MAX_SLIPPAGE", "0.01"))  # Maximum slippage (1%)

# Copy-trading settings
COPY_TRADE_ENABLED = os.getenv("COPY_TRADE_ENABLED", "false").lower() == "true"
COPY_WALLET_ADDRESSES = [
    w.strip() for w in os.getenv("COPY_WALLET_ADDRESSES", "").split(",") if w.strip()
]
COPY_MIN_SCORE = float(os.getenv("COPY_MIN_SCORE", "40.0"))       # Minimum copy score to follow
COPY_BASKET_SIZE = int(os.getenv("COPY_BASKET_SIZE", "5"))         # Wallets in copy basket
COPY_BASKET_CONSENSUS = float(os.getenv("COPY_BASKET_CONSENSUS", "0.8"))  # 80% consensus required
COPY_POLL_INTERVAL = float(os.getenv("COPY_POLL_INTERVAL", "30"))  # Seconds between position checks
COPY_MAX_POSITION_SIZE = float(os.getenv("COPY_MAX_POSITION_SIZE", "100"))  # Max $ per copied trade
COPY_PROPORTIONAL_SIZE = os.getenv("COPY_PROPORTIONAL_SIZE", "false").lower() == "true"
