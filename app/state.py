import json
import os
import hashlib
import coincurve
from mnemonic import Mnemonic
from embit import script, networks, bip32

from .config import CONFIG_FILE
from .crypto import encode_sp_address

class WalletState:
    def __init__(self):
        self.mnemonic = ""
        self.scan_priv = b""
        self.spend_priv = b""
        self.scan_pub = b""
        self.spend_pub = b""
        self.segwit_root = None 
        self.network = "mainnet"
        self.watch_only = False
        self.scan_start_height = 0
        self.scan_start_date = ""
        self.display_unit = "BTC"

    @property
    def sp_address(self):
        hrp = "sp" if self.network == "mainnet" else "tsp"
        return encode_sp_address(hrp, self.scan_pub, self.spend_pub)

    def get_account_extended_pubkey(self, script_type="segwit"):
        if not self.segwit_root: return ""
        coin_type = 0 if self.network == "mainnet" else 1
        path = f"m/84h/{coin_type}h/0h" if script_type == "segwit" else f"m/86h/{coin_type}h/0h"
        
        try:
            child = self.segwit_root.derive(path)
            # Swap version bytes for Zpub (SegWit)
            if script_type == "segwit":
                if self.network == "mainnet": child.version = b'\x04\xb2\x47\x46' # zpub
                else: child.version = b'\x04\x5f\x1c\xf6' # vpub
            return child.to_public().to_base58()
        except: return ""

    @property
    def segwit_address(self):
        if not self.segwit_root: return ""
        coin_type = 0 if self.network == "mainnet" else 1
        path = f"m/84h/{coin_type}h/0h/0/0"
        child = self.segwit_root.derive(path)
        embit_net = "main" if self.network == "mainnet" else "test"
        return script.p2wpkh(child.key).address(networks.NETWORKS[embit_net])

    def get_addresses(self, limit=20):
        if not self.segwit_root: return []
        addrs = []
        coin_type = 0 if self.network == "mainnet" else 1
        embit_net = networks.NETWORKS["main" if self.network == "mainnet" else "test"]
        
        base_path_84 = f"m/84h/{coin_type}h/0h/0"
        for i in range(limit):
            child = self.segwit_root.derive(f"{base_path_84}/{i}")
            addr = script.p2wpkh(child.key).address(embit_net)
            addrs.append({"type": "SegWit", "path": f"{base_path_84}/{i}", "address": addr})
            
        base_path_86 = f"m/86h/{coin_type}h/0h/0"
        for i in range(limit):
            child = self.segwit_root.derive(f"{base_path_86}/{i}")
            addr = script.p2tr(child.key).address(embit_net)
            addrs.append({"type": "Taproot", "path": f"{base_path_86}/{i}", "address": addr})
        return addrs

    def load(self):
        if not os.path.exists(CONFIG_FILE): return False
        try:
            with open(CONFIG_FILE, "r") as f:
                data = json.load(f)
                self.network = data.get("network", "mainnet")
                self.watch_only = data.get("watch_only", False)
                self.scan_start_height = data.get("scan_start_height", 0)
                self.scan_start_date = data.get("scan_start_date", "")
                self.display_unit = data.get("display_unit", "BTC")
                
                if self.watch_only:
                    self.scan_pub = bytes.fromhex(data.get("scan_pub", ""))
                    self.spend_pub = bytes.fromhex(data.get("spend_pub", ""))
                    self.scan_priv = bytes.fromhex(data.get("scan_priv", ""))
                else:
                    self.mnemonic = data.get("mnemonic", "")
                    if self.mnemonic: self.derive_keys()
                return True
        except: return False

    def save(self):
        data = {
            "network": self.network,
            "watch_only": self.watch_only,
            "scan_start_height": self.scan_start_height,
            "scan_start_date": self.scan_start_date,
            "display_unit": self.display_unit
        }
        if self.watch_only:
            data["scan_pub"] = self.scan_pub.hex()
            data["spend_pub"] = self.spend_pub.hex()
            data["scan_priv"] = self.scan_priv.hex()
        else:
            data["mnemonic"] = self.mnemonic
        with open(CONFIG_FILE, "w") as f: json.dump(data, f, indent=4)

    def import_watch_only(self, scan_priv_hex, spend_pub_hex):
        self.watch_only = True
        self.scan_priv = bytes.fromhex(scan_priv_hex)
        self.scan_pub = coincurve.PublicKey.from_secret(self.scan_priv).format(compressed=True)
        self.spend_pub = bytes.fromhex(spend_pub_hex)
        self.save()

    def generate(self):
        mnemo = Mnemonic("english")
        self.mnemonic = mnemo.generate(strength=128)
        self.derive_keys()
        self.save()
        return self.mnemonic

    def derive_keys(self):
        mnemo = Mnemonic("english")
        seed = mnemo.to_seed(self.mnemonic)
        self.scan_priv = hashlib.sha256(seed + b'\x00').digest()
        self.spend_priv = hashlib.sha256(seed + b'\x01').digest()
        self.scan_pub = coincurve.PublicKey.from_secret(self.scan_priv).format(compressed=True)
        self.spend_pub = coincurve.PublicKey.from_secret(self.spend_priv).format(compressed=True)
        embit_net = "main" if self.network == "mainnet" else "test"
        net = networks.NETWORKS[embit_net]
        self.segwit_root = bip32.HDKey.from_seed(seed, version=net["xprv"])
