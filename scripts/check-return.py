"""Run the real Rex action dispatcher on a disposable server with two inert Bridge stand-ins."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
PROBE = """
local a,b,w=rex.args.home,rex.args.alt,rex.session_id
local c=assert(rex.call("session.attach",{session_id=a}))
assert(rex.call("session.attach",{session_id=b}))
local function invoke(sid, origin, action, args)
  return rex.call("client.action",{session_id=sid,origin=origin,action=action or "bridge_return",args=args})
end
local before,cold=invoke(w,"key")
local armed=assert(invoke(a,"palette"))
local first=assert(invoke(w,"key"))
local reg={session_id=b,block_id=rex.args.block,window_id=rex.args.window,client_id=c.client_id}
local saved=assert(invoke(b,"api","bridge_remember",reg))
reg.window_id=rex.args.wrong
local denied=assert(invoke(b,"api","bridge_remember",reg))
local second=assert(invoke(w,"palette"))
local bad,err=invoke(w,"api")
return {cold=cold,armed=armed,first=first,second=second,saved=saved,denied=denied,bad=err}
"""


def exercise(tmp):
    config = tmp / "init.lua"
    config.write_text('rex.bind("shift+enter","pane.send_key",{key="ctrl+j"})\nrequire("bridge_return")\n')
    shutil.copyfile(ROOT / "rex/bridge_return.lua", tmp / "bridge_return.lua")
    env = dict(PATH=os.environ["PATH"], HOME=str(tmp), XDG_CONFIG_HOME=str(tmp), SHELL="/bin/sh")
    fake = tmp / "bridge_blood"
    subprocess.run(["cc", "-x", "c", "-o", fake, "-"], check=True, text=True,
                   input="#include <unistd.h>\nint main(void){sleep(30);}")
    sock = tmp / "test.sock"
    endpoint = "unix://" + str(sock)
    server = subprocess.Popen(["rex", "server", "run", "--listen", endpoint, "--state-dir", tmp,
                               "--restore=false", "--config", config], env=env, stdout=subprocess.DEVNULL,
                              stderr=subprocess.PIPE)

    def run(*args):
        result = subprocess.run(["rex", "--autostart=false", "-S", endpoint, *args], env=env,
                                text=True, capture_output=True, timeout=5, check=True)
        return json.loads(result.stdout)

    try:
        for _ in range(150):
            if sock.is_socket() or server.poll() is not None:
                break
            time.sleep(.02)
        assert sock.is_socket()
        keys = run("keymap", "--json")["bindings"]
        assert any(k["action"] == "bridge_return" and k["keys"] == ["shift+cmd+b"] for k in keys)
        assert any(k["action"] == "pane.send_key" and k["keys"] == ["shift+enter"] for k in keys)
        homes = [run("new", label, "--json", "--shell=none", "--", fake) for label in ("A", "B")]
        work = run("new", "Work", "--json", "--shell=none", "--", "/bin/sleep", "30")
        a, b = homes
        win = b["initial_windows"][0]
        # Use an inert, attached listener as the other endpoint of Bridge's actual CLI call.
        listener = subprocess.Popen(["rex", "--autostart=false", "-S", endpoint, "events", "-s",
                                     b["session_id"]], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(50):
                attached = run("client", "ls", "--json")["clients"]
                ids = [c["client_id"] for c in attached if b["session_id"] in c.get("session_ids", [])]
                if len(ids) == 1:
                    break
                time.sleep(.02)
            assert len(ids) == 1
            registered = run("do", "-s", b["session_id"], "-b", win["block_ids"][0], "bridge_remember",
                             "client_id="+ids[0], "session_id="+b["session_id"], "window_id="+win["window_id"],
                             "block_id="+win["block_ids"][0], "--json")
            assert registered == {"ok": True}
        finally:
            listener.terminate()
            listener.wait(timeout=5)
        # Each rex do connects as a fresh client. The next client must always start cold.
        for _ in range(2):
            result = run("do", "-s", work["session_id"], "-e", PROBE, "--json",
                         "home="+a["session_id"], "alt="+b["session_id"], "block="+win["block_ids"][0],
                         "window="+win["window_id"], "wrong="+a["initial_windows"][0]["window_id"])
            assert "Open the intended Bridge" in result["cold"] and result["bad"]
            assert result["armed"]["result"]["remembered"] and not result["armed"]["client_actions"]
            assert result["saved"]["result"]["ok"] and not result["denied"]["result"]["ok"]
            for step, home in zip(("first", "second"), homes):
                assert result[step]["client_actions"] == [dict(action="session.select", args={
                    "session_id": home["session_id"], "window_id": home["initial_windows"][0]["window_id"]})]
    finally:
        server.terminate()
        server.wait(timeout=5)


with tempfile.TemporaryDirectory(prefix="bridge-key-", dir="/tmp") as root:
    exercise(Path(root))
    print("PASS · isolated Rex key and palette, exact return routes, registration and cold reconnect")
