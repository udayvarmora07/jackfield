"""The shared eval trial runner: eval-run, compare-edit and ablate measure a skill the same way.

Every (trial, case, variant) call runs once in a random order, so model drift
over the run is not confounded with a variant.  Each feature keeps its own
grading, row shape and recording; what they share is the loop, the trial
count, the base system prompt and the output cap.
"""
from __future__ import annotations

import random
import time
from typing import NamedTuple

from . import evals
from .ai import AiError, AiRun

__all__ = ["APPLICABLE", "BASE", "FOLLOW", "MAX_EVAL_OUTPUT", "MAX_TRIALS", "Trial", "run_trials",
           "system_for", "trial_count"]

MAX_EVAL_OUTPUT = 1_500
MAX_TRIALS = 5
BASE = ("You are an AI coding agent working for a developer. Answer the request "
        "directly and completely.")
#: How a skill document is introduced to the model.  ``compare-edit`` has always
#: used the second wording; eval-run and ablate use the first.
FOLLOW = "Follow this skill whenever it applies:\n\n"
APPLICABLE = "Use these skill instructions when applicable:\n"


class Trial(NamedTuple):
    """One answer: ``trial`` counts from 1, ``index`` is the case's position."""
    trial: int
    index: int
    variant: str
    output: str
    complete: bool  # non-empty and not cut off by the output cap
    tokens: int
    duration_ms: int


def trial_count(value) -> int:
    if value is None:
        return 1
    if type(value) is not int or not 1 <= value <= MAX_TRIALS:
        raise AiError(f"trials must be a whole number from 1 to {MAX_TRIALS}", "ai-input")
    return value


def system_for(document: str, lead: str = FOLLOW) -> str:
    """The system prompt for one variant; an empty ``document`` is the no-skill baseline."""
    return BASE + "\n\n" + lead + document if document else BASE


def run_trials(run: AiRun, prompts: list[str], systems: dict[str, str], trials: int) -> list[Trial]:
    """Ask every prompt under every system ``trials`` times, in random order.

    Nothing is returned while estimating (``ask_text`` answers ``None``).
    """
    order = [(trial, index, variant) for trial in range(1, trials + 1)
             for index in range(len(prompts)) for variant in systems]
    random.SystemRandom().shuffle(order)
    answers = []
    for trial, index, variant in order:
        started = time.monotonic()
        before = run.output_tokens
        text = run.ask_text(systems[variant], prompts[index], max_output=MAX_EVAL_OUTPUT)
        if text is None:
            continue
        output = text[:evals.MAX_OUTPUT_TEXT]
        answers.append(Trial(trial, index, variant, output,
                             bool(output.strip()) and not run.last_truncated,
                             run.output_tokens - before,
                             round((time.monotonic() - started) * 1000)))
    return answers
