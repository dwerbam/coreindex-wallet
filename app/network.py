import asyncio
import json
import secrets
import time
import datetime

class NetworkClient:
    def __init__(self, log_cb=None):
        self.reader = None
        self.writer = None
        self.chain_tip = 0
        self.host = ""
        self.port = 0
        self.log_cb = log_cb

    def log(self, msg):
        if self.log_cb: self.log_cb(msg)

    async def connect(self, host: str, port: int):
        self.host = host
        self.port = port
        try:
            self.reader, self.writer = await asyncio.open_connection(host, port, limit=2*1024*1024*1024)
            await self._request_with_retry("server.banner")
            await self._request_with_retry("server.version", ["WalletPOC", "1.0"])
            try:
                res = await self._request_with_retry("blockchain.headers.subscribe", initial_timeout=60)
                if res and 'result' in res: self.chain_tip = res['result'].get('height', 0)
            except Exception as e:
                self.log(f"Warning: Could not fetch chain tip: {e}")
                self.chain_tip = 0
            return True
        except Exception as e:
            self.log(f"Connection failed: {e}")
            return False

    async def reconnect(self):
        await self.close()
        await self.connect(self.host, self.port)

    async def _request_with_retry(self, method, params=None, max_retries=3, initial_timeout=10):
        timeout = initial_timeout
        for attempt in range(max_retries):
            try:
                return await self.request(method, params, timeout=timeout)
            except Exception as e:
                self.log(f"Request {method} failed (Attempt {attempt+1}): {e}")
                timeout *= 2
                await asyncio.sleep(1)
                if "Connection closed" in str(e) or "Broken pipe" in str(e):
                    await self.reconnect()
        raise ConnectionError(f"Failed to execute {method}")

    async def request(self, method, params=None, timeout=30):
        if not self.writer: return None
        if params is None: params = []
        req_id = secrets.randbits(16)
        req = {"jsonrpc": "2.0", "method": method, "params": params, "id": req_id}
        payload = (json.dumps(req) + '\n').encode('utf-8')
        
        self.writer.write(payload)
        await self.writer.drain()
        data = await asyncio.wait_for(self.reader.readline(), timeout=timeout)
        if not data: raise ConnectionError("Connection closed")
        response = json.loads(data)
        if response.get('id') == req_id: return response
        return None

    async def get_tweaks(self, start: int, count: int):
        try:
            res = await self._request_with_retry("blockchain.silentscanning.get_tweaks", [start, count])
            if res and 'result' in res: return res['result']
        except: pass
        return []

    async def find_height_by_date(self, target_date_str: str) -> int:
        try:
            target_ts = time.mktime(datetime.datetime.strptime(target_date_str, "%Y-%m-%d").timetuple())
        except ValueError:
            return -1
        low = 0
        high = self.chain_tip
        closest_height = 0
        while low <= high:
            mid = (low + high) // 2
            try:
                res = await self._request_with_retry("blockchain.block.header", [mid], max_retries=2)
                if not res or 'result' not in res: break
            except: break
            header_hex = res['result']
            if isinstance(header_hex, str) and len(header_hex) >= 160:
                ts_hex = header_hex[136:144]
                block_ts = int.from_bytes(bytes.fromhex(ts_hex), 'little')
            elif isinstance(header_hex, dict):
                block_ts = header_hex.get('time', 0)
            else:
                block_ts = 0
            if block_ts < target_ts:
                closest_height = mid
                low = mid + 1
            else:
                high = mid - 1
        return closest_height

    async def close(self):
        if self.writer:
            self.writer.close()
            await self.writer.wait_closed()
