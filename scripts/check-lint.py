"""Check the project lint rules on small packages."""
import json
from pathlib import Path
import tempfile

import lint


def run(code, baseline=None):
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        (root/"main.blood").write_text(code)
        if baseline is not None:
            (root/"lint-baseline.json").write_text(json.dumps(baseline))
        return lint.lint(root)[0]


def flags(code, *keys):
    problems = run(code)
    assert len(problems) == len(keys), problems
    for key in keys:
        assert any(f"{key} is text" in problem for problem in problems), (key, problems)


JOB = "pub struct Job {\n    pub phase: str = \"\",\n}\n"
COMPARE = 'fn f(j: Job) -> bool { j.phase == "ready" || j.phase != "done" }\n'


def finds_fixed_sets():
    flags(JOB+COMPARE, "Job.phase")
    flags(JOB+'fn f(j: Job) -> u64 { match j.phase { "ready" | "done" => 1, _ => 0 } }', "Job.phase")
    flags(JOB+'fn f(w: Work) -> u64 { match w.job.phase { "ready" if x => { 1 } "done" => 2, _ => 0 } }', "Job.phase")
    flags(JOB+'fn f(mut j: Job) { if j.phase == "ready" { j.phase = "done" } }', "Job.phase")
    flags(JOB+'fn f(j: Vec<Job>) -> u64 { match j[g(0)].phase { "ready" | "done" => 1, _ => 0 } }', "Job.phase")
    flags(JOB+'fn f() -> u64 { match a.load(x).phase { "ready" | "done" => 1, _ => 0 } }', "Job.phase")
    flags(JOB+'fn f(j: Vec<Job>) -> bool { "ready" == j[0].phase || "done" != j[0].phase }', "Job.phase")


def ignores_other_text():
    flags(JOB+'fn f(j: Job) -> bool { j.phase == "ready" }')
    flags(JOB+'fn f(j: Job) -> bool { j.phase == "two words" || j.phase == "$x" || j.phase == "" }')
    flags(JOB+'fn f(j: Job) -> str { match j.phase { "ready" => "one", _ => "two" } }')
    flags(JOB+'test "phases" { assert j.phase == "ready" || j.phase == "done" }')
    flags(JOB+'fn f(j: Job) -> bool { "ready" == j.phase.trim() || "done" == j.phase.trim() }')
    flags(JOB.replace("str = \"\"", "Phase = .Ready")+COMPARE)
    flags(JOB.replace("phase", "id")+COMPARE.replace("phase", "id"))


def reads_blood_text():
    hidden = 'j.phase == "ready" || j.phase == "done"'
    flags(JOB+f"// {hidden}\n")
    flags(JOB+f'fn f() -> str {{ r#"{hidden}"# }}\n')
    flags(JOB+'fn f() -> str { "a \\" ${g("}")} b" }\n'+COMPARE, "Job.phase")
    line = next(t.line for t in lint.tokenize('"a\nb"\nlast') if t.text == "last")
    assert line == 3


def baseline_only_shrinks():
    accept = {"text-enum": {"Job.phase": "Owned by another tool."}}
    assert run(JOB+COMPARE, accept) == []
    assert "no longer matches" in run(JOB, accept)[0]
    assert "needs a reason" in run(JOB+COMPARE, {"text-enum": {"Job.phase": " "}})[0]
    assert "unknown rule" in run(JOB, {"typo": {}})[0]
    with tempfile.TemporaryDirectory() as empty:
        assert "no .blood files" in lint.lint(Path(empty))[0][0]


for check in (finds_fixed_sets, ignores_other_text, reads_blood_text, baseline_only_shrinks):
    check()
print("PASS · fixed sets, open text, comments and raw text, shrinking baseline")
