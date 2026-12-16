"""Where the agent reads and writes data: memory for tests, Firestore for real."""

import copy
import time
from typing import Any, Protocol

import httpx


class Store(Protocol):
    def partners(self) -> list[dict]: ...
    def menu(self) -> list[dict]: ...
    def wallet(self) -> dict: ...
    def transactions(self) -> list[dict]: ...
    def record_order(self, transaction: dict) -> int:
        """Saves a payment once and returns the new balance. Cashback is added."""
        ...
    def freeze_card(self) -> None: ...


class MemoryStore:
    def __init__(self, data: dict):
        self.data = copy.deepcopy(data)

    def partners(self):
        return self.data["partners"]

    def menu(self):
        return self.data["menu"]

    def wallet(self):
        return self.data["wallet"]

    def transactions(self):
        return self.data["transactions"]

    def record_order(self, transaction):
        if all(t["id"] != transaction["id"] for t in self.transactions()):
            self.transactions().append(transaction)
            self.wallet()["balancePence"] += transaction["cashbackPence"]
        return self.wallet()["balancePence"]

    def freeze_card(self):
        self.wallet()["cardFrozen"] = True


def _decode(value: dict) -> Any:
    kind, raw = next(iter(value.items()))
    if kind == "integerValue":
        return int(raw)
    if kind == "mapValue":
        return {k: _decode(v) for k, v in raw.get("fields", {}).items()}
    if kind == "arrayValue":
        return [_decode(v) for v in raw.get("values", [])]
    return None if kind == "nullValue" else raw


def _encode(value: Any) -> dict:
    if value is None:
        return {"nullValue": None}
    if isinstance(value, bool):
        return {"booleanValue": value}
    if isinstance(value, int):
        return {"integerValue": str(value)}
    if isinstance(value, float):
        return {"doubleValue": value}
    return {"stringValue": value}


class FirestoreStore:
    """Uses Firestore's REST interface. It needs no key while the database is in
    test mode. Closed rules would need a service account here."""

    def __init__(self, project: str, user: str = "demo", client: httpx.Client | None = None):
        self.name = f"projects/{project}/databases/(default)/documents"
        self.url = f"https://firestore.googleapis.com/v1/{self.name}"
        self.user = f"users/{user}"
        self.http = client or httpx.Client(timeout=15)

    def _get(self, path: str, **params) -> dict:
        response = self.http.get(f"{self.url}/{path}", params=params)
        response.raise_for_status()
        return response.json()

    def _list(self, collection: str) -> list[dict]:
        page = self._get(collection, pageSize=300)
        return [_decode({"mapValue": d}) for d in page.get("documents", [])]

    def partners(self):
        return self._list("partners")

    def menu(self):
        return self._list("menu")

    def wallet(self):
        return _decode({"mapValue": self._get(self.user)})

    def transactions(self):
        return self._list(f"{self.user}/transactions")

    def _commit(self, writes: list[dict]) -> httpx.Response:
        return self.http.post(f"{self.url}:commit", json={"writes": writes})

    def _update_wallet(self, fields: dict, updated: str | None = None) -> dict:
        write = {
            "update": {
                "name": f"{self.name}/{self.user}",
                "fields": {k: _encode(v) for k, v in fields.items()},
            },
            "updateMask": {"fieldPaths": list(fields)},
        }
        if updated:  # refuse if someone else changed the wallet meanwhile
            write["currentDocument"] = {"updateTime": updated}
        return write

    def record_order(self, transaction):
        path = f"{self.user}/transactions/{transaction['id']}"
        for attempt in range(3):
            document = self._get(self.user)
            balance = _decode({"mapValue": document})["balancePence"]
            if self.http.get(f"{self.url}/{path}").status_code == 200:
                return balance  # already saved: never pay twice
            balance += transaction["cashbackPence"]
            response = self._commit(
                [
                    self._update_wallet({"balancePence": balance}, document["updateTime"]),
                    {
                        "update": {
                            "name": f"{self.name}/{path}",
                            "fields": {k: _encode(v) for k, v in transaction.items()},
                        },
                        "currentDocument": {"exists": False},
                    },
                ]
            )
            if response.is_success:
                return balance
            time.sleep(0.2 * (attempt + 1))
        response.raise_for_status()
        raise RuntimeError("Could not save the order.")

    def freeze_card(self):
        self._commit([self._update_wallet({"cardFrozen": True})]).raise_for_status()
