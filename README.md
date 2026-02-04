# CoreIndex Wallet

A robust, terminal-based Bitcoin wallet optimized for **Silent Payments (BIP-352)** and standard **SegWit/Taproot** operations. Built with Python and Textual for a modern CLI experience.

## Features

*   **Hybrid Operation:**
    *   **Hot Wallet:** Generate new keys (BIP-39 mnemonics) and sign transactions internally.
    *   **Watch-Only:** Import public keys (Spend) + private scan key for air-gapped setups.
*   **Privacy & Silent Payments:**
    *   Full support for **BIP-352 (Silent Payments)** receiving.
    *   Efficient scanning via `CoreIndex` backend (downloads light "tweaks" instead of full blocks).
    *   **Privacy-Preserving:** Verifies payments locally; minimal information leaked to server.
*   **Standard Bitcoin Support:**
    *   Full support for **SegWit (Native)** and **Taproot** addresses.
    *   Manage UTXOs, view balances, and send BTC.
*   **User Interface:**
    *   Rich Terminal UI (TUI) powered by **Textual**.
    *   Dashboard with real-time sync status, balance, and UTXO management.
    *   **QR Codes:** Display addresses and PSBTs as QR codes in the terminal.
*   **Advanced:**
    *   **PSBT Workflow:** Generate Unsigned PSBTs for hardware wallets or sign immediately if hot.
    *   **Resilience:** Local caching (`sqlite`), exponential backoff connection handling.

## Technical Stack
*   **Language:** Python 3.12+
*   **Manager:** `uv` (Fast Python package installer and resolver)
*   **UI Framework:** `Textual` (Modern TUI), `segno` (QR Codes)
*   **Bitcoin Core:** `embit` (PSBT/Script), `coincurve` (ECC), `mnemonic` (BIP-39)
*   **Data:** `sqlite3` for local caching.

## Usage

```bash
# Install dependencies and run
uv run wallet.py
```

## Roadmap

1.  **Sending to Silent Payments:**
    *   Implement sender-side ECDH logic to send TO `sp1...` addresses.
2.  **BIP-353 (DNS Payments):**
    *   Resolve `user@domain.com` to Silent Payment addresses via secure DNSSEC lookups.
3.  **Coin Selection:**
    *   Implement advanced coin selection algorithms (Branch & Bound) for fee optimization.
4.  **Hardware Wallet:**
    *   Direct HWI (USB) integration for Trezor/Coldcard/Ledger.