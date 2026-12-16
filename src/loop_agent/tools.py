"""What the agent can do. Every price and total comes from the store, never from
the model, and each result carries a ready made sentence that is safe to show."""

import time

from .money import cashback, pounds
from .store import Store

MEAL_CATEGORIES = {"restaurant", "takeaway"}
MAX_QUANTITY = 10
FREEZE_THRESHOLD = 70


def search_deals(store: Store, max_price_pounds: float | None = None) -> dict:
    limit = None if max_price_pounds is None else round(max_price_pounds * 100)
    partners = {p["id"]: p for p in store.partners() if p["category"] in MEAL_CATEGORIES}
    matches = [
        (partners[m["partnerId"]], m)
        for m in store.menu()
        if m["partnerId"] in partners and (limit is None or m["pricePence"] <= limit)
    ]
    if not matches:
        return {"found": False, "say": "I found no meal within that budget."}
    partner, item = max(matches, key=lambda x: (x[0]["cashbackPercent"], x[1]["pricePence"]))
    rate = f"{partner['cashbackPercent']}%"
    return {
        "found": True,
        "item_id": item["id"],
        "item": item["name"],
        "partner": partner["name"],
        "price": pounds(item["pricePence"]),
        "cashback_rate": rate,
        "say": f"{partner['name']}: {item['name']} is {pounds(item['pricePence'])} with {rate} back.",
        "card": {
            "type": "deal",
            "partnerId": partner["id"],
            "title": f"{partner['name']} · {item['name']}",
            "initials": partner["initials"],
            "detail": f"{partner['distanceMetres']} m · {pounds(item['pricePence'])}",
            "cashback": rate,
        },
    }


def resolve_order(store: Store, item_id: str, quantity: int = 1) -> dict | None:
    """The order as the store prices it, or None if it is not a valid order."""
    if not isinstance(quantity, int) or not 1 <= quantity <= MAX_QUANTITY:
        return None
    item = next((m for m in store.menu() if m["id"] == item_id), None)
    if item is None:
        return None
    partner = next((p for p in store.partners() if p["id"] == item["partnerId"]), None)
    if partner is None:
        return None
    total = item["pricePence"] * quantity
    back = cashback(total, partner["cashbackPercent"])
    return {
        "item_id": item_id,
        "quantity": quantity,
        "partner": partner["name"],
        "category": partner["category"],
        "total_pence": total,
        "cashback_pence": back,
        "summary": f"Order {quantity} × {item['name']} from {partner['name']} for {pounds(total)} "
        f"with Pay by Bank? You’ll earn {pounds(back)}.",
    }


_CATEGORY_LABELS = {
    "cafe": "Cafés",
    "restaurant": "Restaurants",
    "pub": "Pubs",
    "takeaway": "Takeaway",
}


def place_order(store: Store, order: dict, order_id: str) -> dict:
    """Call only after the user approved [order]."""
    name = order["partner"]
    words = [w for w in name.split() if w[0].isalpha()][:2]
    balance = store.record_order(
        {
            "id": order_id,
            "title": name,
            "initials": "".join(w[0].upper() for w in words),
            "detail": "Pay by Bank",
            "amountPence": -order["total_pence"],
            "cashbackPence": order["cashback_pence"],
            "at": int(time.time() * 1000),
            "kind": "purchase",
            "category": _CATEGORY_LABELS.get(order["category"]),
        }
    )
    return {
        "paid": pounds(order["total_pence"]),
        "cashback": pounds(order["cashback_pence"]),
        "balance": pounds(balance),
        "say": f"Done. Paid {pounds(order['total_pence'])}, +{pounds(order['cashback_pence'])} "
        f"cashback. Your balance is {pounds(balance)}.",
    }


def wallet_summary(store: Store) -> dict:
    purchases = [t for t in store.transactions() if t["kind"] == "purchase"]
    earned = sum(t["cashbackPence"] for t in purchases)
    by_category: dict[str, int] = {}
    for t in purchases:
        key = t.get("category") or "Other"
        by_category[key] = by_category.get(key, 0) + t["cashbackPence"]
    best = max(by_category.items(), key=lambda x: x[1], default=None)
    balance = store.wallet()["balancePence"]
    say = (
        f"You’ve earned {pounds(earned)} across {len(purchases)} recent visits, "
        f"and your balance is {pounds(balance)}."
    )
    if best:
        say += f" {best[0]} is your best category with {pounds(best[1])} back."
    return {"earned": pounds(earned), "visits": len(purchases), "balance": pounds(balance), "say": say}


def risk_score(charge: dict) -> int:
    return (
        (50 if charge["newDevice"] else 0)
        + (30 if charge["distanceMiles"] > 100 else 0)
        + (20 if charge["amountPence"] > 5000 else 0)
    )


def check_card_charge(store: Store) -> dict:
    """Freezing is protective and reversible, so it needs no approval."""
    charge = store.wallet().get("suspiciousCharge")
    if not charge or risk_score(charge) < FREEZE_THRESHOLD:
        return {"flagged": False, "say": "I found nothing unusual on your card."}
    store.freeze_card()
    text = (
        f"This {pounds(charge['amountPence'])} card payment came from a device you haven’t used "
        f"before, {charge['distanceMiles']} miles away. I’ve frozen your virtual card. Was it you?"
    )
    return {"flagged": True, "say": text, "card": {"type": "alert", "text": text}}
