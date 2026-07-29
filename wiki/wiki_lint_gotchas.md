---
name: wiki_lint_gotchas
desc: wiki lint reads a continuation line that is entirely one code span as blank — it silently closes the open list and the next bullet flags as a wrapped marker.
tags: []
sources: []
created: 2026-07-29T12:45:00Z
updated: 2026-07-29T12:45:00Z
---

# wiki_lint_gotchas

`wiki lint` masks inline code spans before its structural checks. A list
continuation line that consists of **nothing but one code span** (plus
indentation) masks to pure whitespace, which the wrapped-list-marker rule
treats as a blank line: the open list closes there, and the *next* real
bullet is then flagged as `Wrapped list marker` — pointing at a line that
looks perfectly fine.

Symptom to recognize: the flagged line is a legitimate `- ` bullet, editing
it changes nothing, and a line one or two above it is a bare code span like:

```markdown
- `some_function(arg)` — does a thing with
  `A_VERY_LONG_CONSTANT_NAME_THAT_FILLS_THE_WHOLE_LINE`
  and more prose.
- next bullet   <- this one gets flagged
```

Fix: keep at least one word of plain text on any wrapped line inside a list
item — e.g. move a word before the code span or shorten the span so it
shares its line with prose. Verified against the installed linter
(`wiki/core/format.py::wrapped_marker_lines` resets its open-list state on
any line whose masked form is blank).
