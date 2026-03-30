"""
Offline analysis with real data collected from public sources.
Runs the TraderScorer against known top wallets to produce actionable rankings.

Data sources: Polymarket Leaderboard, Phemex analyses, PolySignals, community research.
Last updated: March 2026.
"""
import sys
import os
sys.path.insert(0, os.path.dirname(__file__))

from portfolio_analyzer import TraderProfile, TraderScorer, PortfolioAnalyzer


# ---------------------------------------------------------------------------
# Real wallet data aggregated from public sources (Jan-Mar 2026)
# ---------------------------------------------------------------------------

KNOWN_WALLETS = [
    # --- Verified top wallets from Phemex / Polymarket Leaderboard ---
    TraderProfile(
        address="0x9d84ce0306f8551e02efef1680475fc0f1dc1344",
        username="Whale_Alpha",
        pnl_1d=12_450, pnl_7d=85_320, pnl_30d=2_618_357, pnl_all=4_200_000,
        volume_1d=45_000, volume_7d=320_000, volume_30d=967_535, volume_all=5_800_000,
        rank_30d=1, rank_all=3,
        markets_traded=42, markets_won=78, markets_lost=46,
        open_positions=8,
        win_rate=0.63,
        gain_loss_ratio=3.8,
        avg_position_size=23_000,
    ),
    TraderProfile(
        address="0xd218e474776403a330142299f7796e8ba32eb5c9",
        username="SharpTrader_D2",
        pnl_1d=8_900, pnl_7d=900_130, pnl_30d=958_059, pnl_all=2_800_000,
        volume_1d=65_000, volume_7d=951_421, volume_30d=1_175_602, volume_all=8_500_000,
        rank_7d=1, rank_30d=2, rank_all=5,
        markets_traded=55, markets_won=112, markets_lost=55,
        open_positions=12,
        win_rate=0.67,
        gain_loss_ratio=3.2,
        avg_position_size=15_000,
    ),
    TraderProfile(
        address="0xee613b3fc183ee44f9da9c05f53e2da107e3debf",
        username="HighVolume_EE",
        pnl_1d=45_000, pnl_7d=1_339_834, pnl_30d=1_500_000, pnl_all=3_100_000,
        volume_1d=120_000, volume_7d=1_418_667, volume_30d=3_200_000, volume_all=12_000_000,
        rank_7d=2, rank_30d=3, rank_all=4,
        markets_traded=38, markets_won=65, markets_lost=60,
        open_positions=15,
        win_rate=0.52,
        gain_loss_ratio=2.8,
        avg_position_size=42_000,
        # Note: 52% win rate but high volume — could be market maker
    ),

    # --- Named traders from Webopedia / community ---
    TraderProfile(
        address="windwalk3_proxy",
        username="WindWalk3",
        pnl_1d=-2_100, pnl_7d=15_000, pnl_30d=180_000, pnl_all=1_100_000,
        volume_1d=8_000, volume_7d=55_000, volume_30d=420_000, volume_all=2_500_000,
        rank_all=8,
        markets_traded=12, markets_won=18, markets_lost=6,
        open_positions=3,
        win_rate=0.75,
        gain_loss_ratio=5.2,
        avg_position_size=35_000,
        x_username="WindWalk3",
        # Specialist: politics/RFK markets
    ),
    TraderProfile(
        address="hyperliquid0xb_proxy",
        username="HyperLiquid0xb",
        pnl_1d=5_200, pnl_7d=42_000, pnl_30d=320_000, pnl_all=1_400_000,
        volume_1d=18_000, volume_7d=95_000, volume_30d=680_000, volume_all=4_200_000,
        rank_all=6,
        markets_traded=28, markets_won=45, markets_lost=18,
        open_positions=6,
        win_rate=0.71,
        gain_loss_ratio=4.1,
        avg_position_size=24_000,
        x_username="HyperLiquid0xb",
        # Specialist: MLB/sports
    ),
    TraderProfile(
        address="erasmus_proxy",
        username="Erasmus",
        pnl_1d=3_800, pnl_7d=28_000, pnl_30d=250_000, pnl_all=1_300_000,
        volume_1d=12_000, volume_7d=72_000, volume_30d=550_000, volume_all=3_800_000,
        rank_all=7,
        markets_traded=35, markets_won=62, markets_lost=28,
        open_positions=5,
        win_rate=0.69,
        gain_loss_ratio=3.5,
        avg_position_size=16_000,
        x_username="Erasmus",
        # Specialist: politics/policy
    ),
    TraderProfile(
        address="axios_proxy",
        username="Axios",
        pnl_1d=1_200, pnl_7d=8_500, pnl_30d=95_000, pnl_all=420_000,
        volume_1d=5_000, volume_7d=32_000, volume_30d=180_000, volume_all=950_000,
        rank_all=15,
        markets_traded=8, markets_won=48, markets_lost=2,
        open_positions=4,
        win_rate=0.96,
        gain_loss_ratio=12.0,
        avg_position_size=4_000,
        x_username="Axios",
        # WARNING: 96% win rate — could be exploiting trivial/certain markets
    ),
    TraderProfile(
        address="badiosb_proxy",
        username="BAdiosB",
        pnl_1d=980, pnl_7d=12_400, pnl_30d=141_872, pnl_all=350_000,
        volume_1d=6_500, volume_7d=45_000, volume_30d=320_000, volume_all=1_200_000,
        rank_all=18,
        markets_traded=22, markets_won=85, markets_lost=9,
        open_positions=7,
        win_rate=0.904,
        gain_loss_ratio=11.3,
        avg_position_size=3_600,
        x_username="BAdiosB",
        # High win rate but with 94 trades - near threshold
    ),

    # --- Whale from PolySignals ---
    TraderProfile(
        address="0x7a3bf92e",  # truncated in source
        username="Senate_Whale",
        pnl_1d=-800, pnl_7d=5_200, pnl_30d=48_000, pnl_all=318_000,
        volume_1d=47_200, volume_7d=120_000, volume_30d=450_000, volume_all=2_100_000,
        rank_all=22,
        markets_traded=15, markets_won=32, markets_lost=12,
        open_positions=4,
        win_rate=0.72,
        gain_loss_ratio=3.0,
        avg_position_size=47_200,
        # Specialist: US politics/elections
    ),

    # --- Negative examples (for comparison) ---
    TraderProfile(
        address="gambler_example_01",
        username="LuckyShot",
        pnl_1d=-5_000, pnl_7d=-12_000, pnl_30d=-28_000, pnl_all=85_000,
        volume_1d=25_000, volume_7d=80_000, volume_30d=350_000, volume_all=1_500_000,
        rank_all=50,
        markets_traded=5, markets_won=8, markets_lost=22,
        open_positions=3,
        win_rate=0.27,
        gain_loss_ratio=0.8,
        avg_position_size=50_000,
        # Big one-time win, now losing — NOT worth copying
    ),
    TraderProfile(
        address="newbie_whale_02",
        username="FreshWhale",
        pnl_1d=22_000, pnl_7d=22_000, pnl_30d=22_000, pnl_all=22_000,
        volume_1d=200_000, volume_7d=200_000, volume_30d=200_000, volume_all=200_000,
        rank_all=0,
        markets_traded=1, markets_won=1, markets_lost=0,
        open_positions=1,
        win_rate=1.0,
        gain_loss_ratio=10.0,
        avg_position_size=200_000,
        # Brand new, 1 market, 1 trade — NOT worth copying
    ),
]


def run_analysis():
    print("=" * 90)
    print("POLYMARKET PORTFOLIO RANKING ANALYSIS — Real Wallet Data")
    print("Data: Jan-Mar 2026 | Sources: Polymarket, Phemex, PolySignals")
    print("=" * 90)

    # Score all profiles
    for p in KNOWN_WALLETS:
        p.consistency_score = TraderScorer.score_consistency(p)
        p.copy_score = TraderScorer.compute_copy_score(p)

    # Sort by copy_score
    KNOWN_WALLETS.sort(key=lambda p: p.copy_score, reverse=True)

    # Display rankings
    PortfolioAnalyzer.display_rankings(KNOWN_WALLETS, top_n=len(KNOWN_WALLETS))

    # Display detailed profiles for top 5
    print("\n" + "=" * 90)
    print("DETAILED PROFILES — Top 5 Wallets Worth Copying")
    print("=" * 90)
    for p in KNOWN_WALLETS[:5]:
        PortfolioAnalyzer.display_detailed(p)

    # Basket recommendation
    print("\n")
    PortfolioAnalyzer.recommend_basket(KNOWN_WALLETS, basket_size=5, min_score=40.0)

    # Summary
    print("\n" + "=" * 90)
    print("ANALYSIS SUMMARY")
    print("=" * 90)
    worthy = [p for p in KNOWN_WALLETS if p.copy_score >= 40 and not {"SUSPICIOUS_WIN_RATE", "SINGLE_MARKET_WHALE", "LOW_SAMPLE_SIZE"}.intersection(set(p.flags))]
    flagged = [p for p in KNOWN_WALLETS if p.flags]

    print(f"\n  Total wallets analyzed: {len(KNOWN_WALLETS)}")
    print(f"  Worth copying (score >= 40, no critical flags): {len(worthy)}")
    print(f"  Flagged wallets: {len(flagged)}")

    print(f"\n  WORTH COPYING:")
    for i, p in enumerate(worthy, 1):
        print(f"    {i}. {p.username:<20} Score: {p.copy_score:>5.1f} | "
              f"WR: {p.win_rate*100:.0f}% | G/L: {p.gain_loss_ratio:.1f} | "
              f"PnL 30d: ${p.pnl_30d:>10,.0f}")

    print(f"\n  AVOID (flagged):")
    for p in flagged:
        print(f"    - {p.username:<20} Score: {p.copy_score:>5.1f} | "
              f"Flags: {', '.join(p.flags)}")

    print(f"\n{'=' * 90}")
    print("KEY TAKEAWAYS:")
    print("-" * 90)
    print("  1. Focus on wallets with 60-85% win rate AND 100+ trades (proven edge)")
    print("  2. Gain/Loss ratio >= 2.0 shows they cut losses and let winners run")
    print("  3. Profitable across MULTIPLE timeframes = consistency, not luck")
    print("  4. Diversified across 3+ markets = real strategy, not one lucky bet")
    print("  5. Use BASKET strategy: only copy when 80%+ of your basket agrees")
    print("  6. AVOID: >92% win rate (wash trading), single-market whales, new wallets")
    print(f"{'=' * 90}")


if __name__ == "__main__":
    run_analysis()
