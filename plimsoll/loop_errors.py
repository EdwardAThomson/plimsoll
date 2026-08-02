"""The per-item loop's exception hierarchy, in one place so the split has a floor.

These lived in ``loop.py`` beside the code that raised them. Split (SPEC.md
§11's god-file rule, DIVERGENCES.md D15) they are raised from four different
modules and caught in a fifth: ``UnknownStep`` by ``payload``, ``UnknownTool``
and ``PathEscapesRoot`` by ``step_tools``, ``EmptyExtraction`` by ``step``,
``NotReady`` by ``loop`` itself. A shared ``LoopError`` base cannot sit in any
one of those without making that one everybody's dependency, so it sits here,
in the only module of the loop that imports nothing. This is the bottom of the
import graph and must stay that way.

Every name here is re-exported by ``plimsoll.loop``, which is the address
callers have always used and the only one they need.
"""

class LoopError(Exception):
    """Base for per-item-loop failures — always typed, never a silent fallback."""


class UnknownStep(LoopError):
    """Step name is not one of PREPARE / EXECUTE / COMMIT."""


class UnknownTool(LoopError):
    """The model called a tool the step was not given."""


class PathEscapesRoot(LoopError):
    """A tool path resolved outside the worktree — refused, §8 blast radius."""


class NotReady(LoopError):
    """``run_item`` was handed an item that is not ``ready``."""


class EmptyExtraction(LoopError):
    """Zero extractable actions, twice in one step (SPEC.md §3, 1b-9).

    ``[Aider]`` met a model answering in the wrong modality, extracted
    nothing, and exited clean with an empty patch. Here that is an error:
    ``run_step`` requeries once naming the expected form, and a second empty
    reply raises this — carrying the truncated raw response, so the recorded
    failure logs what the model actually said, not just that it said nothing.
    """

    def __init__(self, raw: str) -> None:
        super().__init__(f"empty extraction after requery: {raw}")
        self.raw = raw
