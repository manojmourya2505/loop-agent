"""Dummy data for tests and offline runs. It mirrors the app's."""


def _partner(id, name, initials, category, metres, percent):
    return {
        "id": id,
        "name": name,
        "initials": initials,
        "category": category,
        "distanceMetres": metres,
        "cashbackPercent": percent,
    }


def _item(id, partner, name, pence):
    return {"id": id, "partnerId": partner, "name": name, "pricePence": pence}


def _visit(id, title, pence, back, category):
    return {
        "id": id,
        "title": title,
        "amountPence": pence,
        "cashbackPence": back,
        "kind": "purchase",
        "category": category,
    }


SEED = {
    "partners": [
        _partner("daylight", "Daylight Coffee", "DC", "cafe", 120, 10),
        _partner("saffron", "Saffron Kitchen", "SK", "restaurant", 350, 8),
        _partner("maple", "Maple & Rye", "MR", "cafe", 800, 12),
        _partner("wok", "Wok Republic", "WR", "takeaway", 900, 7),
    ],
    "menu": [
        _item("lunch-box", "saffron", "Lunch box", 950),
        _item("paneer", "saffron", "Paneer butter masala", 1100),
        _item("chai", "saffron", "Masala chai", 280),
        _item("chow-mein", "wok", "Chicken chow mein", 990),
        _item("soup", "maple", "Soup and bread", 650),
    ],
    "wallet": {
        "balancePence": 2460,
        "cardFrozen": False,
        "suspiciousCharge": {"amountPence": 8900, "newDevice": True, "distanceMiles": 200},
    },
    "transactions": [
        _visit("s1", "Daylight Coffee", -420, 42, "Cafés"),
        _visit("s2", "Saffron Kitchen", -1850, 148, "Restaurants"),
        _visit("s4", "The Fox & Lantern", -2200, 132, "Pubs"),
    ],
}
