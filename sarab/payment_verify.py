"""Read-only payment receipt verification (approved 2026-12-27).

Checks a public Solana transaction against the receive address
Mohammed already configured (env SARAB_RECEIVE_ADDRESS — this
module publishes no new address and holds no keys). Read-only RPC
only: it cannot move funds, sign, or issue keys. Key issuance stays
after Mohammed confirms, until he approves full automation.

Transport is injectable for tests; the default posts JSON-RPC to a
public endpoint. Amounts are compared in the token's smallest unit
via pre/post token balances for the receive address.
"""
import json
import os
import urllib.request

RPC_URL = os.environ.get("SOLANA_RPC_URL",
                         "https://api.mainnet-beta.solana.com")
USDC_MINT = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
USDT_MINT = "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB"


def _rpc(method, params, transport=None):
    payload = {"jsonrpc": "2.0", "id": 1, "method": method,
               "params": params}
    if transport is not None:
        return transport(payload)
    req = urllib.request.Request(
        RPC_URL, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode())


def verify_receipt(tx_signature, expected_usd, receive_address=None,
                   mint=USDC_MINT, transport=None):
    """Return {ok, received_usd, reason}. Never guesses: unknown
    address / missing tx / wrong mint = ok False with the reason."""
    receive_address = receive_address or os.environ.get(
        "SARAB_RECEIVE_ADDRESS", "")
    if not receive_address:
        return {"ok": False, "received_usd": None,
                "reason": "no receive address configured "
                          "(Mohammed step: publish/configure it)"}
    if not tx_signature:
        return {"ok": False, "received_usd": None,
                "reason": "no tx signature"}
    try:
        out = _rpc("getTransaction",
                   [tx_signature, {"encoding": "jsonParsed",
                                   "maxSupportedTransactionVersion": 0}],
                   transport)
    except Exception as exc:
        return {"ok": False, "received_usd": None,
                "reason": f"rpc error {type(exc).__name__}"}
    result = (out or {}).get("result")
    if not result:
        return {"ok": False, "received_usd": None,
                "reason": "transaction not found / unconfirmed"}
    meta = result.get("meta") or {}
    if meta.get("err"):
        return {"ok": False, "received_usd": None,
                "reason": "transaction failed on-chain"}
    received = 0.0
    pre = {(b.get("owner"), b.get("mint")):
           float((b.get("uiTokenAmount") or {}).get("uiAmount") or 0)
           for b in meta.get("preTokenBalances") or []}
    for b in meta.get("postTokenBalances") or []:
        if b.get("owner") == receive_address and b.get("mint") == mint:
            post = float((b.get("uiTokenAmount") or {}).get(
                "uiAmount") or 0)
            received = post - pre.get((receive_address, mint), 0.0)
    ok = received + 1e-9 >= float(expected_usd)
    return {"ok": ok, "received_usd": received,
            "reason": "confirmed" if ok else
            f"received {received} < expected {expected_usd}"}
