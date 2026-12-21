"""Minimal TradeLocker REST client.

Safety: DEMO only by default. The live host is refused unless allow_live=True is passed
explicitly. Credentials are read from environment variables only (never from source):
TL_EMAIL, TL_PASSWORD, TL_SERVER, optional TL_ACCOUNT_ID.
"""
import os, time, requests

DEMO = "https://demo.tradelocker.com/backend-api"
LIVE = "https://live.tradelocker.com/backend-api"


class TradeLocker:
    def __init__(self, env="demo", allow_live=False, account_id=None):
        if env == "live" and not allow_live:
            raise PermissionError("Live trading host refused: pass allow_live=True deliberately.")
        self.base = LIVE if env == "live" else DEMO
        self.env = env
        self.s = requests.Session()
        self.account_id = account_id or os.environ.get("TL_ACCOUNT_ID")
        self.acc_num = None
        self._instr = None
        self._login()

    # -- auth ---------------------------------------------------------------
    def _login(self):
        r = self.s.post(f"{self.base}/auth/jwt/token", timeout=30, json={
            "email": os.environ["TL_EMAIL"], "password": os.environ["TL_PASSWORD"],
            "server": os.environ["TL_SERVER"]})
        r.raise_for_status()
        t = r.json()
        self.refresh_token = t["refreshToken"]
        self.s.headers.update({"Authorization": f"Bearer {t['accessToken']}", "accept": "application/json"})
        accs = self.s.get(f"{self.base}/auth/jwt/all-accounts", timeout=30).json()["accounts"]
        acc = next((a for a in accs if str(a["id"]) == str(self.account_id)), accs[0])
        self.account_id, self.acc_num = str(acc["id"]), str(acc["accNum"])
        self.s.headers["accNum"] = self.acc_num

    def _req(self, method, path, **kw):
        for attempt in range(5):
            r = self.s.request(method, f"{self.base}{path}", timeout=60, **kw)
            if r.status_code == 401:
                self._login(); continue
            if r.status_code == 429 or r.status_code >= 500:
                time.sleep(1.5 * (attempt + 1)); continue
            return r
        return r

    # -- market data --------------------------------------------------------
    def instruments(self):
        if self._instr is None:
            j = self._req("GET", f"/trade/accounts/{self.account_id}/instruments").json()
            self._instr = {i["name"]: i for i in j["d"]["instruments"]}
        return self._instr

    def forex_names(self):
        return sorted(n for n, i in self.instruments().items() if i.get("type") == "FOREX")

    def _ids(self, name):
        i = self.instruments()[name]
        route = next(r["id"] for r in i["routes"] if r["type"] == "INFO")
        trade_route = next(r["id"] for r in i["routes"] if r["type"] == "TRADE")
        return i["tradableInstrumentId"], route, trade_route

    def history(self, name, resolution, start_ms, end_ms):
        iid, route, _ = self._ids(name)
        r = self._req("GET", "/trade/history", params={
            "tradableInstrumentId": iid, "routeId": route, "resolution": resolution,
            "from": start_ms, "to": end_ms})
        j = r.json()
        if j.get("s") == "error":
            raise RuntimeError(j.get("errmsg"))
        return j.get("d", {}).get("barDetails", [])

    def quote(self, name):
        iid, route, _ = self._ids(name)
        r = self._req("GET", "/trade/quotes", params={"tradableInstrumentId": iid, "routeId": route})
        return r.json().get("d", {})

    # -- account ------------------------------------------------------------
    def account_state(self):
        j = self._req("GET", f"/trade/accounts/{self.account_id}/state").json()
        return j.get("d", j)

    def positions(self):
        j = self._req("GET", f"/trade/accounts/{self.account_id}/positions").json()
        return j.get("d", {}).get("positions", [])

    def orders_history(self):
        j = self._req("GET", f"/trade/accounts/{self.account_id}/ordersHistory").json()
        return j.get("d", {}).get("ordersHistory", [])

    # -- execution (callers must gate this; see trader.py) ------------------
    def place_market(self, name, side, qty, sl=None, tp=None):
        iid, _, route = self._ids(name)
        body = {"tradableInstrumentId": iid, "routeId": route, "type": "market",
                "side": side, "qty": qty, "validity": "IOC"}
        if sl is not None: body["stopLoss"] = sl; body["stopLossType"] = "absolute"
        if tp is not None: body["takeProfit"] = tp; body["takeProfitType"] = "absolute"
        return self._req("POST", f"/trade/accounts/{self.account_id}/orders", json=body).json()

    def close_position(self, position_id):
        return self._req("DELETE", f"/trade/positions/{position_id}", json={"qty": 0}).json()      # qty 0 = close the whole position
