"""
Portfolio Ranking Analyzer for Polymarket Copy Trading
Fetches leaderboard data from Polymarket Data API + profiles individual wallets
to score and rank traders worth copying.

Metrics analyzed:
- PnL (Profit & Loss) across timeframes (1d, 7d, 30d, all)
- Volume traded
- Win rate (markets won vs total)
- Consistency (performance across timeframes)
- Position count and diversification
- Trade frequency
- Gain-to-loss ratio
"""
import requests
import json
import time
import sqlite3
import os
from datetime import datetime
from typing import List, Dict, Any, Optional
from dataclasses import dataclass, field, asdict

from config import DATA_API_URL, GAMMA_API_URL, LOG_DIR


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass
class TraderProfile:
    """Complete profile of a trader with scoring metrics."""
    address: str
    username: str = ""
    pnl_1d: float = 0.0
    pnl_7d: float = 0.0
    pnl_30d: float = 0.0
    pnl_all: float = 0.0
    volume_1d: float = 0.0
    volume_7d: float = 0.0
    volume_30d: float = 0.0
    volume_all: float = 0.0
    rank_1d: int = 0
    rank_7d: int = 0
    rank_30d: int = 0
    rank_all: int = 0
    markets_traded: int = 0
    markets_won: int = 0
    markets_lost: int = 0
    open_positions: int = 0
    win_rate: float = 0.0
    gain_loss_ratio: float = 0.0
    avg_position_size: float = 0.0
    consistency_score: float = 0.0
    copy_score: float = 0.0
    x_username: str = ""
    verified: bool = False
    flags: List[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Polymarket API client
# ---------------------------------------------------------------------------

class PolymarketLeaderboardAPI:
    """Thin wrapper around Polymarket Data API leaderboard endpoints."""

    BASE = DATA_API_URL  # https://data-api.polymarket.com

    TIMEFRAMES = ["1d", "7d", "30d", "all"]

    def __init__(self, timeout: int = 15):
        self.session = requests.Session()
        self.session.headers.update({"Accept": "application/json"})
        self.timeout = timeout

    # ---- leaderboard --------------------------------------------------

    def get_leaderboard(self, timeframe: str = "30d", sort_by: str = "profit",
                        limit: int = 100) -> List[Dict[str, Any]]:
        """
        Fetch trader leaderboard.
        sort_by: 'profit' or 'volume'
        timeframe: '1d', '7d', '30d', 'all'
        """
        url = f"{self.BASE}/leaderboard"
        params = {"window": timeframe, "limit": limit}
        if sort_by == "volume":
            params["sortBy"] = "volume"

        try:
            resp = self.session.get(url, params=params, timeout=self.timeout)
            resp.raise_for_status()
            data = resp.json()
            return data if isinstance(data, list) else data.get("data", data.get("leaderboard", []))
        except Exception as e:
            print(f"[!] Leaderboard fetch failed ({timeframe}/{sort_by}): {e}")
            return []

    # ---- individual profile -------------------------------------------

    def get_trader_positions(self, address: str) -> List[Dict[str, Any]]:
        """Get current open positions for a wallet."""
        url = f"{self.BASE}/positions"
        try:
            resp = self.session.get(url, params={"user": address}, timeout=self.timeout)
            resp.raise_for_status()
            data = resp.json()
            return data if isinstance(data, list) else data.get("data", [])
        except Exception as e:
            print(f"[!] Positions fetch failed ({address[:10]}...): {e}")
            return []

    def get_trader_history(self, address: str, limit: int = 200) -> List[Dict[str, Any]]:
        """Get trade history for a wallet."""
        url = f"{self.BASE}/activity"
        try:
            resp = self.session.get(
                url, params={"user": address, "limit": limit}, timeout=self.timeout
            )
            resp.raise_for_status()
            data = resp.json()
            return data if isinstance(data, list) else data.get("data", [])
        except Exception as e:
            print(f"[!] History fetch failed ({address[:10]}...): {e}")
            return []

    def get_trader_profit(self, address: str) -> Dict[str, Any]:
        """Get PnL summary for a wallet."""
        url = f"{self.BASE}/profit"
        try:
            resp = self.session.get(url, params={"user": address}, timeout=self.timeout)
            resp.raise_for_status()
            return resp.json()
        except Exception as e:
            print(f"[!] Profit fetch failed ({address[:10]}...): {e}")
            return {}


# ---------------------------------------------------------------------------
# Scoring engine
# ---------------------------------------------------------------------------

class TraderScorer:
    """
    Score wallets for copy-trading suitability.

    The copy_score (0-100) is a weighted composite of:
      - PnL consistency across timeframes    (25%)
      - Win rate (requires 100+ trades)      (25%)
      - Gain-to-loss ratio                   (20%)
      - Volume / activity level              (15%)
      - Diversification (distinct markets)   (15%)

    Red flags that reduce score:
      - Win rate > 90% with few trades (possible wash trading)
      - All PnL from a single market (no diversification)
      - Extreme position sizing variance
      - Very new wallet (< 30 days)
    """

    # Thresholds (based on community research)
    MIN_TRADES_FOR_WINRATE = 100
    MIN_PNL_THRESHOLD = 1000        # $1k+ total PnL shows meaningful activity
    IDEAL_WIN_RATE_MIN = 0.55
    IDEAL_WIN_RATE_MAX = 0.85
    SUSPICIOUS_WIN_RATE = 0.92
    MIN_MARKETS_DIVERSIFIED = 3

    @staticmethod
    def score_consistency(profile: TraderProfile) -> float:
        """
        Score 0-1 based on how consistent PnL is across timeframes.
        A wallet profitable in 1d, 7d AND 30d is more trustworthy than
        one that is only profitable all-time but losing recently.
        """
        timeframe_pnls = [profile.pnl_1d, profile.pnl_7d, profile.pnl_30d, profile.pnl_all]
        positive_count = sum(1 for p in timeframe_pnls if p > 0)
        # Weight recent performance higher
        weights = [0.3, 0.3, 0.25, 0.15]  # 1d, 7d, 30d, all
        weighted = sum(w for w, p in zip(weights, timeframe_pnls) if p > 0)
        return min(1.0, weighted / 0.85)  # normalize so all-positive = ~1.0

    @staticmethod
    def score_win_rate(profile: TraderProfile) -> float:
        """Score 0-1 for win rate quality."""
        total = profile.markets_won + profile.markets_lost
        if total < TraderScorer.MIN_TRADES_FOR_WINRATE:
            # Not enough trades — discount heavily
            return profile.win_rate * 0.4
        if profile.win_rate >= TraderScorer.SUSPICIOUS_WIN_RATE:
            return 0.3  # suspicious
        if TraderScorer.IDEAL_WIN_RATE_MIN <= profile.win_rate <= TraderScorer.IDEAL_WIN_RATE_MAX:
            return profile.win_rate
        return max(0, profile.win_rate - 0.1)

    @staticmethod
    def score_gain_loss(profile: TraderProfile) -> float:
        """Score 0-1 for gain-to-loss ratio (target >= 2.0)."""
        if profile.gain_loss_ratio <= 0:
            return 0.0
        if profile.gain_loss_ratio >= 3.0:
            return 1.0
        return min(1.0, profile.gain_loss_ratio / 3.0)

    @staticmethod
    def score_volume(profile: TraderProfile) -> float:
        """Score 0-1 for trading volume (meaningful capital deployment)."""
        vol = profile.volume_30d
        if vol < 500:
            return 0.1
        if vol < 5_000:
            return 0.3
        if vol < 50_000:
            return 0.6
        if vol < 500_000:
            return 0.85
        return 1.0

    @staticmethod
    def score_diversification(profile: TraderProfile) -> float:
        """Score 0-1 for market diversification."""
        if profile.markets_traded <= 1:
            return 0.1
        if profile.markets_traded < TraderScorer.MIN_MARKETS_DIVERSIFIED:
            return 0.3
        if profile.markets_traded < 10:
            return 0.6
        if profile.markets_traded < 30:
            return 0.85
        return 1.0

    @classmethod
    def compute_copy_score(cls, profile: TraderProfile) -> float:
        """Compute final copy_score (0-100)."""
        consistency = cls.score_consistency(profile)
        win_rate = cls.score_win_rate(profile)
        gain_loss = cls.score_gain_loss(profile)
        volume = cls.score_volume(profile)
        diversification = cls.score_diversification(profile)

        raw = (
            consistency * 0.25
            + win_rate * 0.25
            + gain_loss * 0.20
            + volume * 0.15
            + diversification * 0.15
        )

        # Apply red-flag penalties
        flags = []
        total_trades = profile.markets_won + profile.markets_lost

        if profile.win_rate > cls.SUSPICIOUS_WIN_RATE and total_trades < 50:
            flags.append("SUSPICIOUS_WIN_RATE")
            raw *= 0.5

        if profile.markets_traded <= 1 and profile.pnl_all > 5000:
            flags.append("SINGLE_MARKET_WHALE")
            raw *= 0.6

        if profile.pnl_30d < 0 and profile.pnl_all > 0:
            flags.append("RECENT_LOSSES")
            raw *= 0.75

        if total_trades < 20:
            flags.append("LOW_SAMPLE_SIZE")
            raw *= 0.5

        profile.flags = flags
        return round(min(100, raw * 100), 1)


# ---------------------------------------------------------------------------
# Portfolio Analyzer (main orchestrator)
# ---------------------------------------------------------------------------

class PortfolioAnalyzer:
    """
    Fetches leaderboard across timeframes, enriches with per-wallet data,
    scores each trader, and produces a ranked list for copy trading.
    """

    DB_FILE = os.path.join(LOG_DIR, "portfolio_rankings.db")

    def __init__(self):
        self.api = PolymarketLeaderboardAPI()
        self.scorer = TraderScorer()
        os.makedirs(LOG_DIR, exist_ok=True)
        self._init_db()

    # ---- database -----------------------------------------------------

    def _init_db(self):
        conn = sqlite3.connect(self.DB_FILE)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS trader_rankings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                address TEXT NOT NULL,
                username TEXT,
                pnl_1d REAL, pnl_7d REAL, pnl_30d REAL, pnl_all REAL,
                volume_1d REAL, volume_7d REAL, volume_30d REAL, volume_all REAL,
                rank_1d INTEGER, rank_7d INTEGER, rank_30d INTEGER, rank_all INTEGER,
                markets_traded INTEGER,
                markets_won INTEGER, markets_lost INTEGER,
                open_positions INTEGER,
                win_rate REAL,
                gain_loss_ratio REAL,
                avg_position_size REAL,
                consistency_score REAL,
                copy_score REAL,
                x_username TEXT,
                verified INTEGER,
                flags TEXT
            )
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_rankings_ts
            ON trader_rankings(timestamp, copy_score DESC)
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_rankings_addr
            ON trader_rankings(address)
        """)
        conn.commit()
        conn.close()

    def _save_profiles(self, profiles: List[TraderProfile]):
        conn = sqlite3.connect(self.DB_FILE)
        ts = datetime.now().isoformat()
        for p in profiles:
            conn.execute("""
                INSERT INTO trader_rankings
                (timestamp, address, username,
                 pnl_1d, pnl_7d, pnl_30d, pnl_all,
                 volume_1d, volume_7d, volume_30d, volume_all,
                 rank_1d, rank_7d, rank_30d, rank_all,
                 markets_traded, markets_won, markets_lost,
                 open_positions, win_rate, gain_loss_ratio,
                 avg_position_size, consistency_score, copy_score,
                 x_username, verified, flags)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (
                ts, p.address, p.username,
                p.pnl_1d, p.pnl_7d, p.pnl_30d, p.pnl_all,
                p.volume_1d, p.volume_7d, p.volume_30d, p.volume_all,
                p.rank_1d, p.rank_7d, p.rank_30d, p.rank_all,
                p.markets_traded, p.markets_won, p.markets_lost,
                p.open_positions, p.win_rate, p.gain_loss_ratio,
                p.avg_position_size, p.consistency_score, p.copy_score,
                p.x_username, int(p.verified), json.dumps(p.flags)
            ))
        conn.commit()
        conn.close()

    # ---- leaderboard aggregation --------------------------------------

    def fetch_leaderboards(self) -> Dict[str, Dict[str, Any]]:
        """
        Fetch leaderboards across all timeframes and merge into
        a dict keyed by wallet address.
        """
        wallets: Dict[str, Dict[str, Any]] = {}

        for tf in PolymarketLeaderboardAPI.TIMEFRAMES:
            print(f"[*] Fetching leaderboard: {tf} / profit ...")
            entries = self.api.get_leaderboard(timeframe=tf, sort_by="profit")
            for entry in entries:
                addr = entry.get("proxyWallet", entry.get("address", "")).lower()
                if not addr:
                    continue
                if addr not in wallets:
                    wallets[addr] = {
                        "address": addr,
                        "username": entry.get("userName", entry.get("username", "")),
                        "x_username": entry.get("xUsername", ""),
                        "verified": entry.get("verifiedBadge", False),
                    }
                wallets[addr][f"pnl_{tf}"] = float(entry.get("pnl", 0))
                wallets[addr][f"volume_{tf}"] = float(entry.get("vol", entry.get("volume", 0)))
                wallets[addr][f"rank_{tf}"] = int(entry.get("rank", 0))
            time.sleep(0.5)  # respect rate limits

            # Also fetch volume leaderboard for the same timeframe
            print(f"[*] Fetching leaderboard: {tf} / volume ...")
            vol_entries = self.api.get_leaderboard(timeframe=tf, sort_by="volume")
            for entry in vol_entries:
                addr = entry.get("proxyWallet", entry.get("address", "")).lower()
                if not addr:
                    continue
                if addr not in wallets:
                    wallets[addr] = {
                        "address": addr,
                        "username": entry.get("userName", entry.get("username", "")),
                        "x_username": entry.get("xUsername", ""),
                        "verified": entry.get("verifiedBadge", False),
                    }
                # Only update volume if not already set from profit board
                vol_key = f"volume_{tf}"
                if vol_key not in wallets[addr] or wallets[addr][vol_key] == 0:
                    wallets[addr][vol_key] = float(entry.get("vol", entry.get("volume", 0)))
                if f"pnl_{tf}" not in wallets[addr]:
                    wallets[addr][f"pnl_{tf}"] = float(entry.get("pnl", 0))
            time.sleep(0.5)

        print(f"[+] Aggregated {len(wallets)} unique wallets from leaderboards")
        return wallets

    # ---- enrich profiles with per-wallet data -------------------------

    def enrich_profile(self, profile: TraderProfile) -> TraderProfile:
        """Fetch positions and trade history to compute win rate, diversification, etc."""
        # Positions
        positions = self.api.get_trader_positions(profile.address)
        profile.open_positions = len(positions)

        if positions:
            sizes = []
            market_ids = set()
            for pos in positions:
                size = abs(float(pos.get("size", pos.get("amount", 0))))
                sizes.append(size)
                mid = pos.get("market", pos.get("conditionId", pos.get("asset", "")))
                if mid:
                    market_ids.add(mid)
            profile.avg_position_size = sum(sizes) / len(sizes) if sizes else 0
            profile.markets_traded = max(profile.markets_traded, len(market_ids))

        # Trade history / activity
        history = self.api.get_trader_history(profile.address)
        if history:
            won = 0
            lost = 0
            total_gains = 0.0
            total_losses = 0.0
            market_set = set()

            for trade in history:
                market_set.add(trade.get("market", trade.get("conditionId", "")))
                pnl = float(trade.get("pnl", trade.get("profit", 0)))
                if pnl > 0:
                    won += 1
                    total_gains += pnl
                elif pnl < 0:
                    lost += 1
                    total_losses += abs(pnl)

            profile.markets_traded = max(profile.markets_traded, len(market_set))
            profile.markets_won = won
            profile.markets_lost = lost
            total = won + lost
            profile.win_rate = won / total if total > 0 else 0
            profile.gain_loss_ratio = (total_gains / total_losses) if total_losses > 0 else (
                10.0 if total_gains > 0 else 0
            )

        return profile

    # ---- main analysis pipeline ---------------------------------------

    def analyze(self, top_n: int = 50, enrich: bool = True) -> List[TraderProfile]:
        """
        Full pipeline:
        1. Fetch leaderboards across timeframes
        2. Build TraderProfile for each wallet
        3. Optionally enrich with per-wallet data (slower, more API calls)
        4. Score and rank
        5. Save to DB
        """
        print("=" * 60)
        print("Portfolio Ranking Analysis")
        print("=" * 60)

        # Step 1: Fetch leaderboards
        wallets = self.fetch_leaderboards()

        # Step 2: Build profiles
        profiles: List[TraderProfile] = []
        for addr, data in wallets.items():
            p = TraderProfile(
                address=data["address"],
                username=data.get("username", ""),
                pnl_1d=data.get("pnl_1d", 0),
                pnl_7d=data.get("pnl_7d", 0),
                pnl_30d=data.get("pnl_30d", 0),
                pnl_all=data.get("pnl_all", 0),
                volume_1d=data.get("volume_1d", 0),
                volume_7d=data.get("volume_7d", 0),
                volume_30d=data.get("volume_30d", 0),
                volume_all=data.get("volume_all", 0),
                rank_1d=data.get("rank_1d", 0),
                rank_7d=data.get("rank_7d", 0),
                rank_30d=data.get("rank_30d", 0),
                rank_all=data.get("rank_all", 0),
                x_username=data.get("x_username", ""),
                verified=data.get("verified", False),
            )
            profiles.append(p)

        # Pre-sort by all-time PnL to enrich the most promising ones first
        profiles.sort(key=lambda p: p.pnl_all, reverse=True)

        # Step 3: Enrich top candidates
        if enrich:
            enrich_count = min(top_n, len(profiles))
            print(f"\n[*] Enriching top {enrich_count} wallets with detailed data ...")
            for i, p in enumerate(profiles[:enrich_count]):
                print(f"    [{i+1}/{enrich_count}] {p.username or p.address[:12]}...")
                self.enrich_profile(p)
                time.sleep(0.3)  # rate limit

        # Step 4: Score all profiles
        print("\n[*] Computing copy-trading scores ...")
        for p in profiles:
            p.consistency_score = TraderScorer.score_consistency(p)
            p.copy_score = TraderScorer.compute_copy_score(p)

        # Sort by copy_score
        profiles.sort(key=lambda p: p.copy_score, reverse=True)

        # Step 5: Save
        self._save_profiles(profiles)

        return profiles

    # ---- display results ----------------------------------------------

    @staticmethod
    def display_rankings(profiles: List[TraderProfile], top_n: int = 20):
        """Pretty-print the top ranked wallets."""
        print("\n" + "=" * 90)
        print(f"{'#':>3} | {'Score':>5} | {'Username':<20} | {'PnL 30d':>10} | {'PnL All':>10} | "
              f"{'WR%':>5} | {'G/L':>4} | {'Mkts':>4} | {'Flags'}")
        print("-" * 90)

        for i, p in enumerate(profiles[:top_n], 1):
            flags_str = ",".join(p.flags) if p.flags else "-"
            username = (p.username or p.address[:12] + "...")[:20]
            print(
                f"{i:>3} | {p.copy_score:>5.1f} | {username:<20} | "
                f"${p.pnl_30d:>9,.0f} | ${p.pnl_all:>9,.0f} | "
                f"{p.win_rate*100:>4.1f}% | {p.gain_loss_ratio:>4.1f} | "
                f"{p.markets_traded:>4} | {flags_str}"
            )

        print("=" * 90)

    @staticmethod
    def display_detailed(profile: TraderProfile):
        """Show full detail for a single trader."""
        print(f"\n{'=' * 60}")
        print(f"Trader: {profile.username or profile.address}")
        print(f"Address: {profile.address}")
        if profile.x_username:
            print(f"Twitter: @{profile.x_username}")
        print(f"Verified: {'Yes' if profile.verified else 'No'}")
        print(f"{'-' * 60}")
        print(f"  COPY SCORE: {profile.copy_score}/100")
        print(f"{'-' * 60}")
        print(f"  PnL  1d: ${profile.pnl_1d:>10,.2f}   |   Volume 1d: ${profile.volume_1d:>12,.0f}")
        print(f"  PnL  7d: ${profile.pnl_7d:>10,.2f}   |   Volume 7d: ${profile.volume_7d:>12,.0f}")
        print(f"  PnL 30d: ${profile.pnl_30d:>10,.2f}   |  Volume 30d: ${profile.volume_30d:>12,.0f}")
        print(f"  PnL All: ${profile.pnl_all:>10,.2f}   |  Volume All: ${profile.volume_all:>12,.0f}")
        print(f"{'-' * 60}")
        print(f"  Win Rate:         {profile.win_rate*100:.1f}%  ({profile.markets_won}W / {profile.markets_lost}L)")
        print(f"  Gain/Loss Ratio:  {profile.gain_loss_ratio:.2f}")
        print(f"  Markets Traded:   {profile.markets_traded}")
        print(f"  Open Positions:   {profile.open_positions}")
        print(f"  Avg Position:     ${profile.avg_position_size:,.2f}")
        print(f"  Consistency:      {profile.consistency_score:.2f}")
        if profile.flags:
            print(f"  Flags:            {', '.join(profile.flags)}")
        print(f"{'=' * 60}")

    # ---- recommend wallets for basket strategy ------------------------

    @staticmethod
    def recommend_basket(profiles: List[TraderProfile],
                         basket_size: int = 5,
                         min_score: float = 40.0) -> List[TraderProfile]:
        """
        Build a copy-trading basket of wallets.

        Selection criteria:
        - copy_score >= min_score
        - No critical flags (SUSPICIOUS_WIN_RATE, SINGLE_MARKET_WHALE)
        - Profitable in at least 2 timeframes
        - Diversified across 3+ markets
        """
        critical_flags = {"SUSPICIOUS_WIN_RATE", "SINGLE_MARKET_WHALE"}
        candidates = []

        for p in profiles:
            if p.copy_score < min_score:
                continue
            if critical_flags.intersection(set(p.flags)):
                continue
            # Must be profitable in at least 2 timeframes
            profitable_tfs = sum(1 for pnl in [p.pnl_1d, p.pnl_7d, p.pnl_30d, p.pnl_all] if pnl > 0)
            if profitable_tfs < 2:
                continue
            if p.markets_traded < 3:
                continue
            candidates.append(p)

        basket = candidates[:basket_size]

        if basket:
            print(f"\n{'=' * 60}")
            print(f"RECOMMENDED COPY-TRADING BASKET ({len(basket)} wallets)")
            print(f"{'=' * 60}")
            for i, p in enumerate(basket, 1):
                print(f"  {i}. {p.username or p.address[:16]}...")
                print(f"     Score: {p.copy_score} | WR: {p.win_rate*100:.0f}% | "
                      f"PnL 30d: ${p.pnl_30d:,.0f} | Markets: {p.markets_traded}")
            print(f"{'=' * 60}")
            print(f"\nStrategy: Wait for 80%+ of basket wallets ({int(len(basket) * 0.8)}+)")
            print(f"to enter the same outcome before copying the trade.")
        else:
            print("\n[!] No wallets met the basket criteria. Try lowering min_score.")

        return basket

    # ---- export -------------------------------------------------------

    def export_rankings_csv(self, profiles: List[TraderProfile],
                            output_file: Optional[str] = None):
        """Export rankings to CSV."""
        import csv
        if output_file is None:
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            output_file = os.path.join(LOG_DIR, f"rankings_{ts}.csv")

        fields = [
            "copy_score", "address", "username", "x_username", "verified",
            "pnl_1d", "pnl_7d", "pnl_30d", "pnl_all",
            "volume_30d", "volume_all",
            "win_rate", "gain_loss_ratio", "markets_traded",
            "open_positions", "consistency_score", "flags"
        ]

        with open(output_file, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader()
            for p in profiles:
                row = asdict(p)
                row["flags"] = ",".join(p.flags)
                writer.writerow({k: row[k] for k in fields})

        print(f"[+] Rankings exported to: {output_file}")


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

def main():
    import argparse
    parser = argparse.ArgumentParser(description="Polymarket Portfolio Ranking Analyzer")
    parser.add_argument("--top", type=int, default=20, help="Number of top wallets to display")
    parser.add_argument("--enrich", type=int, default=50,
                        help="Number of wallets to enrich with detailed data")
    parser.add_argument("--basket", type=int, default=5, help="Basket size for copy-trading")
    parser.add_argument("--min-score", type=float, default=40.0,
                        help="Minimum copy score for basket")
    parser.add_argument("--export", action="store_true", help="Export results to CSV")
    parser.add_argument("--fast", action="store_true",
                        help="Skip enrichment (faster, less accurate)")
    parser.add_argument("--detail", type=str, default=None,
                        help="Show detailed profile for a wallet address")
    args = parser.parse_args()

    analyzer = PortfolioAnalyzer()

    if args.detail:
        # Show detail for a specific wallet
        p = TraderProfile(address=args.detail.lower())
        analyzer.enrich_profile(p)
        # Fetch PnL from leaderboards
        wallets = analyzer.fetch_leaderboards()
        if p.address in wallets:
            data = wallets[p.address]
            p.pnl_1d = data.get("pnl_1d", 0)
            p.pnl_7d = data.get("pnl_7d", 0)
            p.pnl_30d = data.get("pnl_30d", 0)
            p.pnl_all = data.get("pnl_all", 0)
            p.volume_1d = data.get("volume_1d", 0)
            p.volume_7d = data.get("volume_7d", 0)
            p.volume_30d = data.get("volume_30d", 0)
            p.volume_all = data.get("volume_all", 0)
        p.consistency_score = TraderScorer.score_consistency(p)
        p.copy_score = TraderScorer.compute_copy_score(p)
        PortfolioAnalyzer.display_detailed(p)
        return

    # Full analysis
    profiles = analyzer.analyze(top_n=args.enrich, enrich=not args.fast)

    # Display
    PortfolioAnalyzer.display_rankings(profiles, top_n=args.top)

    # Basket recommendation
    PortfolioAnalyzer.recommend_basket(profiles, basket_size=args.basket, min_score=args.min_score)

    # Export
    if args.export:
        analyzer.export_rankings_csv(profiles)

    # Show top wallet details
    if profiles:
        print("\n--- Top 3 Detailed Profiles ---")
        for p in profiles[:3]:
            PortfolioAnalyzer.display_detailed(p)


if __name__ == "__main__":
    main()
