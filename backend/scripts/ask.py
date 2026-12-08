"""Ask the assistant from the terminal and print the streamed events.

Run:  .venv/bin/python scripts/ask.py "מה ההבדל בין פקודת Market לפקודת Limit בבלינק?"
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agent import run_chat  # noqa: E402


def main() -> None:
    question = " ".join(sys.argv[1:]) or "מה ההבדל בין פקודת Market לפקודת Limit בבלינק?"
    print(f"Q: {question}\n")
    for event in run_chat([{"role": "user", "content": question}]):
        kind = event["type"]
        if kind == "text":
            print(event["delta"], end="", flush=True)
        elif kind == "replace":
            print(f"\n\n[guard replaced the answer]\n{event['text']}")
        elif kind == "status":
            print(f"[{event['text']}]", flush=True)
        elif kind == "market":
            d = event["data"]
            print(f"[chart: {d['symbol']} {d['period']} {len(d['points'])} points, {d['data_mode']}]", flush=True)
        elif kind == "sources":
            print("\n\nSources:")
            for s in event["items"]:
                print(f"  - {s['url']}")
        elif kind == "level":
            print(f"[level → {event['level']}: {event['reason']}]")
        elif kind == "meta":
            meta = {k: v for k, v in event.items() if k != "type"}
            print(f"\n[meta] {meta}")
        elif kind == "error":
            print(f"\n[error] {event['message']}")


if __name__ == "__main__":
    main()
