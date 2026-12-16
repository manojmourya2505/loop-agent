"""Chat with the agent in the terminal:  uv run python -m loop_agent.cli"""

import uuid

from . import config


def show(items: list[dict]) -> str | None:
    """Prints the reply and returns the id of an order waiting for approval."""
    for item in items:
        if item["type"] == "reply":
            print(f"Loop: {item['text']}")
        elif item["type"] == "tool":
            print(f"  · {item['text']}")
        elif item["type"] == "deal":
            print(f"  [{item['title']} — {item['detail']} — {item['cashback']} back]")
        elif item["type"] == "alert":
            print(f"  ! {item['text']}")
        elif item["type"] == "approval":
            print(f"  NEEDS YOUR OK: {item['summary']}")
            return item["id"]
    return None


def main() -> None:
    agent, session = config.agent(), str(uuid.uuid4())
    print(f"Loop AI ({config.MODEL}). Ctrl-C to quit.")
    while True:
        try:
            text = input("\nYou: ").strip()
            if not text:
                continue
            approval = show(agent.send(session, text))
            if approval:
                yes = input("Confirm and pay? [y/N] ").strip().lower() == "y"
                show(agent.decide(session, approval, yes))
        except (KeyboardInterrupt, EOFError):
            return


if __name__ == "__main__":
    main()
