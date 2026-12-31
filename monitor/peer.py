"""Local attributed mailbox. Messages are never terminal input or grants."""
import argparse
import json
import os
import re
import sys
import time
import uuid

from insights import clean
from storage import lock, read, save

FILE = "peer.json"


def identity(value):
    if not re.fullmatch(r"block:[a-f0-9-]{36}",value) or value != "block:"+str(uuid.UUID(value[6:])):
        raise ValueError("Use the full Rex block ID")
    return value


def message(text):
    if text == "-":
        text = sys.stdin.readline(2002).rstrip("\n")
    if not text.strip() or len(text)>1000 or clean(text,1000)!=text:
        raise ValueError("Use one printable line without sensitive data (up to 1000 characters)")
    return text


def held(rows):
    items = ["Peer requests · text only · no permissions"]
    for row in rows:
        if row["state"] == "held":
            items += ["",row["id"]+" · "+("Waiting for you" if row["blocking"] else "Can continue"),
                      "From "+row["sender"],"To "+row["recipient"],"Question · "+row["question"],
                      "Escalation · "+row["reason"],"bridge_blood peer resolve "+row["id"]]
    if len(items)==1:
        items.append("No questions held for you")
    return "\n".join(items)


def ask(rows, actor, a):
    sender = identity(actor)
    recipient = identity(a.recipient)
    if sender == recipient:
        raise ValueError("Choose another pane")
    item = dict(sender=sender, recipient=recipient, id=uuid.uuid4().hex[:16], question=a.text,
                blocking=not a.can_continue, state="open", created=int(time.time()))
    if len(rows) >= 500:
        old = next((r for r in rows if r["state"] == "answered"), None)
        if not old:
            raise ValueError("Mailbox full")
        rows.remove(old)
    rows.append(item)
    return item


def request(rows, request_id):
    item = next((r for r in rows if r["id"] == request_id), None)
    if not item:
        raise ValueError("Unknown request")
    return item


def respond(rows, actor, a):
    item = request(rows, a.id)
    if item["state"] != "open" or item["recipient"] != identity(actor):
        raise ValueError("Only the current recipient can respond to an open request")
    if a.action == "hold":
        item.update(state="held", reason=a.text, heldAt=int(time.time()))
    else:
        item.update(state="answered", answer=a.text, answeredBy=actor, answeredAt=int(time.time()))
    return item


def resolve(request_id):
    with lock("peer.lock"):
        snapshot = request(read(FILE, []), request_id)
        if snapshot["state"] != "held" or not sys.stdin.isatty() or not sys.stdout.isatty():
            raise ValueError("Resolve an escalated request in an interactive terminal")
    print(held([snapshot]))
    answer = message(input("Operator answer > "))
    if input("Record this answer? [y/N] ") != "y":
        return
    with lock("peer.lock"):
        rows = read(FILE, [])
        item = request(rows, request_id)
        if snapshot != item:
            raise ValueError("Request changed")
        item.update(state="answered", answer=answer, answeredBy="operator", answeredAt=int(time.time()))
        save(FILE, rows)
    print("Answer recorded for peer list")


def main(argv):

    parser = argparse.ArgumentParser(prog="bridge_blood peer")
    cmds = parser.add_subparsers(dest="action",required=True)
    ask_cmd = cmds.add_parser("ask")
    ask_cmd.add_argument("recipient")
    ask_cmd.add_argument("text")
    ask_cmd.add_argument("--can-continue",action="store_true")
    for name in ("answer","hold"):
        cmd = cmds.add_parser(name)
        cmd.add_argument("id")
        cmd.add_argument("text")
    cmds.add_parser("resolve").add_argument("id")
    cmds.add_parser("list")
    cmds.add_parser("held")
    a = parser.parse_args(argv)
    if a.action == "resolve":
        return resolve(a.id)
    actor = os.getenv("REX_BLOCK", "")
    if a.action in ("ask", "answer", "hold"):
        a.text = message(a.text)
    with lock("peer.lock"):
        rows = read(FILE, [])
        if a.action == "held":
            result = dict(text=held(rows))
        elif a.action == "list":
            result = [r for r in rows if not actor or actor in (r["sender"], r["recipient"])]
        else:
            result = ask(rows, actor, a) if a.action == "ask" else respond(rows, actor, a)
            save(FILE, rows)
    print(json.dumps(result))
