"""The agent: a LangGraph loop of model and tools, with a human approval gate in
front of anything that spends money."""

import json
import operator
import re
import uuid
from typing import Annotated, Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.types import Command, interrupt
from typing_extensions import TypedDict

from . import tools
from .store import Store

PROMPT = """You are Loop AI, the assistant inside a UK cashback app. You talk to Manoj.

Rules:
- Use a tool for any fact about deals, money or the card. Never guess a number.
- Only repeat amounts exactly as a tool returned them.
- When asked for a food or lunch deal: call search_deals, then call place_order with the
  item_id it returned and quantity 1. The app shows a Confirm button before anything is paid,
  so do not ask for permission in words first.
- If asked only to look or compare, do not call place_order.
- You only help with deals, orders, cashback, the wallet and card safety. Say so politely
  for anything else.
- Reply in one or two short sentences."""


@tool
def search_deals(max_price_pounds: float | None = None) -> str:
    """Find the best cashback meal from restaurants and takeaways, optionally under a budget."""
    return ""


@tool
def place_order(item_id: str, quantity: int = 1) -> str:
    """Order a menu item returned by search_deals. The user must confirm before money moves."""
    return ""


@tool
def get_wallet_summary() -> str:
    """Cashback earned, number of visits, balance and best category."""
    return ""


@tool
def check_card_charge() -> str:
    """Check the latest unusual card payment and freeze the card if it is risky."""
    return ""


# The model sees these signatures only. The graph runs the real functions.
SCHEMAS = [search_deals, place_order, get_wallet_summary, check_card_charge]


# Small models sometimes announce an action instead of calling the tool for it.
PROMISE = re.compile(
    r"\b(i(’|')ll|i will|i(’|')m going to|let(’|')?s|let me|searching|confirming|placing|checking)\b",
    re.IGNORECASE,
)
NUDGE = (
    "You announced an action but called no tool, so nothing happened. Call the tool now. "
    "For food or a deal that is search_deals, then place_order with its item_id."
)


class State(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
    items: Annotated[list[dict], operator.add]


def _amounts(text: str) -> set[str]:
    return {f"{float(a):.2f}" for a in re.findall(r"£\s?(\d+(?:\.\d{1,2})?)", text)}


def grounded(reply: str, messages: list[AnyMessage]) -> bool:
    """True if every amount in the reply was said by a tool or by the user."""
    known = "\n".join(str(m.content) for m in messages if isinstance(m, ToolMessage | HumanMessage))
    return _amounts(reply) <= _amounts(known)


def _unanswered(messages: list[AnyMessage]) -> list[dict]:
    done = {m.tool_call_id for m in messages if isinstance(m, ToolMessage)}
    for message in reversed(messages):
        if isinstance(message, AIMessage):
            return [c for c in message.tool_calls if c["id"] not in done]
    return []


def _after_tool(state: "State") -> str:
    if _unanswered(state["messages"]):
        return "tool"
    # A settled order has already been answered, so the model is not asked again.
    return END if isinstance(state["messages"][-1], AIMessage) else "model"


def _trace(name: str, args: dict) -> dict:
    shown = ", ".join(f"{k}={v}" for k, v in args.items() if v is not None)
    return {"type": "tool", "text": f"{name}({shown})"}


class LoopAgent:
    def __init__(self, model: BaseChatModel, store: Store):
        self.model = model.bind_tools(SCHEMAS)
        self.store = store
        graph = StateGraph(State)
        graph.add_node("model", self._call_model)
        graph.add_node("tool", self._run_tool)
        graph.add_edge(START, "model")
        graph.add_conditional_edges(
            "model", lambda s: "tool" if _unanswered(s["messages"]) else END
        )
        graph.add_conditional_edges("tool", _after_tool)
        self.graph = graph.compile(checkpointer=InMemorySaver())

    def _call_model(self, state: State) -> dict:
        conversation = [SystemMessage(PROMPT), *state["messages"]]
        answer = self.model.invoke(conversation)
        if not answer.tool_calls and PROMISE.search(str(answer.content)):
            # One retry, so a stubborn model cannot loop.
            answer = self.model.invoke([*conversation, answer, HumanMessage(NUDGE)])
        if answer.tool_calls:
            return {"messages": [answer], "items": []}
        text = str(answer.content).strip()
        if not text or not grounded(text, state["messages"]):
            # Replace invented figures with the last thing a tool actually said.
            last = next(
                (m for m in reversed(state["messages"]) if isinstance(m, ToolMessage)), None
            )
            said = json.loads(last.content).get("say") if last else None
            text = said or "I can help with deals, orders, your cashback and card safety."
        return {"messages": [AIMessage(text, id=answer.id)], "items": [{"type": "reply", "text": text}]}

    def _run_tool(self, state: State) -> dict:
        # One call per step, so a pause for approval never repeats earlier work.
        call = _unanswered(state["messages"])[0]
        name, args = call["name"], call["args"]
        items = [_trace(name, args)]
        try:
            if name == "search_deals":
                result = tools.search_deals(self.store, _number(args.get("max_price_pounds")))
            elif name == "get_wallet_summary":
                result = tools.wallet_summary(self.store)
            elif name == "check_card_charge":
                result = tools.check_card_charge(self.store)
            elif name == "place_order":
                result = self._order(args)
                items = []  # the approval card already told the user
            else:
                result = {"say": "I can’t do that."}
        except (ValueError, TypeError):
            result = {"error": "Invalid arguments.", "say": "I couldn’t do that. Try rewording it."}
        card = result.pop("card", None)
        if card:
            items.append(card)
        settled = result.pop("settled", False)
        message = ToolMessage(json.dumps(result, ensure_ascii=False), tool_call_id=call["id"])
        if settled:
            items.append({"type": "reply", "text": result["say"]})
            return {"messages": [message, AIMessage(result["say"])], "items": items}
        if card and card["type"] == "alert":  # the alert is the answer
            return {"messages": [message, AIMessage(result["say"])], "items": items}
        return {"messages": [message], "items": items}

    def _order(self, args: dict) -> dict:
        order = tools.resolve_order(
            self.store, str(args.get("item_id")), int(args.get("quantity") or 1)
        )
        if order is None:
            return {"error": "No such item.", "say": "I couldn’t find that item."}
        answer = interrupt({"summary": order["summary"], "total_pence": order["total_pence"]})
        if not answer.get("approved"):
            return {"settled": True, "say": "No problem, I haven’t ordered anything."}
        if answer.get("total_pence") != order["total_pence"]:
            return {"settled": True, "say": "The price changed, so I didn’t order."}
        return {"settled": True, **tools.place_order(self.store, order, f"ai-{answer['id']}")}

    # --- What the server and command line call ---

    def _config(self, session: str) -> dict:
        return {"configurable": {"thread_id": session}, "recursion_limit": 16}

    def pending(self, session: str) -> dict | None:
        interrupts = self.graph.get_state(self._config(session)).interrupts
        if not interrupts:
            return None
        return {"id": interrupts[0].id, **interrupts[0].value}

    def _run(self, session: str, payload: Any) -> list[dict]:
        config = self._config(session)
        before = len(self.graph.get_state(config).values.get("items", []))
        self.graph.invoke(payload, config)
        items = self.graph.get_state(config).values["items"][before:]
        waiting = self.pending(session)
        if waiting:
            items.append({"type": "approval", "id": waiting["id"], "summary": waiting["summary"]})
        return items

    def send(self, session: str, text: str) -> list[dict]:
        waiting = self.pending(session)
        if waiting:  # a new message abandons the unconfirmed order
            self.decide(session, waiting["id"], False)
        message = HumanMessage(text, id=str(uuid.uuid4()))
        return self._run(session, {"messages": [message], "items": []})

    def decide(self, session: str, approval_id: str, approved: bool) -> list[dict]:
        waiting = self.pending(session)
        if not waiting or waiting["id"] != approval_id:
            raise KeyError("There is nothing waiting for that approval.")
        return self._run(
            session,
            Command(
                resume={"approved": approved, "total_pence": waiting["total_pence"], "id": approval_id}
            ),
        )


def _number(value: Any) -> float | None:
    """Small models sometimes send numbers as text, or the word null."""
    if value in (None, "", "null", "None"):
        return None
    return float(str(value).lstrip("£"))
