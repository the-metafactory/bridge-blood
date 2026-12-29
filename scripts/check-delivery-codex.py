"""Exercise Codex queue persistence with a temporary synthetic rollout, without starting a turn."""
import datetime
import json
import os
from pathlib import Path
import select
import shutil
import subprocess
import tempfile
import time
import uuid


def seed(home: Path) -> tuple[str, str]:
    thread, turn = str(uuid.uuid4()), str(uuid.uuid4())
    now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
    stamp = now.isoformat().replace("+00:00", "Z")
    folder = home / "sessions" / now.strftime("%Y/%m/%d")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"rollout-{now:%Y-%m-%dT%H-%M-%S}-{thread}.jsonl"
    question = "Q1: Continue?"
    events = [
        ("session_meta", dict(id=thread, timestamp=stamp, cwd=str(home.parent),
                              originator="codex_cli_rs", cli_version="0.180.0", source="cli", model_provider="openai")),
        ("event_msg", dict(type="task_started", turn_id=turn, started_at=int(now.timestamp()))),
        ("event_msg", dict(type="user_message", message="Test question", images=[], local_images=[], text_elements=[])),
        ("event_msg", dict(type="agent_message", message=question, phase="final_answer")),
        ("event_msg", dict(type="task_complete", turn_id=turn, last_agent_message=question,
                           completed_at=int(now.timestamp()))),
    ]
    with path.open("x") as stream:
        for kind, payload in events:
            print(json.dumps(dict(timestamp=stamp, type=kind, payload=payload)), file=stream)
    return thread, turn


def exercise(home, thread, add):
    env = dict(HOME=str(home.parent), CODEX_HOME=str(home), PATH=os.environ["PATH"])
    with subprocess.Popen([shutil.which("codex"), "app-server", "--stdio"], cwd=home.parent,
                          env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0) as proc:
        buf = b""

        def rpc(n, method, **params):
            nonlocal buf
            msg = dict(method=method, params=params)
            if n:
                msg["id"] = n
            proc.stdin.write(json.dumps(msg).encode()+b"\n")
            end = time.monotonic()+10
            while n:
                if b"\n" not in buf:
                    assert select.select([proc.stdout], [], [], max(0, end-time.monotonic()))[0], method
                    chunk = os.read(proc.stdout.fileno(), 65536)
                    assert chunk, method
                    buf += chunk
                    continue
                line, buf = buf.split(b"\n",1)
                result = json.loads(line)
                if result.get("id") == n:
                    assert "result" in result, (method, result)
                    return result["result"]

        try:
            rpc(1,"initialize",clientInfo=dict(name="bridge_fixture",version="1"),capabilities=dict(experimentalApi=True))
            rpc(0,"initialized")
            meta = rpc(2,"thread/read",threadId=thread,includeTurns=False)["thread"]
            assert meta["id"] == thread and Path(meta["cwd"]) == home.parent
            turns = rpc(3,"thread/turns/list",threadId=thread,limit=1,itemsView="full")
            latest = turns["data"][0]
            assert latest["status"] == "completed"
            assert latest["items"][-1]["text"] == "Q1: Continue?"
            queued = rpc(4,"thread/queue/list",threadId=thread)
            if add:
                assert queued["data"] == []
                result = rpc(5,"thread/queue/add",threadId=thread,clientUserMessageId=str(uuid.uuid4()),
                             input=[dict(type="text",text="Synthetic reply",text_elements=[])])
                assert result["queuedSubmission"]["input"][0]["text"] == "Synthetic reply"
                return result
            return queued
        finally:
            proc.stdin.close()
            try:
                proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                proc.kill()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="bridge-queue-") as tmp:
        root = Path(tmp).resolve()/".codex"
        thread, turn = seed(root)
        response = exercise(root, thread, True)
        listing = exercise(root, thread, False)
        assert listing["data"] == [response["queuedSubmission"]]
        print("PASS · Codex submission persisted across app-server processes")
