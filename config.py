"""
config.py

- Keeps secrets OUT of git (use env vars / a local config.py you .gitignore).
- Mirrors the fields used in bot.py.

Usage:
  1) Copy this file to config.py (and add config.py to .gitignore)
  2) Import BOT_CONFIG from config in your bot.py

Example in bot.py:
  from config import BOT_CONFIG as cfg
"""

from dataclasses import dataclass

# Leave wallet as requested
WALLET_PUBLIC_KEY = "9ZSzid9drGLZvtywLkuzi6XettBP7nyngSMoWokpJD4H"

# Defaults (override via env vars in bot.py if you want)
RPC_URL = "https://api.mainnet-beta.solana.com"
JUPITER_BASE = "https://quote-api.jup.ag"

# Common mints (verify before live usage)
SOL_MINT = "So11111111111111111111111111111111111111112"
USDC_MINT = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"


@dataclass
class BotConfig:
    # Pair
    input_mint: str = SOL_MINT
    output_mint: str = USDC_MINT

    # Trade sizing (base units)
    # SOL: lamports (1 SOL = 1_000_000_000)
    amount_in: int = 50_000_000  # 0.05 SOL

    # Execute only if quote outAmount >= min_out (base units of output mint)
    min_out: int = 0  # TODO: set a real threshold before going live

    # Slippage in basis points
    slippage_bps: int = 50  # 0.50%

    # Loop interval
    poll_s: float = 2.0

    # Safety switch
    dry_run: bool = True

    # TX sending
    skip_preflight: bool = False
    max_retries: int = 3


# One place to import from
BOT_CONFIG = BotConfig()
