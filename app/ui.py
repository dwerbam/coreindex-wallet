import asyncio
import io
import hashlib
import coincurve
import segno
from typing import Optional

from textual.app import App, ComposeResult
from textual.containers import Container, Horizontal, Vertical, ScrollableContainer
from textual.widgets import Header, Footer, Button, Static, Label, Input, DataTable, TabbedContent, TabPane, Log, ProgressBar, Select
from textual.screen import Screen
from textual.binding import Binding

from embit import script

from .state import WalletState
from .storage import TweaksCache
from .network import NetworkClient
from .transaction import create_psbt, sign_transaction
from .config import CACHE_DB, DEFAULT_HOST, DEFAULT_PORT
from .scanner import scan_standard_utxos_logic

class WalletApp(App):
    CSS = """
    Screen {
        layout: vertical;
    }
    Header {
        dock: top;
    }
    Footer {
        dock: bottom;
    }
    TabbedContent {
        height: 1fr;
    }
    #overview_stats {
        layout: grid;
        grid-size: 2;
        grid-gutter: 2;
        padding: 2;
    }
    .stat-box {
        border: solid green;
        height: auto;
        padding: 1;
        text-align: center;
        margin-bottom: 1;
    }
    .scan-box {
        border: solid blue;
        height: auto;
        padding: 1;
        margin: 2;
    }
    .big-text {
        text-style: bold;
        color: cyan;
    }
    .addr-text {
        color: yellow;
        background: $surface;
        padding: 1;
        border: solid gray;
        width: 100%;
    }
    #send_form {
        padding: 2;
        layout: vertical;
    }
    Input {
        margin-bottom: 1;
    }
    Button {
        margin-top: 1;
        width: 100%;
    }
    #qr_container {
        border: solid blue;
        height: 20;
        margin-top: 1;
    }
    .qr-code {
        color: white;
        background: black;
        padding: 1;
    }
    DataTable {
        height: 1fr;
    }
    Select {
        margin-bottom: 1;
    }
    """

    BINDINGS = [
        ("q", "quit", "Quit"),
        ("s", "scan", "Sync"),
        Binding("c", "copy", "Copy", show=True),
    ]

    def __init__(self):
        super().__init__()
        self.wallet = WalletState()
        self.cache = TweaksCache(CACHE_DB)
        self.client = NetworkClient(log_cb=self.log_msg)
        self.is_connected = False

    def on_mount(self):
        # Initialize tables on mount
        self.query_one("#addr_table", DataTable).add_columns("Type", "Address", "Path")
        self.query_one("#utxo_table", DataTable).add_columns("TxID", "Vout", "BTC", "Height")
        self.query_one("#addr_table", DataTable).cursor_type = "cell"
        self.query_one("#utxo_table", DataTable).cursor_type = "cell"
        
        if not self.wallet.load():
            self.push_screen(SetupScreen(self))
        else:
            self.connect_network()

    def log_msg(self, msg):
        try:
            log_widget = self.query_one("#log_view", Log)
            # Ensure newline
            if not msg.endswith('\n'):
                msg += '\n'
            log_widget.write(msg)
        except: pass

    def connect_network(self):
        async def _conn():
            self.log_msg(f"Connecting to {DEFAULT_HOST}...")
            if await self.client.connect(DEFAULT_HOST, DEFAULT_PORT):
                self.is_connected = True
                self.log_msg(f"Connected. Tip: {self.client.chain_tip}")
                self.refresh_data()
            else:
                self.log_msg("Connection failed.")
        asyncio.create_task(_conn())

    def refresh_data(self):
        utxos = self.cache.get_utxos()
        balance = sum(u['value'] for u in utxos)
        
        try:
            self.query_one("#lbl_balance", Static).update(f"{balance/100_000_000:.8f} BTC")
            self.query_one("#lbl_utxo_count", Static).update(f"{len(utxos)} UTXOs")
            self.update_addresses_table()
            self.update_utxos_table(utxos)
            
            # Update Settings Displays
            self.query_one("#lbl_xpub_segwit", Static).update(self.wallet.get_account_extended_pubkey("segwit"))
            self.query_one("#lbl_xpub_taproot", Static).update(self.wallet.get_account_extended_pubkey("taproot"))
        except: pass

    def update_addresses_table(self):
        table = self.query_one("#addr_table", DataTable)
        if not table.columns:
            table.add_columns("Type", "Address", "Path")
        table.clear()
        
        # Add SP
        table.add_row("Silent Payment", self.wallet.sp_address, "Main")
        
        # Add SegWit
        std_addrs = self.wallet.get_addresses(limit=20)
        for a in std_addrs:
            table.add_row(a["type"], a["address"], a["path"])

    def update_utxos_table(self, utxos):
        table = self.query_one("#utxo_table", DataTable)
        if not table.columns:
            table.add_columns("TxID", "Vout", "BTC", "Height")
        table.clear()
        for u in utxos:
            table.add_row(f"{u['tx_hash'][:16]}...", str(u['vout']), f"{u['value']/100_000_000:.8f}", str(u['height']))

    def get_qr_text(self, data):
        try:
            qr = segno.make_qr(data)
            buff = io.StringIO()
            qr.terminal(out=buff, compact=True, border=1)
            return buff.getvalue()
        except Exception as e:
            return f"QR Error: {e}"

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with TabbedContent():
            with TabPane("Overview"):
                with Container(id="overview_stats"):
                    with Container(classes="stat-box"):
                        yield Label("Total Balance")
                        yield Static("0.00000000 BTC", id="lbl_balance", classes="big-text")
                    with Container(classes="stat-box"):
                        yield Label("Active UTXOs")
                        yield Static("0", id="lbl_utxo_count", classes="big-text")
                
                with Container(classes="scan-box"):
                    yield Label("Scanner Status:", id="lbl_status")
                    yield ProgressBar(id="scan_progress", total=100, show_eta=True)
                
                yield Log(id="log_view", classes="log_box")

            with TabPane("Send"):
                with Container(id="send_form"):
                    yield Input(placeholder="Recipient Address", id="inp_recipient")
                    
                    with Horizontal():
                        yield Input(placeholder="Amount", id="inp_amount", type="number", classes="column")
                        yield Select([("BTC", "BTC"), ("sats", "sats")], value=self.wallet.display_unit, id="sel_unit", allow_blank=False)
                    
                    yield Input(placeholder="Fee Rate (sat/vB)", id="inp_fee_rate", value="1", type="number")
                    
                    action_label = "Generate PSBT" if self.wallet.watch_only else "Sign & Send"
                    yield Button(action_label, variant="primary", id="btn_gen_psbt")
                    
                    yield ScrollableContainer(Static("", id="psbt_qr_view", classes="qr-code"), id="qr_container")
                    yield Input(placeholder="Signed Hex", id="inp_signed_hex")
                    yield Button("Broadcast", variant="warning", id="btn_broadcast")

            with TabPane("Receive"):
                with ScrollableContainer():
                    yield Label("Silent Payment (Private)", classes="big-text")
                    with Horizontal():
                        yield Static(self.get_qr_text(self.wallet.sp_address), classes="qr-code")
                        with Vertical():
                            yield Static(self.wallet.sp_address, classes="addr-text")
                            yield Label("Static address. Safe to reuse publicly.")
                    
                    yield Label("\nSegWit (Standard)", classes="big-text")
                    segwit_addr = self.wallet.segwit_address 
                    with Horizontal():
                        yield Static(self.get_qr_text(segwit_addr), classes="qr-code")
                        with Vertical():
                            yield Static(segwit_addr, classes="addr-text")
                            yield Label("Standard address (Index 0).")

            with TabPane("Addresses"):
                yield DataTable(id="addr_table")

            with TabPane("UTXOs"):
                yield DataTable(id="utxo_table")

            with TabPane("Settings"):
                with Container(classes="stat-box"):
                    yield Label("Scanner Config", classes="big-text")
                    yield Input(placeholder="Start Date (YYYY-MM-DD)", id="inp_start_date", value=self.wallet.scan_start_date)
                    yield Input(placeholder="Start Height (0 for full)", id="inp_start_height", type="integer", value=str(self.wallet.scan_start_height))
                    yield Button("Save & Rescan", id="btn_save_config")

                    yield Label("\nExtended Public Keys", classes="big-text")
                    yield Label("Account 0 SegWit (m/84'/0'/0'):")
                    yield Static("Loading...", id="lbl_xpub_segwit", classes="addr-text")
                    yield Label("Account 0 Taproot (m/86'/0'/0'):")
                    yield Static("Loading...", id="lbl_xpub_taproot", classes="addr-text")
                    
                    yield Label("\nDangerous Actions", classes="big-text")
                    yield Button("Wipe Cache & Rescan", variant="error", id="btn_wipe_cache")

        yield Footer()

    def on_tabbed_content_tab_activated(self, event):
        self.refresh_data()

    def action_copy(self):
        # Try to find focused datatable
        focused = self.query("DataTable:focus").first()
        if focused and focused.cursor_coordinate:
             cell = focused.get_cell_at(focused.cursor_coordinate)
             try:
                 self.app.copy_to_clipboard(str(cell))
                 self.notify("Copied to clipboard!")
             except:
                 self.log_msg(f"Copy: {cell}")
                 self.notify("Clipboard unavailable. Logged to console.")

    def on_button_pressed(self, event: Button.Pressed):
        if event.button.id == "btn_gen_psbt":
            self.action_generate_psbt()
        elif event.button.id == "btn_broadcast":
            self.action_broadcast()
        elif event.button.id == "btn_wipe_cache":
            self.action_wipe_cache()
        elif event.button.id == "btn_save_config":
            self.action_save_config()

    def action_save_config(self):
        date_str = self.query_one("#inp_start_date", Input).value
        height_str = self.query_one("#inp_start_height", Input).value
        unit_str = self.query_one("#sel_unit", Select).value
        
        self.wallet.scan_start_date = date_str
        self.wallet.display_unit = unit_str
        try:
            self.wallet.scan_start_height = int(height_str)
        except:
            self.wallet.scan_start_height = 0
            
        self.wallet.save()
        self.log_msg("Config saved. Restarting scan...")
        self.action_scan()

    def action_wipe_cache(self):
        self.cache.wipe()
        self.log_msg("Cache wiped. Rescanning...")
        self.action_scan()

    def action_generate_psbt(self):
        recip = self.query_one("#inp_recipient", Input).value
        amount_str = self.query_one("#inp_amount", Input).value
        unit = self.query_one("#sel_unit", Select).value
        fee_rate_str = self.query_one("#inp_fee_rate", Input).value
        
        try:
            amt_val = float(amount_str)
            if unit == "BTC":
                amt = int(amt_val * 100_000_000)
            else:
                amt = int(amt_val)
            fee_rate = float(fee_rate_str)
        except:
            self.log_msg("Invalid amount or fee rate")
            return

        utxos = self.cache.get_utxos()
        # Enrich with tweaks
        enriched_utxos = []
        for u in utxos:
            u_copy = u.copy()
            tweak = self.cache.get_tweak(u['tx_hash'])
            if tweak: u_copy['tweak'] = tweak
            enriched_utxos.append(u_copy)

        try:
            psbt_obj = create_psbt(self.wallet, enriched_utxos, recip, amt, fee_rate)
            
            if not self.wallet.watch_only:
                # Sign immediately
                tx = sign_transaction(self.wallet, psbt_obj, enriched_utxos)
                tx_hex = tx.serialize().hex()
                self.query_one("#inp_signed_hex", Input).value = tx_hex
                self.log_msg("Transaction Signed! Ready to Broadcast.")
            else:
                b64 = str(psbt_obj)
                self.query_one("#psbt_qr_view", Static).update(self.get_qr_text(b64))
                self.log_msg("PSBT Generated. Scan QR to sign.")
        except Exception as e:
            self.log_msg(f"Error: {e}")

    def action_broadcast(self):
        tx_hex = self.query_one("#inp_signed_hex", Input).value
        if not tx_hex: return
        async def _bcast():
            try:
                res = await self.client.request("blockchain.transaction.broadcast", [tx_hex])
                self.log_msg(f"Broadcast result: {res}")
            except Exception as e:
                self.log_msg(f"Broadcast error: {e}")
        asyncio.create_task(_bcast())

    def action_scan(self):
        if not self.is_connected: return
        self.log_msg("Starting Scan...")
        
        async def _scan():
            await scan_standard_utxos_logic(self.client, self.wallet, self.cache, self.log_msg)
            
            # Determine start height from config
            start_height = self.wallet.scan_start_height
            if self.wallet.scan_start_date:
                h = await self.client.find_height_by_date(self.wallet.scan_start_date)
                if h > 0: start_height = h
            
            end_height = self.client.chain_tip
            total_blocks = end_height - start_height
            batch_size = 200
            
            # Setup Progress UI
            def init_progress():
                pb = self.query_one("#scan_progress", ProgressBar)
                pb.total = total_blocks
                pb.progress = 0
                self.query_one("#lbl_status", Label).update(f"Scanning {total_blocks} blocks...")
            self.call_from_thread(init_progress)
            
            for batch_start in range(start_height, end_height + 1, batch_size):
                batch_end = min(batch_start + batch_size - 1, end_height)
                count = batch_end - batch_start + 1
                
                # Log batch
                self.log_msg(f"Requesting batch {batch_start}-{batch_end} ({count} blocks)")

                tweaks = await self.client.get_tweaks(batch_start, count)
                self.cache.save_tweaks(tweaks)
                self.cache.mark_blocks_scanned(list(range(batch_start, batch_end + 1)))
                
                potential = []
                for item in tweaks:
                    try:
                        input_sum_point = coincurve.PublicKey(bytes.fromhex(item['tweak']))
                        shared_secret_point = input_sum_point.multiply(self.wallet.scan_priv)
                        shared_secret = shared_secret_point.format(compressed=True)
                        t_k = hashlib.sha256(shared_secret + b'\x00\x00\x00\x00').digest()
                        G = coincurve.PublicKey.from_secret(b'\x01').multiply(int.from_bytes(t_k, 'big'))
                        B = coincurve.PublicKey(self.wallet.spend_pub)
                        P = B.combine_keys([B, G])
                        expected_script = "5120" + P.format(compressed=True)[1:].hex()
                        potential.append({"tx_hash": item['tx_hash'], "height": item['height'], "script": expected_script})
                    except: pass
                
                if potential:
                    for i in range(0, len(potential), 10):
                        chunk = potential[i:i+10]
                        async def check_tx(pt):
                            try:
                                tx = await self.client.request("blockchain.transaction.get", [pt['tx_hash'], True], timeout=10)
                                if not tx or 'result' not in tx: return None
                                for idx, vout in enumerate(tx['result']['vout']):
                                    if vout['scriptPubKey']['hex'] == pt['script']:
                                        return (pt['height'], pt['tx_hash'], idx, vout['value'], pt['script'])
                                return None
                            except: return None
                        results = await asyncio.gather(*[check_tx(pt) for pt in chunk])
                        for res in results:
                            if res:
                                self.cache.save_utxo(res[1], res[2], int(res[3] * 1e8), res[4], res[0])
                                self.log_msg(f"Found SP Payment: {res[3]} BTC")
                
                # Update UI
                def update_ui(prog):
                    self.query_one("#scan_progress", ProgressBar).progress = prog
                    self.query_one("#lbl_status", Label).update(f"Scanning block {batch_end}/{end_height}...")
                    self.refresh_data()
                self.call_from_thread(update_ui, batch_end - start_height)
                
            self.log_msg("Scan Complete.")
            self.call_from_thread(lambda: self.query_one("#lbl_status", Label).update("Synced."))
            
        asyncio.create_task(_scan())

class SetupScreen(Screen):
    def __init__(self, app_ref):
        super().__init__()
        self.app_ref = app_ref

    def compose(self) -> ComposeResult:
        yield Container(
            Label("Welcome to CoreIndex Wallet", classes="big-text"),
            Button("Generate New Wallet", id="btn_new"),
            Label("-- OR --"),
            Input(placeholder="Scan Private Key (Hex)", id="inp_scan_priv", password=True),
            Input(placeholder="Spend Public Key (Hex)", id="inp_spend_pub"),
            Button("Import Watch-Only", id="btn_import"),
            classes="stat-box"
        )

    def on_button_pressed(self, event: Button.Pressed):
        if event.button.id == "btn_new":
            mnemo = self.app_ref.wallet.generate()
            self.app_ref.log_msg(f"Generated Mnemonic: {mnemo}")
            self.app_ref.pop_screen()
            self.app_ref.connect_network()
        elif event.button.id == "btn_import":
            scan = self.query_one("#inp_scan_priv", Input).value
            spend = self.query_one("#inp_spend_pub", Input).value
            try:
                self.app_ref.wallet.import_watch_only(scan, spend)
                self.app_ref.pop_screen()
                self.app_ref.connect_network()
            except Exception as e:
                self.app_ref.log_msg(f"Import Error: {e}")
