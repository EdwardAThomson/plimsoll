"""Structured output over a text channel, with the guard that makes it safe.

`LATER.md`'s "INTERPRET and PLAN need a `Backend`, which §16 got wrong" ends
with a sentence that is the whole reason this module exists: asking a text-only
CLI for a tool call's arguments as a lone JSON object "is safe only because
both call sites already validate every field. If a stronger channel is ever
needed, that is where to look."

That safety argument is load-bearing and it was stated about *call sites*.
There are three of them today (``interpret.emit_spec``, ``plan.emit_checklist``,
``plan.emit_growth``) and all three do validate; the fourth one anybody adds
inherits the trick and does not inherit the obligation, and nothing anywhere
would say so. A precondition that lives in every caller and is named in none
of them is the "control that silently does not exist" shape SPEC.md §5 and §14
both warn about, wearing its politest face: it works, until it does not, and
the failure is a half-parsed tool call reaching a call site that trusted it.

So the check moves down here, into the synthesis itself. Anything that turns
text into a `ToolCall` goes through ``synthesize``, and ``synthesize`` refuses
a JSON object that does not satisfy the tool's own ``input_schema``:

- every name in ``required`` is present and is not ``None``;
- every declared property that *is* present has the declared JSON type;
- the top-level value is an object at all.

Deliberately not a general JSON Schema implementation. It checks the two
things a schema-shaped reply can get wrong that a call site would otherwise
have to notice for itself, at the one moment the schema and the reply are both
in hand, and it leaves every semantic judgement (is this goal a goal, does this
checklist hang together) exactly where it already is. A stdlib-only project has
no validator to reach for and does not need one: the tools this seam carries
declare flat objects of strings, arrays and objects.

The call-site validation stays. Both are cheap, they refuse different things
(this one refuses a reply that is not the shape of the call, the call sites
refuse a call that is not a usable plan), and the one that catches a mistake in
the *harness* is the one down here.
"""

from __future__ import annotations

import json
import re
from typing import Any

from plimsoll.turn import ToolCall

__all__ = [
    "MalformedStructuredReply",
    "REQUERY",
    "extract_json",
    "render_prompt",
    "requery_suffix",
    "synthesize",
    "validate_arguments",
]

_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL)

# JSON Schema's type names, as far as this seam's tools use them, mapped onto
# what ``json.loads`` actually produces. ``integer`` is checked against ``int``
# with ``bool`` excluded, because ``True`` is an ``int`` in Python and is not an
# integer in JSON.
_JSON_TYPES: dict[str, tuple[type, ...]] = {
    "object": (dict,),
    "array": (list,),
    "string": (str,),
    "number": (int, float),
    "integer": (int,),
    "boolean": (bool,),
}


class MalformedStructuredReply(Exception):
    """The reply carried no usable JSON object, or one the schema refuses.

    One class for both, because the caller's answer is the same either way:
    requery once naming the form, then give up with the raw replies on record.
    ``problems`` carries the individual complaints so a requery can name them.
    """

    def __init__(self, message: str, problems: tuple[str, ...] = ()) -> None:
        super().__init__(message)
        self.problems = problems


def extract_json(text: str) -> dict[str, Any]:
    """Pull the arguments object out of a text reply.

    Tries the whole reply, then a fenced block, then the outermost braces, in
    that order, because a model told to emit bare JSON usually does, and the
    fallbacks exist for the times it wraps it anyway.
    """
    candidates = [text.strip()]
    fenced = _FENCE.search(text)
    if fenced:
        candidates.append(fenced.group(1).strip())
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        candidates.append(text[start : end + 1])
    for candidate in candidates:
        if not candidate:
            continue
        try:
            parsed = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(parsed, dict):
            return parsed
    raise MalformedStructuredReply("reply carried no JSON object")


def _type_problem(name: str, value: Any, declared: Any) -> str | None:
    """Whether ``value`` matches a declared JSON Schema ``type``, in words.

    A declared type this module does not know is not a failure: it is a schema
    using more of JSON Schema than this checker implements, and refusing there
    would turn an unimplemented feature into a refused run.
    """
    if isinstance(declared, list):
        # A union of types: satisfied if any member is.
        if any(_type_problem(name, value, one) is None for one in declared):
            return None
        return f"{name!r} is {type(value).__name__}, not one of {declared}"
    expected = _JSON_TYPES.get(declared) if isinstance(declared, str) else None
    if expected is None:
        return None
    if declared != "boolean" and isinstance(value, bool):
        # bool is an int in Python; nothing else here wants one.
        return f"{name!r} is a boolean, not {declared}"
    if not isinstance(value, expected):
        return f"{name!r} is {type(value).__name__}, not {declared}"
    return None


def validate_arguments(tool: dict[str, Any], arguments: Any) -> None:
    """Refuse ``arguments`` unless the tool's ``input_schema`` admits them.

    Raises ``MalformedStructuredReply`` listing every problem at once, for the
    same reason ``plan.validate_freeze_judgements`` does: a model that has to
    be told three things one refusal at a time costs three calls to learn them.
    """
    name = tool.get("name", "<unnamed>")
    if not isinstance(arguments, dict):
        raise MalformedStructuredReply(
            f"{name}: arguments are {type(arguments).__name__}, not an object",
            (f"the reply is {type(arguments).__name__}, not a JSON object",),
        )
    schema = tool.get("input_schema") or {}
    problems: list[str] = []
    for key in schema.get("required") or ():
        if key not in arguments:
            problems.append(f"required field {key!r} is missing")
        elif arguments[key] is None:
            problems.append(f"required field {key!r} is null")
    properties = schema.get("properties") or {}
    if isinstance(properties, dict):
        for key, declared in properties.items():
            if key not in arguments or arguments[key] is None:
                continue
            if not isinstance(declared, dict):
                continue
            problem = _type_problem(key, arguments[key], declared.get("type"))
            if problem is not None:
                problems.append(problem)
    if problems:
        raise MalformedStructuredReply(
            f"{name}: the reply does not satisfy the tool's schema"
            f" ({'; '.join(problems)})",
            tuple(problems),
        )


def synthesize(tool: dict[str, Any], text: str, *, call_id: str) -> ToolCall:
    """One text reply into one validated `ToolCall`, or a refusal.

    The only supported way to build a `ToolCall` on a channel with no native
    tool calling. Extraction and schema validation are one step here on purpose:
    a backend that could call ``extract_json`` and skip ``validate_arguments``
    would be the same silent hole one level down from where it used to be.
    """
    arguments = extract_json(text)
    validate_arguments(tool, arguments)
    return ToolCall(id=call_id, name=tool["name"], arguments=arguments)


# Appended verbatim on the one requery. Names the form rather than repeating
# the ask, per 1b-9: the first reply proved the instruction was read and the
# *shape* was the thing missed, so restating "reply with JSON" louder is not
# the correction; saying what was wrong with the last reply is.
REQUERY = (
    "\n\n---\n"
    "Your previous reply could not be parsed, or did not match the shape the\n"
    "call requires. It must be ONE JSON object and nothing else: no prose\n"
    "before or after it, no code fence, no explanation, no trailing\n"
    "commentary. Start the reply with { and end it with }.\n"
    "If the object would be long, that is expected: emit all of it and stop.\n"
)


def requery_suffix(exc: MalformedStructuredReply) -> str:
    """The requery text, naming what was actually wrong where that is known.

    A schema refusal knows exactly which fields were missing or mistyped, and
    a requery that says so is a different (and much cheaper) instruction than
    one that only repeats the form. An extraction failure knows nothing beyond
    "that was not JSON", and says only that.
    """
    if not exc.problems:
        return REQUERY
    listed = "\n".join(f"- {problem}" for problem in exc.problems)
    return f"{REQUERY}\nThe last reply was refused for:\n{listed}\n"


def render_prompt(messages: list[dict[str, Any]], tool: dict[str, Any]) -> str:
    """Flatten the seam's history into one prompt asking for the arguments."""
    body = "\n\n".join(
        str(m.get("content") or "") for m in messages if m.get("role") != "assistant"
    )
    schema = json.dumps(tool.get("input_schema") or {}, indent=2, sort_keys=True)
    return (
        f"{body}\n\n"
        f"---\n"
        f"Reply with a single JSON object and nothing else: no prose, no code\n"
        f"fence, no commentary. It is the arguments to `{tool['name']}`\n"
        f"({tool.get('description', '')}) and must satisfy this schema:\n\n"
        f"{schema}\n"
    )
