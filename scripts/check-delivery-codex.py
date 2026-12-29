"""Exercise Codex queue persistence with a temporary synthetic rollout, optionally resuming against localhost."""
from contextlib import contextmanager
import http.server
import threading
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


def seed(home: Path, provider="openai") -> tuple[str, str]:
    thread, turn = str(uuid.uuid4()), str(uuid.uuid4())
    now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
    stamp = now.isoformat().replace("+00:00", "Z")
    folder = home / "sessions" / now.strftime("%Y/%m/%d")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"rollout-{now:%Y-%m-%dT%H-%M-%S}-{thread}.jsonl"
    question = "Q1: Continue?"
    events = [
        ("session_meta", dict(id=thread, timestamp=stamp, cwd=str(home.parent),
                              originator="codex_cli_rs", cli_version="0.180.0", source="cli", model_provider=provider)),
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


class Stub(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        n = int(self.headers.get("content-length", "0"))
        self.rfile.read(n)
        self.server.posts += 1
        self.send_response(200)
        self.send_header("Content-Type","text/event-stream")
        self.end_headers()
        msg = dict(id="msg_fixture", type="message", role="assistant", phase="final_answer",
                   content=[dict(type="output_text", text="Acknowledged")])
        events = [
            dict(type="response.created", response=dict(id="resp_1")),
            dict(type="response.output_item.done", item=msg),
            dict(type="response.completed", response=dict(id="resp_1", status="completed", output=[msg])),
        ]
        for event in events:
            self.wfile.write(("data: " + json.dumps(event) + "\n\n").encode())

    def log_message(self, *args):
        pass


@contextmanager
def local_responder(home):
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Stub) as server:
        server.posts = 0
        (home/"config.toml").write_text(f'''model_provider = "fixture"
model = "gpt-5"
[model_providers.fixture]
name = "fixture"
base_url = "http://127.0.0.1:{server.server_port}/v1"
wire_api = "responses"
request_max_retries = 0
stream_max_retries = 0
''')
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            yield server
        finally:
            server.shutdown()


def resume_fixture(rpc, thread, queued):
    expected = queued["data"][0]["clientUserMessageId"]
    rpc(5, "thread/resume", threadId=thread, approvalPolicy="never", sandbox="read-only",
        modelProvider="fixture", model="gpt-5")
    for n in range(6, 56):
        time.sleep(.1)
        turns = rpc(n, "thread/turns/list", threadId=thread, limit=8, itemsView="full")["data"]
        if len(turns) > 1 and turns[0]["status"] == "completed":
            assert any(item["type"] == "userMessage" and item.get("clientId") == expected
                       for item in turns[0]["items"])
            return
    raise AssertionError("Local fixture turn did not complete")


def exercise(home, thread, add, *, consume=False):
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
            if consume:
                assert 'base_url = "http://127.0.0.1:' in (home/"config.toml").read_text()
                resume_fixture(rpc, thread, queued)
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
