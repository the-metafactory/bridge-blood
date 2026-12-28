"""Exercise the actual on-host Lua predicate in an isolated Rex server with synthetic text."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

RULE = "─" * 236
ASK = "- Q28: Should I publish?"
DIRECT = "Shall I file an issue for the failed check with this evidence, so that someone can take it?"
BAR = "─" * 194
HINT = " " * 152 + "new task? /clear to save 119.2k tokens"
PROMPT = f"{BAR}\n❯\u00a0yes, file it\n{BAR}\n  ○ status\n  ⏵⏵ auto mode on"
UPDATE = "Q30: Should I update those items? I recommend yes. This keeps the notes current."
RESTORED = "\n".join([f"  ⎿ \u00a0Referenced file some/path{i}" for i in range(4)] +
                     ["  ⎿ \u00a0Skills restored (planning)"])
COMPACTED = ('∷ Compacted while idle, before the prompt cache expired ·\u00a0turn off with '
             '"idleCompaction": false in settings.json')
IDLE = f"{RESTORED}\n\n{COMPACTED}\n\n"
UPDATE_PROMPT = PROMPT.replace("file it", "update them")
SUMMARY = "- Q24: the old material.\n- Q30: 17 other items."
OFFER = "Want me to relink those items and then reproject into all four tools?"
YES = [
    f"{SUMMARY}\n\n  {OFFER}\n{BAR}\n❯\n{BAR}",
    f"⏺ Questions for you:\n- {OFFER}\n{PROMPT}",
    f"⏺ Q31: {OFFER}\n{PROMPT}",
    "• Want me to run the\n  checks again?\n›",
    "⏺ **Want me to proceed?**\n❯",

    f"⏺ {UPDATE}\n{IDLE}{UPDATE_PROMPT}",
    f"⏺ Done.\n  {UPDATE}\n{COMPACTED}\n{BAR}\n❯\n{BAR}",
    f"⏺ {DIRECT}\n{IDLE}{PROMPT}",

    f"⏺ Should I ship? Waiting would help.\nQuestions for you\n{ASK}\n{PROMPT}",
    f"⏺ Should I ship? Waiting would help.\n{ASK}\n{PROMPT}",
    f"⏺ Should I worry? No.\n{DIRECT}\n{PROMPT}",
    f"⏺ Should I file this in issue no. 42?\n{PROMPT}",
    f"⏺ Teammate finished\n  Previous report.…\n⏺ Nothing new here.\n\n  {DIRECT}\n{HINT}\n{PROMPT}",
    f"⏺ {DIRECT}\n{PROMPT}",
    "⏺ Should I rerun the check?\n❯",
    "• Would you like me to proceed?\n›",
    "⏺ The tests are green.\n  Can you confirm the release?\n❯",
    "⏺ Should I rerun the check on the other\n  machine?\n❯",
    f"⏺ {DIRECT}\nnew task? /clear to save 850 tokens\n{PROMPT}",

    f"⏺ Questions for you\n{ASK} The release includes several changes to the format of the\n  exported reports.\n❯",
    f"• Questions for you\n{ASK}\n›",

    f"❯ Please review\n⏺ Build passed.\n\nQuestions for you\n\n"
    f"{ASK} The release is staged.\n- Q29: Should I include the optional\n"
    f"migration? This adds a dependency.\n\n{RULE}\n❯\u00a0Summarize changes\n{RULE}\n? for shortcuts",
    "⏺ **Questions for you:**\n1. Which branch should we use?\n❯",
    "● Q7: Would you like me to proceed?\n›",
    "Questions for you\nShould I update the guide?\n❯",
    "› check\n• Q18: Should I ship?\n\n› Explain this codebase\n\n  model · 90% left",
    "⏺ Tests passed.\n- Q28: Should I ship?\n- Q29: Should I update the docs?\n❯",
    f"⏺ Example:\n```md\n{ASK}\n```\n⏺ Questions for you\n{ASK}\n❯",
]
NO = [
    f"{SUMMARY}\n{BAR}\n❯ {OFFER}\n{BAR}",
    f"{SUMMARY}\n{OFFER}\n❯ yes\n⏺ Updated.\n{PROMPT}",
    f"⏺ {OFFER} No, done already.\n{PROMPT}",
    f"⏺ Rhetorical question:\n{OFFER}\n{PROMPT}",
    f"⏺ Example:\n{OFFER}\n{PROMPT}",
    f"⏺ > {OFFER}\n{PROMPT}",
    f"⏺ Why would anyone want me to redo it?\n{PROMPT}",
    f"⏺ Want a better tool?\n{PROMPT}",
    f"⏺ Want me to?\n{PROMPT}",
    f"⏺ Want me to do this.\nWhy?\n{PROMPT}",

    f"⏺ {UPDATE.rstrip('.')}\n  No, do not update them.\n{IDLE}{UPDATE_PROMPT}",
    f"⏺ {UPDATE.rstrip('.')}\n  Updated.\n{IDLE}{UPDATE_PROMPT}",

    f"⏺ Done.\n{IDLE}{BAR}\n❯\u00a0{UPDATE}\n{BAR}",
    f"⏺ {UPDATE}\n❯ yes, update them\n{IDLE}{UPDATE_PROMPT}",
    f"⏺ {UPDATE}\n❯ yes, update them\n⏺ Updated.\n{IDLE}{UPDATE_PROMPT}",
    f"⏺ {UPDATE}\n  Yes, update them.\n{IDLE}{UPDATE_PROMPT}",
    f"⏺ {UPDATE}\n  Updated.\n{IDLE}{UPDATE_PROMPT}",
    f"⏺ {UPDATE}\n{RESTORED}\nAnswer: yes.\n{COMPACTED}\n{UPDATE_PROMPT}",
    f"⏺ {UPDATE}\n{RESTORED}\n  ⎿ Updated notes\n{COMPACTED}\n{UPDATE_PROMPT}",
    f"⏺ {UPDATE}\n{COMPACTED}\nDone.\n{UPDATE_PROMPT}",
    f"⏺ {UPDATE}\n{COMPACTED} — updated.\n{UPDATE_PROMPT}",
    f"⏺ {UPDATE}\n{RESTORED}\n{UPDATE_PROMPT}",
    f"⏺ {UPDATE}\n{IDLE}❯",
    f"⏺ {UPDATE}\n{IDLE}{BAR}\n›\n{BAR}",

    f"⏺ Nothing new here.\n{HINT}\n{PROMPT}",
    f"⏺ {DIRECT}\nnew task? /clear to save 12k tokens next\n{PROMPT}",
    f"⏺ {DIRECT}\n{HINT}\n❯",
    f"⏺ {DIRECT}\n❯ yes, file it\n⏺ Filed.\n{HINT}\n{PROMPT}",
    f"⏺ {DIRECT}\n❯ yes, file it",
    f"⏺ {DIRECT}\nAnswer: yes\n{PROMPT}",
    f"⏺ {DIRECT} Yes, already filed.\n{PROMPT}",
    f"⏺ {DIRECT}\n⏺ All done.\n{PROMPT}",
    f"⏺ Complete\n{BAR}\n❯ {DIRECT}\n{BAR}",
    f"❯ {DIRECT}\n{PROMPT}",
    f"⏺ Example:\n{DIRECT}\n{PROMPT}",
    f"⏺ Here is an example:\n{DIRECT}\n{PROMPT}",
    f"⏺ Earlier you asked:\n{DIRECT}\n{PROMPT}",
    f"⏺ > {DIRECT}\n{PROMPT}",
    f"⏺ \"{DIRECT}\"\n{PROMPT}",
    f"⏺ ```\n{DIRECT}\n```\n{PROMPT}",
    f"⏺ Do you see why this matters?\n{PROMPT}",
    f"⏺ Can you believe it?\n{PROMPT}",
    f"⏺ Why would anyone do that?\n{PROMPT}",
    f"⏺ Should I worry? No.\n{PROMPT}",

    f"⏺ Earlier questions:\n{ASK}\n❯", f"⏺ Here is a transcript:\n{ASK}\n❯",
    f"⏺ Questions for you\n{ASK} Answered yesterday.\n❯",
    f"⏺ Questions for you\n{ASK} The build passed.\n  Already answered.\n❯",
    f"⏺ Questions for you\n{ASK}\n❯\nUser: yes",
    f"⏺ Questions for you\n{ASK}\n❯\nDone.",
    f"⏺ Questions for you\n{ASK}\n❯\nAssistant: completed",
    f"⏺ Questions for you\n{ASK}\n❯\n✓ Finished",
    f"⏺ ```\n● Q1: Should I ship?\n❯",

    "", "⏺ Changes committed.\n────────\n❯ Q28: Should I publish?\n────────",
    f"Questions for you\n{ASK}\n❯ yes\n⏺ Published.\n────────\n❯",
    f"Questions for you\n{ASK}\n❯ yes", f"Questions for you\n{ASK}\nAnswer: yes\n❯",
    f"Questions for you\n{ASK}\n⏺ Done.\n❯", f"⏺ Previous questions:\n{ASK}\n❯",
    f"❯ Questions for you\n{ASK}\n────────\n❯", f"⏺ Example:\nQuestions for you\n{ASK}\n❯",
    f"⏺ Questions for you\n{ASK}\n❯ yes\n⏺ Working…", "> Questions for you\n> Q1: Should I ship?\n❯",
    f"```md\nQuestions for you\n{ASK}\n```\n❯", f"~~~\nQuestions for you\n{ASK}\n❯",
    f"Questions for you\n{ASK} Yes.\n❯", "⏺ How did this happen?\n❯",
    "⏺ Q1: Why is the sky blue?\n❯", "⏺ Questions for you\n❯",
    "• Q2: Should I ship?\n› yes\n• Done.\n› Find bugs",
    "• Q2: Should I ship?\n› yes", "• Done.\n› Q2: Should I ship?",
    "x" * 4096 + "\n⏺ Q7: Should I proceed?\n❯", "x\n" * 97 + "⏺ Q7: Should I proceed?\n❯",
]


def exercise(tmp):
    config = tmp / "init.lua"
    shutil.copyfile(Path(__file__).resolve().parents[1] / "rex/bridge_questions.lua", tmp / "bridge_questions.lua")
    config.write_text("""
local pending_questions = require("bridge_questions")
rex.action{
  name="test_questions", title="Synthetic question test", args={text="string"},
  run=function(ctx,args) return {pending=pending_questions(args.text)} end
}
""")
    sock = tmp / "test.sock"
    endpoint = "unix://" + str(sock)
    env = dict(PATH=os.environ["PATH"], HOME=str(tmp), XDG_CONFIG_HOME=str(tmp), SHELL="/bin/sh")
    server = subprocess.Popen(["rex", "server", "run", "--listen", endpoint, "--state-dir", tmp,
                               "--restore=false", "--config", config], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def run(*args):
        result = subprocess.run(["rex", "--autostart=false", "-S", endpoint, *args], env=env,
                                text=True, capture_output=True, timeout=5)
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)

    try:
        for _ in range(150):
            if sock.is_socket() or server.poll() is not None:
                break
            time.sleep(.02)
        assert sock.is_socket()
        session = run("new", "Fixture", "--json", "--shell=none", "--", "/bin/sleep", "30")
        for expected, cases in [(True, YES), (False, NO)]:
            for index, text in enumerate(cases):
                out = run("do", "-s", session["session_id"], "test_questions", "text="+text, "--json")
                assert out == {"pending": expected}, (expected, index, out)
    finally:
        server.terminate()
        server.wait(timeout=5)


with tempfile.TemporaryDirectory(prefix="bridge-questions-", dir="/tmp") as root:
    exercise(Path(root))
    print(f"PASS · {len(YES) + len(NO)} synthetic turns in isolated Rex")
