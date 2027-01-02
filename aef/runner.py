"""Run a method in a closed container: no network, no files of this machine, one question at a time."""

from __future__ import annotations

import contextlib
import json
import subprocess
import threading
from typing import Any

from aef.core.meta.cases import question
from aef.core.meta.rules import allowed
from aef.core.redact import redact
from aef.trial import _docker, sandbox

# The next question is sent only after an answer, so a method can never look ahead.
DRIVER = """
import json, os, sys
out = os.fdopen(os.dup(1), "w")
os.dup2(2, 1)
space = {"__name__": "method"}
try:
    exec(compile(open("/work/method.py").read(), "method.py", "exec"), space)
    for line in sys.stdin:
        answer = space["choose"](json.loads(line))
        out.write(json.dumps([str(a) for a in answer]) + "\\n")
        out.flush()
except BaseException as error:
    out.write(json.dumps({"error": f"{type(error).__name__}: {error}"[:200]}) + "\\n")
    out.flush()
"""
LONGEST = 200_000


def answer_all(code: str, cases: list[dict[str, Any]], seconds: float = 120) -> tuple[list[list[str]], str]:
    """One cleaned answer per case, and why it stopped early if it did. Missing answers are empty."""
    answers: list[list[str]] = []
    with sandbox() as container:
        for name, text in (("method.py", code), ("driver.py", DRIVER)):
            if _docker("exec", "-i", container, "sh", "-c", f"cat > /work/{name}", text=text).returncode:
                raise RuntimeError("The method could not be put into its container.")
        talk = subprocess.Popen(["docker", "exec", "-i", container, "python", "/work/driver.py"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors="replace")  # nosemgrep: python.lang.compatibility.python36.python36-compatibility-Popen1
        # pi-lens-ignore: python-assert-production -- only tells the type checker that the pipes exist, they are opened one line above
        assert talk.stdin and talk.stdout
        late = threading.Event()

        def stop() -> None:
            late.set()
            talk.kill()

        clock = threading.Timer(seconds, stop)
        clock.start()
        problem = ""
        try:
            for case in cases:
                talk.stdin.write(json.dumps(question(case)) + "\n")
                talk.stdin.flush()
                line = talk.stdout.readline(LONGEST)
                if not line.endswith("\n"):
                    raise ValueError("No whole answer came back.")
                answer = json.loads(line)
                if isinstance(answer, dict):
                    said = redact(" ".join(str(answer.get("error")).split()))[:200]
                    raise ValueError(said)
                answers.append(allowed(answer, case))
        except (OSError, ValueError, RecursionError) as error:
            problem = f"It took longer than {seconds:g} seconds." if late.is_set() else f"It failed on question {len(answers) + 1} of {len(cases)}. {error}"
        finally:
            clock.cancel()
            talk.kill()
            talk.wait()
            for pipe in (talk.stdin, talk.stdout):
                with contextlib.suppress(OSError):
                    pipe.close()
    return answers + [[] for _ in cases[len(answers) :]], problem
