import os

import httpx
import pytest
from fastapi.testclient import TestClient

from fakes import ScriptedModel, calls, says
from loop_agent import api, tools
from loop_agent.graph import LoopAgent
from loop_agent.money import cashback, pounds
from loop_agent.seed import SEED
from loop_agent.store import FirestoreStore, MemoryStore

SESSION = "session-1"


def agent(*script):
    store = MemoryStore(SEED)
    return LoopAgent(ScriptedModel(responses=list(script)), store), store


def order_script():
    return (
        calls("search_deals", max_price_pounds="10"),
        calls("place_order", item_id="lunch-box", quantity=1),
        says("All done."),
    )


def test_money_matches_the_app():
    assert pounds(-420) == "-£4.20"
    assert cashback(950, 8) == 76
    assert cashback(5, 10) == 1


def test_nothing_is_paid_before_approval():
    loop, store = agent(*order_script())
    items = loop.send(SESSION, "lunch under £10")

    assert [i["type"] for i in items] == ["tool", "deal", "approval"]
    assert "£9.50" in items[-1]["summary"] and "£0.76" in items[-1]["summary"]
    assert len(store.transactions()) == 3


def test_approval_pays_exactly_once():
    loop, store = agent(*order_script())
    approval = loop.send(SESSION, "lunch under £10")[-1]["id"]

    items = loop.decide(SESSION, approval, True)

    assert [i["type"] for i in items] == ["reply"]
    assert "Paid £9.50" in items[0]["text"]
    assert store.wallet()["balancePence"] == 2536
    assert len(store.transactions()) == 4
    with pytest.raises(KeyError):
        loop.decide(SESSION, approval, True)


def test_cancel_and_new_message_both_leave_money_alone():
    loop, store = agent(*order_script())
    approval = loop.send(SESSION, "lunch under £10")[-1]["id"]
    assert [i["type"] for i in loop.decide(SESSION, approval, False)] == ["reply"]

    loop2, store2 = agent(*order_script(), says("Sure."))
    loop2.send(SESSION, "lunch under £10")
    loop2.send(SESSION, "never mind")

    assert len(store.transactions()) == len(store2.transactions()) == 3


def test_model_cannot_set_the_price_or_order_nonsense():
    store = MemoryStore(SEED)
    assert tools.resolve_order(store, "lunch-box", 2)["total_pence"] == 1900
    for bad in [("caviar", 1), ("lunch-box", 0), ("lunch-box", 11)]:
        assert tools.resolve_order(store, *bad) is None


def test_invented_amounts_are_replaced():
    loop, _ = agent(calls("get_wallet_summary"), says("You have £999.99!"))
    reply = loop.send(SESSION, "balance?")[-1]["text"]
    assert "£999.99" not in reply and "£24.60" in reply


def test_an_announced_but_missing_action_is_retried():
    loop, store = agent(says("Confirming your order now."), *order_script())
    items = loop.send(SESSION, "lunch please")
    assert items[-1]["type"] == "approval"
    assert len(store.transactions()) == 3


def test_risky_charge_freezes_the_card():
    loop, store = agent(calls("check_card_charge"), says("Was it you?"))
    items = loop.send(SESSION, "is this charge legit?")
    assert [i["type"] for i in items] == ["tool", "alert"]
    assert store.wallet()["cardFrozen"]


def test_api_needs_the_token():
    loop, _ = agent(says("Hello."))
    api.app.dependency_overrides[api.get_agent] = lambda: loop
    client = TestClient(api.app)
    body = {"session": "abcdefgh", "message": "hi"}
    os.environ["LOOP_TOKEN"] = "secret"

    assert client.post("/chat", json=body).status_code == 401
    ok = client.post("/chat", json=body, headers={"x-loop-token": "secret"})
    assert ok.json()["items"] == [{"type": "reply", "text": "Hello."}]
    wrong = {"session": "abcdefgh", "approval_id": "x", "approved": True}
    assert client.post("/decide", json=wrong, headers={"x-loop-token": "secret"}).status_code == 409


def test_firestore_saves_wallet_and_payment_together():
    sent = []

    def handler(request):
        if request.method == "POST":
            sent.append(request.content.decode())
            return httpx.Response(200, json={})
        if "transactions" in request.url.path:
            return httpx.Response(404)
        fields = {"balancePence": {"integerValue": "2460"}}
        return httpx.Response(200, json={"fields": fields, "updateTime": "2026-01-01T00:00:00Z"})

    store = FirestoreStore("p", client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert store.record_order({"id": "ai-1", "cashbackPence": 76}) == 2536
    assert len(sent) == 1 and "updateTime" in sent[0] and '"exists":false' in sent[0].replace(" ", "")
