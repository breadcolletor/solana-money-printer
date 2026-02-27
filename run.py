"""
Basic Solana trading bot (template) using Jupiter for quotes/swaps.

⚠️ This is a minimal educational scaffold:
- It does NOT include robust risk controls, retries, nonce/ATA edge cases, MEV protection, or production-grade monitoring.
- Jupiter / Solana SDK interfaces can change—verify endpoints + SDK versions before using with real funds.

Requirements (typical):
  pip install solana solders aiohttp base58
"""

import os
import json
import time
import base64
import asyncio
from dataclasses import dataclass

import aiohttp
from solders.keypair import Keypair
from solders.transaction import VersionedTransaction
from solders.message import MessageV0
from solana.rpc.async_api import AsyncClient
from solana.rpc.types import TxOpts


# -------------------------
# Config
# -------------------------

RPC_URL = os.getenv("SOLANA_RPC_URL", "https://api.mainnet-beta.solana.com")

# Leave wallet as requested:
WALLET_PUBLIC_KEY = "9ZSzid9drGLZvtywLkuzi6XettBP7nyngSMoWokpJD4H"

# Private key: base58-encoded 64-byte secret key (or JSON array) supplied via env var
# Examples:
#   export SOLANA_PRIVATE_KEY_B58="..."
#   OR
#   export SOLANA_PRIVATE_KEY_JSON='[12,34,...]'
PRIVATE_KEY_B58 = os.getenv("SOLANA_PRIVATE_KEY_B58", "")
PRIVATE_KEY_JSON = os.getenv("SOLANA_PRIVATE_KEY_JSON", "")

JUPITER_BASE = "https://quote-api.jup.ag"

# Common mainnet mints (verify before use)
SOL_MINT = "So11111111111111111111111111111111111111112"

# USDC (mainnet) commonly:
USDC_MINT = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"


@dataclass
class BotConfig:
    input_mint: str = SOL_MINT
    output_mint: str = USDC_MINT

    # Trade sizing: amount in smallest units of input mint
    # For SOL, that's lamports (1 SOL = 1_000_000_000 lamports)
    amount_in: int = 50_000_000  # 0.05 SOL

    # Trigger: execute swap if quoted out amount >= this minimum
    min_out: int = 0  # set a real threshold for safety

    # Slippage in basis points (e.g., 50 = 0.50%)
    slippage_bps: int = 50

    # Poll interval seconds
    poll_s: float = 2.0

    # Dry run: if True, will not send transactions
    dry_run: bool = True

    # TX opts
    skip_preflight: bool = False
    max_retries: int = 3


# -------------------------
# Key handling
# -------------------------

def load_keypair() -> Keypair:
    if PRIVATE_KEY_JSON:
        arr = json.loads(PRIVATE_KEY_JSON)
        secret = bytes(arr)
        return Keypair.from_bytes(secret)
    if PRIVATE_KEY_B58:
        # base58 decode
        import base58
        secret = base58.b58decode(PRIVATE_KEY_B58)
        return Keypair.from_bytes(secret)

    raise RuntimeError(
        "Missing private key. Set SOLANA_PRIVATE_KEY_B58 or SOLANA_PRIVATE_KEY_JSON."
    )


# -------------------------
# Jupiter helpers
# -------------------------

async def jupiter_quote(session: aiohttp.ClientSession, cfg: BotConfig, user_pubkey: str) -> dict:
    """
    Get a swap quote from Jupiter.
    """
    params = {
        "inputMint": cfg.input_mint,
        "outputMint": cfg.output_mint,
        "amount": str(cfg.amount_in),
        "slippageBps": str(cfg.slippage_bps),
        # Some routes benefit from passing userPublicKey
        "userPublicKey": user_pubkey,
    }
    async with session.get(f"{JUPITER_BASE}/v6/quote", params=params, timeout=10) as r:
        r.raise_for_status()
        return await r.json()


async def jupiter_swap_tx(
    session: aiohttp.ClientSession,
    quote_response: dict,
    user_pubkey: str,
) -> dict:
    """
    Ask Jupiter to build a swap transaction for the provided quote.
    Returns JSON including a base64-encoded transaction.
    """
    payload = {
        "quoteResponse": quote_response,
        "userPublicKey": user_pubkey,
        # Optional flags:
        "wrapAndUnwrapSol": True,
        # "dynamicComputeUnitLimit": True,
        # "prioritizationFeeLamports": "auto",
    }
    async with session.post(f"{JUPITER_BASE}/v6/swap", json=payload, timeout=20) as r:
        r.raise_for_status()
        return await r.json()


# -------------------------
# Solana TX send
# -------------------------

async def sign_and_send_versioned_tx(
    rpc: AsyncClient,
    kp: Keypair,
    swap_tx_b64: str,
    cfg: BotConfig,
) -> str:
    """
    Decode Jupiter's base64 versioned tx, sign, and send.
    """
    raw = base64.b64decode(swap_tx_b64)
    vtx = VersionedTransaction.from_bytes(raw)

    # Sign the transaction with our keypair.
    # solders VersionedTransaction takes signatures separately:
    signed = VersionedTransaction(vtx.message, [kp.sign_message(bytes(vtx.message))])

    if cfg.dry_run:
        print("[DRY RUN] Would send transaction.")
        return "DRY_RUN_SIGNATURE"

    resp = await rpc.send_raw_transaction(
        bytes(signed),
        opts=TxOpts(
            skip_preflight=cfg.skip_preflight,
            max_retries=cfg.max_retries,
        ),
    )
    # solana-py returns dict-like response
    sig = resp.value if hasattr(resp, "value") else resp["result"]
    return str(sig)


# -------------------------
# Main loop
# -------------------------

async def run_bot(cfg: BotConfig):
    kp = load_keypair()
    user_pubkey = str(kp.pubkey())

    print("=== Basic Solana Bot ===")
    print(f"RPC: {RPC_URL}")
    print(f"Configured public wallet (requested): {WALLET_PUBLIC_KEY}")
    print(f"Actual signing pubkey (from private key): {user_pubkey}")
    print(f"Pair: {cfg.input_mint} -> {cfg.output_mint}")
    print(f"Amount in (base units): {cfg.amount_in}")
    print(f"Slippage (bps): {cfg.slippage_bps}")
    print(f"Dry run: {cfg.dry_run}")
    print("------------------------")

    async with AsyncClient(RPC_URL) as rpc, aiohttp.ClientSession() as session:
        while True:
            try:
                quote = await jupiter_quote(session, cfg, user_pubkey)

                # Jupiter v6 quote returns a "outAmount" (string) on best route
                out_amount = int(quote.get("outAmount", "0"))
                print(f"[QUOTE] outAmount={out_amount} (min_out={cfg.min_out})")

                if out_amount >= cfg.min_out and out_amount > 0:
                    print("[SIGNAL] Condition met. Building swap tx...")
                    swap = await jupiter_swap_tx(session, quote, user_pubkey)
                    swap_tx_b64 = swap.get("swapTransaction", "")
                    if not swap_tx_b64:
                        raise RuntimeError(f"No swapTransaction returned: {swap}")

                    sig = await sign_and_send_versioned_tx(rpc, kp, swap_tx_b64, cfg)
                    print(f"[SENT] signature={sig}")

                    # Optional: stop after one trade
                    # break

                await asyncio.sleep(cfg.poll_s)

            except aiohttp.ClientResponseError as e:
                print(f"[HTTP ERROR] {e.status}: {e.message}")
                await asyncio.sleep(max(cfg.poll_s, 2.0))
            except Exception as e:
                print(f"[ERROR] {type(e).__name__}: {e}")
                await asyncio.sleep(max(cfg.poll_s, 2.0))


if __name__ == "__main__":
    # Example: set a safer threshold before going live.
    # For SOL->USDC, you'll want min_out based on current prices and desired edge.
    config = BotConfig(
        input_mint=SOL_MINT,
        output_mint=USDC_MINT,
        amount_in=50_000_000,     # 0.05 SOL
        min_out=0,                # TODO: set!
        slippage_bps=50,
        poll_s=2.0,
        dry_run=True,             # start True
    )
    asyncio.run(run_bot(config))
