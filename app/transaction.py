import hashlib
import coincurve
from embit import psbt, script, transaction
from embit.ec import PrivateKey
from .crypto import bech32_decode, convertbits

def create_psbt(wallet_state, utxos, recipient, amount, fee_rate=1):
    selected = []
    total_in = 0
    input_privkeys = []
    curve_n = coincurve.PublicKey.from_secret(b'\x01').curve.n
    
    for u in utxos:
        selected.append(u)
        total_in += u['value']
        if u['script_pubkey'] == wallet_state.segwit_address: 
             path = f"m/84h/{0 if wallet_state.network == 'mainnet' else 1}h/0h/0/0"
             child = wallet_state.segwit_root.derive(path) 
             input_privkeys.append(child.key.private_key)
        else:
             # SP input - requires tweak
             tweak_hex = u.get('tweak')
             if tweak_hex:
                 tweak = int.from_bytes(bytes.fromhex(tweak_hex), 'big')
                 priv_int = (int.from_bytes(wallet_state.spend_priv, 'big') + tweak) % curve_n
                 input_privkeys.append(priv_int.to_bytes(32, 'big'))
             else:
                 input_privkeys.append(wallet_state.spend_priv)

        if total_in >= amount: break
    
    if total_in < amount: raise ValueError("Insufficient funds")

    vin = []
    psbt_in = []
    for u in selected:
        vin.append(transaction.TxIn(bytes.fromhex(u['tx_hash']), u['vout']))
        spk = bytes.fromhex(u['script_pubkey'])
        # For Taproot/SP inputs, we need to set the witness_utxo
        # embit PSBT handles this.
        psbt_in.append(psbt.Input(witness_utxo=transaction.TxOut(u['value'], script.Script(spk))))

    vout = []
    if recipient.startswith("sp1") or recipient.startswith("tsp1"):
        hrp, data = bech32_decode(recipient)
        if not data or data[0] != 0: raise ValueError("Invalid SP address")
        payload = convertbits(data[1:], 5, 8, False)
        scan_pub_recipient = bytes(payload[:33])
        spend_pub_recipient = bytes(payload[33:])
        
        a_sum = sum(int.from_bytes(k, 'big') for k in input_privkeys) % curve_n
        S_point = coincurve.PublicKey(scan_pub_recipient).multiply(a_sum)
        S = S_point.format(compressed=True)
        t_k = hashlib.sha256(S + b'\x00\x00\x00\x00').digest()
        G = coincurve.PublicKey.from_secret(b'\x01').multiply(int.from_bytes(t_k, 'big'))
        B_spend = coincurve.PublicKey(spend_pub_recipient)
        P = B_spend.combine_keys([B_spend, G])
        P_x = P.format(compressed=True)[1:]
        sp_script = script.Script(b'\x51\x20' + P_x)
        vout.append(transaction.TxOut(amount, sp_script))
    else:
        scr = script.address_to_scriptpubkey(recipient)
        vout.append(transaction.TxOut(amount, scr))

    size = len(vin) * 68 + len(vout) * 31 + 10 + 31
    fee = int(size * fee_rate)
    change = total_in - amount - fee
    
    if change > 546:
        change_scr = script.address_to_scriptpubkey(wallet_state.segwit_address)
        vout.append(transaction.TxOut(change, change_scr))

    tx = transaction.Transaction(vin=vin, vout=vout)
    p = psbt.PSBT(tx)
    p.inputs = psbt_in
    return p

def sign_transaction(wallet_state, psbt_obj, utxos):
    # Mapping for quick lookup
    utxo_map = {(u['tx_hash'], u['vout']): u for u in utxos}
    curve_n = coincurve.PublicKey.from_secret(b'\x01').curve.n
    segwit_spk = bytes.fromhex(script.address_to_scriptpubkey(wallet_state.segwit_address).data.hex())

    for i, inp in enumerate(psbt_obj.inputs):
        # Identify UTXO
        txid = psbt_obj.tx.vin[i].txid.hex()
        vout = psbt_obj.tx.vin[i].vout
        u = utxo_map.get((txid, vout))
        if not u: continue

        spk = inp.witness_utxo.script_pubkey.data
        
        if spk == segwit_spk:
            # SegWit V0 (p2wpkh)
            path = f"m/84h/{0 if wallet_state.network == 'mainnet' else 1}h/0h/0/0"
            child = wallet_state.segwit_root.derive(path)
            # Embit sign
            sig = child.key.sign(psbt_obj.sighash(i, script.Script(spk), u['value']))
            inp.partial_sigs[child.key.pubkey] = sig + b'\x01' # SIGHASH_ALL
            # Finalize
            psbt_obj.tx.vin[i].witness = transaction.Witness([sig + b'\x01', child.key.sec()])
        else:
            # Assume Silent Payment (Taproot Key Path)
            tweak_hex = u.get('tweak')
            if tweak_hex:
                 tweak = int.from_bytes(bytes.fromhex(tweak_hex), 'big')
                 priv_int = (int.from_bytes(wallet_state.spend_priv, 'big') + tweak) % curve_n
                 priv = PrivateKey(priv_int.to_bytes(32, 'big'))
                 
                 # Taproot sign
                 # sighash_schnorr
                 h = psbt_obj.sighash_taproot(i, [inp.witness_utxo], sighash=transaction.SIGHASH_DEFAULT)
                 sig = priv.schnorr_sign(h).serialize()
                 inp.taproot_key_signature = sig
                 psbt_obj.tx.vin[i].witness = transaction.Witness([sig])

    return psbt_obj.tx
