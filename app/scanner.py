from embit import script
from .crypto import get_scripthash

async def scan_standard_utxos_logic(client, wallet, cache, logger):
    logger("Scanning standard addresses...")
    paths = [(f"m/84h/{0 if wallet.network == 'mainnet' else 1}h/0h/0", "SegWit"), (f"m/86h/{0 if wallet.network == 'mainnet' else 1}h/0h/0", "Taproot")]
    for base_path, name in paths:
        for i in range(20):
            child = wallet.segwit_root.derive(f"{base_path}/{i}")
            spk_hex = (script.p2wpkh(child.key) if name == "SegWit" else script.p2tr(child.key)).data.hex()
            try:
                res = await client.request("blockchain.scripthash.listunspent", [get_scripthash(spk_hex)], timeout=5)
                if res and 'result' in res:
                    for u in res['result']:
                        cache.save_utxo(u['tx_hash'], u['tx_pos'], u['value'], spk_hex, u['height'])
                        logger(f"Found {u['value']} sats on {name} #{i}")
            except: pass
