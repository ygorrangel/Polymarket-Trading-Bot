"""
Copy Trader - Monitor top-ranked wallets and replicate their trades.

Workflow:
1. Load wallet basket (from portfolio_analyzer or manual config)
2. Poll positions for each wallet at regular intervals
3. Detect new positions (entries) and closed positions (exits)
4. Apply basket consensus rule (80%+ must agree on same outcome)
5. Execute copy trades when consensus is met

Usage:
    # Auto-select basket from leaderboard analysis
    python copy_trader.py --auto

    # Use manually configured wallets from .env
    python copy_trader.py

    # Dry-run mode (no real trades)
    python copy_trader.py --dry-run
"""
import time
import json
import requests
from datetime import datetime
from typing import Dict, List, Set, Optional, Any
from dataclasses import dataclass, field

from config import (
    DATA_API_URL,
    CLOB_API_URL,
    COPY_WALLET_ADDRESSES,
    COPY_BASKET_CONSENSUS,
    COPY_POLL_INTERVAL,
    COPY_MAX_POSITION_SIZE,
    COPY_MIN_SCORE,
    COPY_BASKET_SIZE,
    PRIVATE_KEY,
    POLYGON_RPC_URL,
)


@dataclass
class Position:
    """A single position held by a wallet."""
    market_id: str
    market_question: str
    outcome: str          # "Yes" or "No"
    size: float
    avg_price: float
    current_price: float = 0.0


@dataclass
class WalletState:
    """Tracked state for a single wallet."""
    address: str
    positions: Dict[str, Position] = field(default_factory=dict)  # market_id -> Position
    last_updated: Optional[str] = None


@dataclass
class CopySignal:
    """A consensus-based copy signal."""
    market_id: str
    market_question: str
    outcome: str
    agreeing_wallets: List[str]
    consensus_pct: float
    avg_price: float
    timestamp: str


class CopyTrader:
    """
    Monitors a basket of wallets and generates copy signals
    based on consensus among the basket.
    """

    def __init__(self, wallet_addresses: List[str], dry_run: bool = True):
        self.wallet_addresses = [w.lower() for w in wallet_addresses]
        self.dry_run = dry_run
        self.consensus_threshold = COPY_BASKET_CONSENSUS
        self.poll_interval = COPY_POLL_INTERVAL
        self.max_position_size = COPY_MAX_POSITION_SIZE

        # State tracking
        self.wallet_states: Dict[str, WalletState] = {
            addr: WalletState(address=addr) for addr in self.wallet_addresses
        }
        self.active_copies: Dict[str, CopySignal] = {}  # market_id -> signal
        self.signal_history: List[CopySignal] = []

        self.session = requests.Session()
        self.session.headers.update({"Accept": "application/json"})

    # ---- data fetching ------------------------------------------------

    def fetch_positions(self, address: str) -> List[Dict[str, Any]]:
        """Fetch current positions for a wallet from Polymarket Data API."""
        try:
            resp = self.session.get(
                f"{DATA_API_URL}/positions",
                params={"user": address},
                timeout=15
            )
            resp.raise_for_status()
            data = resp.json()
            return data if isinstance(data, list) else data.get("data", [])
        except Exception as e:
            print(f"[!] Failed to fetch positions for {address[:12]}...: {e}")
            return []

    # ---- state management ---------------------------------------------

    def update_wallet_state(self, address: str) -> Dict[str, Position]:
        """Update tracked positions for a wallet, return new positions."""
        raw_positions = self.fetch_positions(address)
        state = self.wallet_states[address]
        old_keys = set(state.positions.keys())

        new_positions: Dict[str, Position] = {}
        current_keys: Set[str] = set()

        for raw in raw_positions:
            market_id = raw.get("market", raw.get("conditionId", raw.get("asset", "")))
            if not market_id:
                continue
            current_keys.add(market_id)

            outcome = raw.get("outcome", raw.get("side", ""))
            size = abs(float(raw.get("size", raw.get("amount", 0))))
            price = float(raw.get("avgPrice", raw.get("price", 0)))
            question = raw.get("title", raw.get("question", market_id[:20]))
            current_price = float(raw.get("currentPrice", raw.get("curPrice", price)))

            pos = Position(
                market_id=market_id,
                market_question=question,
                outcome=outcome,
                size=size,
                avg_price=price,
                current_price=current_price
            )

            if market_id not in old_keys:
                new_positions[market_id] = pos

            state.positions[market_id] = pos

        # Remove closed positions
        closed = old_keys - current_keys
        for mk in closed:
            del state.positions[mk]

        state.last_updated = datetime.now().isoformat()
        return new_positions

    # ---- consensus detection ------------------------------------------

    def check_consensus(self) -> List[CopySignal]:
        """
        Check if basket wallets have consensus on any market.
        Returns list of actionable copy signals.
        """
        # Aggregate: for each (market_id, outcome), count how many wallets hold it
        market_votes: Dict[str, Dict[str, List[str]]] = {}  # market -> outcome -> [addresses]

        for addr, state in self.wallet_states.items():
            for market_id, pos in state.positions.items():
                if market_id not in market_votes:
                    market_votes[market_id] = {}
                if pos.outcome not in market_votes[market_id]:
                    market_votes[market_id][pos.outcome] = []
                market_votes[market_id][pos.outcome].append(addr)

        signals = []
        total_wallets = len(self.wallet_addresses)

        for market_id, outcomes in market_votes.items():
            for outcome, wallets in outcomes.items():
                pct = len(wallets) / total_wallets
                if pct >= self.consensus_threshold:
                    # Already copied?
                    if market_id in self.active_copies:
                        continue

                    # Get average price from wallet positions
                    prices = []
                    question = ""
                    for addr in wallets:
                        pos = self.wallet_states[addr].positions.get(market_id)
                        if pos:
                            prices.append(pos.avg_price)
                            question = pos.market_question

                    signal = CopySignal(
                        market_id=market_id,
                        market_question=question,
                        outcome=outcome,
                        agreeing_wallets=wallets,
                        consensus_pct=pct,
                        avg_price=sum(prices) / len(prices) if prices else 0,
                        timestamp=datetime.now().isoformat()
                    )
                    signals.append(signal)

        return signals

    # ---- trade execution (simulation) ---------------------------------

    def execute_copy(self, signal: CopySignal) -> bool:
        """Execute a copy trade based on consensus signal."""
        print(f"\n{'=' * 60}")
        print(f"COPY SIGNAL: {signal.market_question}")
        print(f"  Outcome: {signal.outcome}")
        print(f"  Consensus: {signal.consensus_pct*100:.0f}% "
              f"({len(signal.agreeing_wallets)}/{len(self.wallet_addresses)} wallets)")
        print(f"  Avg Entry Price: ${signal.avg_price:.4f}")
        print(f"  Max Position Size: ${self.max_position_size:.2f}")

        if self.dry_run:
            print(f"  [DRY RUN] Trade NOT executed")
            print(f"{'=' * 60}")
            self.active_copies[signal.market_id] = signal
            self.signal_history.append(signal)
            return True

        # Real execution would go here:
        # 1. Check current market price vs avg entry
        # 2. Calculate slippage tolerance
        # 3. Place order via CLOB API
        # 4. Confirm fill

        print(f"  [LIVE] Placing order via CLOB API ...")
        # from py_clob_client.client import ClobClient
        # client = ClobClient(CLOB_API_URL, key=PRIVATE_KEY, chain_id=137)
        # order = client.create_and_post_order(...)

        self.active_copies[signal.market_id] = signal
        self.signal_history.append(signal)
        print(f"{'=' * 60}")
        return True

    # ---- main loop ----------------------------------------------------

    def run(self):
        """Main monitoring loop."""
        print("=" * 60)
        print("Copy Trader Starting")
        print("=" * 60)
        print(f"  Wallets in basket: {len(self.wallet_addresses)}")
        print(f"  Consensus threshold: {self.consensus_threshold*100:.0f}%")
        print(f"  Poll interval: {self.poll_interval}s")
        print(f"  Max position size: ${self.max_position_size:.2f}")
        print(f"  Mode: {'DRY RUN' if self.dry_run else 'LIVE'}")
        print("-" * 60)

        for addr in self.wallet_addresses:
            print(f"  Tracking: {addr[:16]}...")

        print("-" * 60)

        try:
            cycle = 0
            while True:
                cycle += 1
                print(f"\n[Cycle {cycle}] {datetime.now().strftime('%H:%M:%S')} - Scanning wallets ...")

                # Update all wallet states
                total_new = 0
                for addr in self.wallet_addresses:
                    new_positions = self.update_wallet_state(addr)
                    if new_positions:
                        total_new += len(new_positions)
                        for mid, pos in new_positions.items():
                            print(f"  NEW: {addr[:12]}... entered {pos.outcome} on "
                                  f"{pos.market_question[:40]} @ ${pos.avg_price:.4f}")
                    time.sleep(0.3)  # rate limit between wallets

                if total_new > 0:
                    print(f"  [{total_new} new position(s) detected]")

                # Check consensus
                signals = self.check_consensus()
                for signal in signals:
                    self.execute_copy(signal)

                # Summary
                total_positions = sum(len(s.positions) for s in self.wallet_states.values())
                print(f"  Total tracked positions: {total_positions} | "
                      f"Active copies: {len(self.active_copies)} | "
                      f"Signals: {len(self.signal_history)}")

                time.sleep(self.poll_interval)

        except KeyboardInterrupt:
            print("\n\n[*] Shutting down copy trader ...")
            self._print_summary()

    def _print_summary(self):
        """Print final session summary."""
        print(f"\n{'=' * 60}")
        print("Copy Trader Session Summary")
        print(f"{'=' * 60}")
        print(f"  Total signals generated: {len(self.signal_history)}")
        print(f"  Active copies: {len(self.active_copies)}")

        if self.signal_history:
            print(f"\n  Signal History:")
            for i, sig in enumerate(self.signal_history, 1):
                print(f"    {i}. [{sig.timestamp[:19]}] {sig.outcome} on "
                      f"{sig.market_question[:40]} ({sig.consensus_pct*100:.0f}% consensus)")

        print(f"{'=' * 60}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    import argparse
    parser = argparse.ArgumentParser(description="Polymarket Copy Trader")
    parser.add_argument("--auto", action="store_true",
                        help="Auto-select wallet basket from leaderboard analysis")
    parser.add_argument("--dry-run", action="store_true", default=True,
                        help="Run in simulation mode (default)")
    parser.add_argument("--live", action="store_true",
                        help="Execute real trades (requires wallet config)")
    args = parser.parse_args()

    wallet_addresses = COPY_WALLET_ADDRESSES

    if args.auto:
        print("[*] Running portfolio analysis to select wallet basket ...")
        from portfolio_analyzer import PortfolioAnalyzer
        analyzer = PortfolioAnalyzer()
        profiles = analyzer.analyze(top_n=COPY_BASKET_SIZE, enrich=True)
        basket = PortfolioAnalyzer.recommend_basket(
            profiles, basket_size=COPY_BASKET_SIZE, min_score=COPY_MIN_SCORE
        )
        wallet_addresses = [p.address for p in basket]

    if not wallet_addresses:
        print("[!] No wallets to track.")
        print("    Set COPY_WALLET_ADDRESSES in .env or use --auto flag.")
        return

    dry_run = not args.live
    trader = CopyTrader(wallet_addresses, dry_run=dry_run)
    trader.run()


if __name__ == "__main__":
    main()
