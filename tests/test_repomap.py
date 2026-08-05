"""The repository map: what it selects, what it costs, and that a step gets it.

`evidence/comparison/COMPARISON.md` axis 19 is the gap (`plimsoll/repomap.py`
is the answer), and axis 4 is the constraint: the payload is closed, so
anything pinned into it has to be a pure function of the tree or a step stops
being reproducible.

Five kinds of control here, and the ``control`` in their names is what
``-k "repomap and control"`` selects:

- **determinism**, including a build in a fresh interpreter under a different
  ``PYTHONHASHSEED``, because a map that varied with dict ordering would pass
  every other test in this file;
- **the bound**, because "it truncates somehow" found in the field is the
  failure this project keeps filing;
- **degradation on non-Python trees**, because a map that read nothing and
  said nothing would look exactly like a map of a repository with no structure;
- **the create run**, reconstructed from r_4ee74497d0f8's own trees, because
  scope that names files the item has not written yet is not an edge case of a
  from-scratch build, it is every item of one, and the map claimed a ranking it
  had not done on seven items out of eight;
- **reaching**, from `loop.run_item`, because `docs/PARALLEL-BUILD.md`'s rule 2
  is that the failure mode of this codebase is unreachable machinery and a
  correct map no payload carries is thirteen-and-counting.

Every control in the fourth group has a negative control beside it. A header
that printed the new "nothing matched yet" sentence unconditionally, or a
section that named files where the directory grouping is right, or a caveat
dropped on a tree whose code this map genuinely cannot read, would each trade
one wrong sentence for another and pass a one-sided test.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from plimsoll import payload, repo, repomap
from plimsoll.db import open_db
from plimsoll.events import events_path
from plimsoll.loop import StepResult, run_item

RUN_ID = "r_2222222222aa"
ITEM = "i_2222222222aa"
NOW = 1_753_747_200

REPO_ROOT = Path(repomap.__file__).resolve().parent.parent


# ---------------------------------------------------------------------------
# Trees to map
# ---------------------------------------------------------------------------


def _write(root: Path, path: str, text: str) -> None:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def _paths(root: Path) -> tuple[str, ...]:
    """Every file under ``root``, as `repo.tracked_files` would hand them over.

    Sorted, so a test never depends on the order ``os.walk`` happened to
    return, which is the very thing the determinism controls are about.
    """
    return tuple(
        sorted(
            p.relative_to(root).as_posix()
            for p in root.rglob("*")
            if p.is_file() and ".git" not in p.parts
        )
    )


@pytest.fixture
def python_tree(tmp_path):
    """A small Python project with a real import graph.

    ``filters/parse.py`` is the item's subject. It imports ``lexer`` and
    ``errors``; ``cli`` and ``report`` import it back. ``unrelated`` is
    connected to none of it and is what a ranked map is supposed to leave at
    the bottom rather than list beside the file being edited.
    """
    root = tmp_path / "tree"
    _write(root, "filters/__init__.py", '"""Filters package."""\n')
    _write(
        root,
        "filters/parse.py",
        '"""Parse the filter DSL into a predicate tree."""\n'
        "from filters import errors\n"
        "from filters.lexer import lex\n"
        "\n\n"
        "class Parser:\n"
        "    def parse(self, text):\n"
        "        return lex(text)\n"
        "\n"
        "    def _peek(self):\n"
        "        return None\n"
        "\n\n"
        "def compile_filter(source, strict=False, *, cache=None):\n"
        "    return Parser().parse(source)\n",
    )
    _write(
        root,
        "filters/lexer.py",
        '"""Turn filter source into tokens."""\n\n\ndef lex(text):\n    return []\n',
    )
    _write(
        root,
        "filters/errors.py",
        '"""The filter package\'s exceptions."""\n\n\nclass FilterError(Exception):\n'
        "    pass\n",
    )
    _write(
        root,
        "cli.py",
        '"""Command line entry point."""\nfrom filters.parse import compile_filter\n'
        "\n\ndef main(argv=None):\n    return compile_filter(argv)\n",
    )
    _write(
        root,
        "report.py",
        '"""Render results."""\nimport filters.parse\n\n\ndef render(rows):\n'
        "    return rows\n",
    )
    _write(
        root,
        "unrelated.py",
        '"""Nothing to do with filters."""\n\n\ndef helper():\n    return 1\n',
    )
    _write(root, "README.md", "# tree\n")
    return root


@pytest.fixture
def create_run_tree(tmp_path):
    """Run r_4ee74497d0f8's tree at item 6's base commit, rebuilt.

    That item's whole job was writing ``tests/test_properties.py``, and its
    declared scope was that one path. On a run whose disposition is ``create``
    the scope names what the item is *about to write*, so it matched nothing:
    the tree here holds the four sibling test modules already written, the
    five-module ``tmpl`` package they exercise, and the run's own documents.

    Structurally faithful rather than byte-faithful. The import graph is the
    real one (every stage imports ``errors``, the package imports the
    renderer, no test module is imported by anything), ``tmpl/renderer.py``
    declares ``render(source, context=...)`` because that signature never
    reaching the step writing tests for it is the finding, and the root holds
    only documents so that the tree at item 0's base can be cut from the same
    fixture.
    """
    root = tmp_path / "tmpl-target"
    _write(
        root,
        "tmpl/__init__.py",
        '"""tmpl: a small text template engine in pure Python."""\n'
        "from tmpl.errors import TemplateError\n"
        "from tmpl.renderer import render\n",
    )
    _write(
        root,
        "tmpl/errors.py",
        '"""Error types shared by every stage of the pipeline."""\n\n\n'
        "class TemplateError(Exception):\n"
        "    def __init__(self, message, position=0):\n"
        "        self.position = position\n\n"
        "    def __repr__(self):\n"
        "        return 'TemplateError'\n\n\n"
        "class TemplateSyntaxError(TemplateError):\n    pass\n\n\n"
        "class MissingLookupError(TemplateError):\n    pass\n",
    )
    _write(
        root,
        "tmpl/lexer.py",
        '"""Stage one: template source to a flat token stream."""\n'
        "from tmpl.errors import TemplateSyntaxError\n\n\n"
        "class Token:\n"
        "    def __init__(self, kind, text, position):\n        self.kind = kind\n\n"
        "    def __eq__(self, other):\n        return False\n\n\n"
        "def tokenize(source):\n    return []\n\n\n"
        "def _read_delimited(scanner, kind, opener, closer):\n    return None\n",
    )
    _write(
        root,
        "tmpl/parser.py",
        '"""Stage two: token stream to syntax tree."""\n'
        "from tmpl.errors import TemplateSyntaxError\n"
        "from tmpl.lexer import tokenize\n\n\n"
        + "".join(
            f"class {name}:\n    def __init__(self, position):\n"
            "        self.position = position\n\n\n"
            for name in (
                "Node",
                "TextNode",
                "InterpolationNode",
                "IfNode",
                "ForNode",
                "BlockNode",
            )
        )
        + "def parse(source):\n    return []\n",
    )
    _write(
        root,
        "tmpl/renderer.py",
        '"""Stage three: syntax tree plus context to output text."""\n'
        "from tmpl.errors import MissingLookupError\n"
        "from tmpl.parser import parse\n\n\n"
        "def render_tree(nodes, context=None):\n    return ''\n\n\n"
        "def render(source, context=None):\n    return render_tree(parse(source))\n\n\n"
        "def _render_nodes(nodes, scopes, chunks):\n    return None\n\n\n"
        "def _render_for(node, scopes, chunks):\n    return None\n\n\n"
        "def _lookup(name, scopes):\n    return None\n\n\n"
        "def _stringify(value):\n    return str(value)\n",
    )
    for module, title in (
        ("conditionals", "Conditionals: ``{% if %}`` / ``{% else %}`` / ``{% endif %}``."),
        ("errors", "Malformed templates: what the engine refuses, and where it blames."),
        ("interpolation", "Interpolation: ``{{ name }}`` against a context."),
        ("loops", "Loops: ``{% for item in items %} ... {% endfor %}``."),
    ):
        _write(
            root,
            f"tests/test_{module}.py",
            f'"""{title}"""\n'
            "import pytest\n"
            "from tmpl import render\n\n\n"
            + "".join(
                f"def test_{module}_case_{i}():\n    assert render('', {{}}) == ''\n\n\n"
                for i in range(12)
            ),
        )
    for name in ("ASSUMPTIONS.md", "MEMORY.md", "SPEC.md", "README.md", "DEVLOG.md"):
        _write(root, name, f"# {name}\n\nProse about the target, not code.\n")
    _write(root, "checklist.yaml", "items:\n  - statement: build it\n")
    return root


@pytest.fixture
def frozen_checklist_tree(tmp_path):
    """The same run's tree at item 0's base: documents and a checklist, no code.

    Four files, 823 characters of map, and the one section it rendered was
    ``(root)`` 4 files, naming none of them. The header also warned against
    reading the absence of symbols as an absence of structure, on the first
    item of a from-scratch Python build where the absence is exactly what it
    is.
    """
    root = tmp_path / "frozen"
    for name in ("ASSUMPTIONS.md", "MEMORY.md", "SPEC.md"):
        _write(root, name, f"# {name}\n\nProse about the target, not code.\n")
    _write(root, "checklist.yaml", "items:\n  - statement: build the tmpl package\n")
    return root


@pytest.fixture
def node_tree(tmp_path):
    """A tree with no Python in it at all, which is the degradation case."""
    root = tmp_path / "node"
    _write(root, "package.json", '{"name": "thing", "version": "1.0.0"}\n')
    _write(root, "src/index.ts", "export function main(): void {}\n")
    _write(root, "src/parse.ts", "export class Parser { parse() {} }\n")
    _write(root, "src/lex.ts", "export function lex() { return []; }\n")
    _write(root, "test/parse.test.ts", "test('parses', () => {});\n")
    _write(root, "README.md", "# thing\n")
    return root


# ---------------------------------------------------------------------------
# 1. Determinism: the property the closed payload depends on
# ---------------------------------------------------------------------------


class TestDeterminism:
    def test_control_the_same_tree_builds_byte_identical_maps(self, python_tree):
        first = repomap.build_map(
            python_tree, _paths(python_tree), scope_patterns=("filters/",)
        )
        second = repomap.build_map(
            python_tree, _paths(python_tree), scope_patterns=("filters/",)
        )
        assert first == second
        # Without this the assertion above would hold for a builder that
        # returned "" for everything, which is the shape a determinism test
        # most easily passes by accident.
        assert "filters/parse.py" in first
        assert "compile_filter" in first

    def test_control_the_callers_ordering_cannot_change_the_map(self, python_tree):
        """A caller that hands over a set must not decide the output.

        `repo.tracked_files` sorts and `build_map` sorts again, and this is
        why the second sort is not redundant: the tie-break in the ranking is
        the path, so an unsorted input would silently become a ranking input.
        """
        ordered = _paths(python_tree)
        reversed_in = tuple(reversed(ordered))
        assert reversed_in != ordered
        assert repomap.build_map(
            python_tree, ordered, scope_patterns=("filters/",)
        ) == repomap.build_map(
            python_tree, reversed_in, scope_patterns=("filters/",)
        )

    @pytest.mark.parametrize(
        "tree,patterns",
        [
            ("python_tree", "filters/"),
            ("big_tree", "pkg/mod_001.py"),
            # The create-run shape: scope matches nothing, so the sibling tier
            # and the tail tier's signatures are what the map is made of, and
            # both are new collections on the way to the output.
            ("create_run_tree", "tests/test_properties.py"),
            ("frozen_checklist_tree", "tmpl/*.py"),
        ],
    )
    def test_control_a_fresh_interpreter_builds_the_same_bytes(
        self, tree, patterns, request
    ):
        """The control that actually protects the closed payload.

        Two child interpreters under different ``PYTHONHASHSEED`` values, both
        compared against this process. A map that iterated a ``set`` or an
        unsorted ``dict`` anywhere on the way to its output would agree with
        itself inside one process and disagree here.

        Run over the large tree as well as the small one, and that is not
        belt-and-braces. A four-file tier has one possible order whatever the
        hash seed is, so an unsorted collection in the ranking would sail
        through the small fixture. The oversized tree has hundreds of files
        competing for twenty places, which is where an ordering leak shows.
        """
        root = request.getfixturevalue(tree)
        paths = _paths(root)
        here = repomap.build_map(root, paths, scope_patterns=(patterns,))
        script = (
            "import sys\n"
            "from pathlib import Path\n"
            "from plimsoll import repomap\n"
            "root = Path(sys.argv[1])\n"
            "paths = sorted(p.relative_to(root).as_posix()"
            " for p in root.rglob('*') if p.is_file())\n"
            "sys.stdout.write(repomap.build_map(root, paths,"
            " scope_patterns=(sys.argv[2],)))\n"
        )
        for seed in ("1", "524287"):
            env = dict(os.environ)
            env["PYTHONHASHSEED"] = seed
            env["PYTHONPATH"] = str(REPO_ROOT)
            out = subprocess.run(
                [sys.executable, "-c", script, str(root), patterns],
                capture_output=True,
                text=True,
                env=env,
                check=True,
            ).stdout
            assert out == here, f"the map moved under PYTHONHASHSEED={seed}"

    def test_control_nothing_in_the_map_reads_a_clock(self, python_tree):
        """No call in the module's own source can reach time, random or the net.

        Cheaper and stricter than trying to observe drift: the property being
        protected is "pure function of the tree", and the way that is lost is
        somebody importing one of these next year.
        """
        source = Path(repomap.__file__).read_text(encoding="utf-8")
        code = "\n".join(
            line for line in source.splitlines() if not line.lstrip().startswith("#")
        )
        for banned in ("import time", "import random", "import datetime", "urllib"):
            assert banned not in code, f"{banned} would make the map non-reproducible"


# ---------------------------------------------------------------------------
# 2. The bound, and saying what fell outside it
# ---------------------------------------------------------------------------


@pytest.fixture
def big_tree(tmp_path):
    """A repository several times larger than the budget can hold.

    Wide *and* deep: 400 modules, ten declarations each, so that a scope grant
    covering the package overruns the character bound on the top tier alone and
    the shrink is forced rather than merely available.
    """
    root = tmp_path / "big"
    for i in range(400):
        body = "".join(
            f"def operation_{i:03d}_{j}(alpha, beta=1, *rest, gamma=None, **kw):\n"
            "    return mod_000\n\n\n"
            for j in range(10)
        )
        _write(
            root,
            f"pkg/mod_{i:03d}.py",
            f'"""Module number {i} of the oversized package under test, which'
            ' exists so that the map has more to say than it is allowed to.\n'
            '"""\nfrom pkg import mod_000\n\n\n' + body,
        )
    for i in range(60):
        _write(root, f"assets/file_{i:03d}.json", "{}\n")
    return root


class TestTheBound:
    def test_control_a_tree_over_the_budget_produces_a_map_inside_it(self, big_tree):
        paths = _paths(big_tree)
        built = repomap.build_map(big_tree, paths, scope_patterns=("pkg/",))
        assert len(built) <= repomap.BUDGET_CHARS, (
            f"the map is {len(built)} characters against a"
            f" {repomap.BUDGET_CHARS} bound"
        )
        # ...and it did not fit by being empty, nor by this tree happening to
        # be small enough for the bound never to bite. Two halves to that:
        # the map spends nearly all of what it is given, and given ten times
        # more it says more than the bound would have allowed.
        assert "pkg/mod_000.py" in built
        assert len(built) > repomap.BUDGET_CHARS - 500
        roomy = repomap.build_map(
            big_tree, paths, scope_patterns=("pkg/",), budget=60_000
        )
        assert len(roomy) > repomap.BUDGET_CHARS

    def test_control_a_smaller_budget_is_also_honoured(self, big_tree):
        """The bound is the parameter, not a constant the shape happens to fit."""
        for budget in (5000, 2500, 1200):
            built = repomap.build_map(
                big_tree,
                _paths(big_tree),
                scope_patterns=("pkg/",),
                budget=budget,
            )
            assert len(built) <= budget, f"budget {budget} was exceeded"

    def test_what_was_dropped_is_counted_not_silently_missing(self, big_tree):
        built = repomap.build_map(
            big_tree, _paths(big_tree), scope_patterns=("pkg/mod_001.py",)
        )
        assert "### Not in this map" in built
        assert "of 460 tracked files are not listed above" in built
        # Every section states its own fraction, so a tier cut to twenty
        # entries cannot read as a tier with twenty files in it.
        assert " of 398 shown)" in built
        assert "shown, by directory)" in built

    def test_control_a_tree_inside_the_budget_claims_nothing_was_dropped(
        self, python_tree
    ):
        """The negative control for the section above.

        Without it, an implementation that emitted "Not in this map" on every
        build would pass the drop test and be lying on every small repository.
        """
        built = repomap.build_map(
            python_tree, _paths(python_tree), scope_patterns=("filters/",)
        )
        assert len(built) < repomap.BUDGET_CHARS
        assert "### Not in this map" not in built


# ---------------------------------------------------------------------------
# 3. What is Python-specific, and what a non-Python tree gets instead
# ---------------------------------------------------------------------------


class TestDegradation:
    def test_control_a_tree_with_no_python_says_so_and_names_no_symbols(
        self, node_tree
    ):
        built = repomap.build_map(node_tree, _paths(node_tree), scope_patterns=("src/",))
        assert "**No Python file is tracked here, so this map names no symbols" in built
        # The TypeScript really is full of declarations, and none of them may
        # appear: a map that guessed at them would be confidently wrong, which
        # is worse than the map admitting it cannot read the language.
        # Symbol-shaped text only: `lex` is also a file name here, and the
        # map is entitled to name files.
        for invented in ("Parser", "class ", "def ", "export "):
            assert invented not in built, (
                f"{invented!r} came from a language this map does not parse"
            )
        # What it does give is paths and sizes for the files it was pointed
        # at, and the directory shape for the rest.
        assert "`src/parse.ts` (35 B)" in built
        assert "Not read for symbols" in built
        assert "`test/` 1 file" in built

    def test_control_the_same_tree_with_python_in_it_does_name_symbols(
        self, python_tree
    ):
        """The other half of the control above, so it cannot pass by silence."""
        built = repomap.build_map(
            python_tree, _paths(python_tree), scope_patterns=("filters/",)
        )
        assert "**No Python file is tracked here" not in built
        assert "class Parser" in built
        assert "def compile_filter(source, strict=..., *, cache=...)" in built

    def test_control_python_that_does_not_parse_is_named_not_summarised(self, tmp_path):
        root = tmp_path / "broken"
        _write(root, "good.py", '"""A module that parses."""\n\n\ndef ok():\n    pass\n')
        _write(root, "bad.py", '"""Half-written."""\ndef oops(:\n    pass\n')
        built = repomap.build_map(root, _paths(root), scope_patterns=("*.py",))
        assert "`bad.py` (40 B) [does not parse at line 2]" in built
        assert "def oops" not in built
        assert "def ok()" in built

    def test_a_file_too_large_to_parse_is_listed_with_the_reason(self, tmp_path):
        root = tmp_path / "huge"
        filler = "# " + ("x" * 78) + "\n"
        _write(
            root,
            "generated.py",
            '"""Generated."""\n'
            + filler * ((repomap.MAX_PARSE_BYTES // len(filler)) + 8)
            + "def never_listed():\n    pass\n",
        )
        _write(root, "small.py", '"""Small."""\n\n\ndef listed():\n    pass\n')
        built = repomap.build_map(root, _paths(root), scope_patterns=("*.py",))
        assert "kB parse cap]" in built
        assert "never_listed" not in built

    def test_a_tracked_path_that_is_not_on_disk_does_not_raise(self, python_tree):
        """An ordinary state of a tree mid-edit, not a reason to fail assembly."""
        built = repomap.build_map(
            python_tree,
            _paths(python_tree) + ("filters/deleted.py",),
            scope_patterns=("filters/",),
        )
        assert "`filters/deleted.py` (0 B) [not on disk]" in built


# ---------------------------------------------------------------------------
# 4. Selection: what a step working on one file is told about the rest
# ---------------------------------------------------------------------------


class TestSelection:
    def test_the_declared_scope_is_the_first_tier(self, python_tree):
        built = repomap.build_map(
            python_tree, _paths(python_tree), scope_patterns=("filters/parse.py",)
        )
        assert "### In this item's declared scope (1 of 1 shown)" in built
        # Full detail for the file the item is about: not just its name.
        assert "class Parser: parse, _peek" in built

    def test_what_the_scoped_file_imports_and_what_imports_it_are_separated(
        self, python_tree
    ):
        built = repomap.build_map(
            python_tree, _paths(python_tree), scope_patterns=("filters/parse.py",)
        )
        imported = built.index("### Imported by those files")
        importing = built.index("### Importing those files")
        rest = built.index("### Elsewhere in this tree")
        assert imported < importing < rest
        block = built[imported:importing]
        assert "`filters/lexer.py`" in block and "`filters/errors.py`" in block
        block = built[importing:rest]
        assert "`cli.py`" in block and "`report.py`" in block
        # And the file connected to none of it is not promoted into either.
        assert "`unrelated.py`" in built[rest:]

    def test_control_an_unscoped_item_is_told_the_ranking_is_blind(self, python_tree):
        """The honest degradation when the harness's own extra signal is absent.

        aider has no equivalent of `item_scope` and must always guess. plimsoll
        has it when the checklist declared it and does not when it did not, and
        the map has to say which of the two it is rather than presenting a
        centrality ordering as if it knew what the step was about.
        """
        built = repomap.build_map(python_tree, _paths(python_tree))
        assert "This item declared no scope" in built
        assert "It does not know what you are working on." in built
        assert "### In this item's declared scope" not in built
        # Centrality still orders it: lexer and errors are imported, the
        # entry points import.
        assert built.index("`filters/errors.py`") < built.index("`report.py`")

    def test_an_empty_tree_produces_no_map_at_all(self, tmp_path):
        assert repomap.build_map(tmp_path, ()) == ""


# ---------------------------------------------------------------------------
# 4b. The create run: declared scope that names files that do not exist yet
#
# Reconstructed from run r_4ee74497d0f8, whose eight items were a from-scratch
# Python build. On seven of them the declared scope named the item's own output
# and therefore matched nothing in the tree, which is not an edge case of a
# create run, it is a create run.
# ---------------------------------------------------------------------------


ITEM_6_SCOPE = ("tests/test_properties.py",)
ITEM_7_SCOPE = ("tests/", "tmpl/", "conftest.py", "pytest.ini", "tmpl/renderer.py")

# The sentence a map may only print when the top tier actually has files in it.
CLAIMS_A_RANKING = "Ranked by this item's declared scope"
CLAIMS_NO_SCOPE = "This item declared no scope"
ADMITS_NO_MATCH = "no file in this tree matches it yet"
# The caveat that is right for a Node or a Rust target and wrong for a tree
# with nothing in it but prose.
CLAIMS_UNSEEN_STRUCTURE = (
    "Do not read the absence of symbols below as an absence of structure"
)


class TestScopeThatMatchedNothing:
    def test_control_the_header_does_not_claim_a_ranking_that_did_not_happen(
        self, create_run_tree
    ):
        """Item 6's real case: the tier did no work and the header said it did.

        `_rank` returns an empty focus tuple, `_compose` drops a section whose
        ``total`` is zero, and the header branched on ``bool(patterns)``, so
        the step read "Ranked by this item's declared scope" above a map with
        no declared-scope section in it. Indistinguishable, from inside the
        prompt, from a scope section cut for budget.
        """
        built = repomap.build_map(
            create_run_tree, _paths(create_run_tree), scope_patterns=ITEM_6_SCOPE
        )

        assert "### In this item's declared scope" not in built
        assert CLAIMS_A_RANKING not in built
        # Nor is it the unscoped state, which is the other thing this case was
        # previously impossible to tell itself apart from.
        assert CLAIMS_NO_SCOPE not in built
        assert ADMITS_NO_MATCH in built
        # And it names what did not match, which is the one fact this state
        # knows and the whole reason it is worth a sentence.
        assert "`tests/test_properties.py`" in built
        assert "not because it was cut for space" in built

    def test_control_the_three_states_are_three_different_sentences(
        self, create_run_tree
    ):
        """No scope; scope that matched; scope that matched nothing.

        The negative control for the test above: without it an implementation
        that printed the third sentence unconditionally would pass, and would
        be lying on every item whose scope really did match.
        """
        paths = _paths(create_run_tree)
        unscoped = repomap.build_map(create_run_tree, paths)
        matched = repomap.build_map(
            create_run_tree, paths, scope_patterns=("tmpl/renderer.py",)
        )
        missed = repomap.build_map(
            create_run_tree, paths, scope_patterns=ITEM_6_SCOPE
        )

        assert CLAIMS_NO_SCOPE in unscoped
        assert CLAIMS_A_RANKING not in unscoped and ADMITS_NO_MATCH not in unscoped

        assert CLAIMS_A_RANKING in matched
        assert CLAIMS_NO_SCOPE not in matched and ADMITS_NO_MATCH not in matched

        assert ADMITS_NO_MATCH in missed
        assert CLAIMS_A_RANKING not in missed and CLAIMS_NO_SCOPE not in missed

    def test_control_a_step_whose_scope_matched_nothing_is_shown_signatures(
        self, create_run_tree
    ):
        """The map's most valuable output, gated behind a tier a create run empties.

        `_rest_lines` is the only tier this item has, and item 6's entire job
        was writing tests for ``tmpl.render``. Its map named nine Python files
        and not one signature among them.
        """
        built = repomap.build_map(
            create_run_tree, _paths(create_run_tree), scope_patterns=ITEM_6_SCOPE
        )

        assert "def render(source, context=...)" in built
        assert "def tokenize(source)" in built
        # Bounded and counted, not dumped: the cap is lower than the focus
        # tier's and what it leaves out is still tallied honestly.
        assert "(+2 more top-level declarations)" in built
        assert len(built) <= repomap.BUDGET_CHARS

    def test_control_the_tail_tier_stays_one_line_when_the_scope_did_match(
        self, create_run_tree
    ):
        """The cost gate on the test above, and it is the reason for the gate.

        Every character is pinned and re-billed per step (SPEC.md §4). When
        the declared-scope tier matched, the files the item is about already
        render in full and the tail is background; enriching it there would
        buy nothing and be paid on every step of every attempt.
        """
        built = repomap.build_map(
            create_run_tree,
            _paths(create_run_tree),
            scope_patterns=("tests/test_loops.py",),
        )

        assert "### In this item's declared scope (1 of 1 shown)" in built
        tail = built[built.index("### Elsewhere in this tree") :]
        assert "`tmpl/renderer.py`" in tail
        assert "def render(source, context=...)" not in tail

    def test_control_sibling_files_are_not_ranked_below_the_whole_tree(
        self, create_run_tree
    ):
        """In-degree cannot see the files this item most needed to imitate.

        Item 6 was writing ``tests/test_properties.py``; its four sibling test
        modules sorted dead last, because a test module is imported by nothing
        and scores zero however relevant it is. They are a separate tier rather
        than a bonus added to the in-degree, so the number "imported by 8"
        still means only what it always meant.
        """
        built = repomap.build_map(
            create_run_tree, _paths(create_run_tree), scope_patterns=ITEM_6_SCOPE
        )

        siblings = built.index("### Beside this item's declared paths")
        elsewhere = built.index("### Elsewhere in this tree")
        assert siblings < elsewhere
        block = built[siblings:elsewhere]
        for module in ("conditionals", "errors", "interpolation", "loops"):
            assert f"`tests/test_{module}.py`" in block
        # No fabricated score: the siblings carry no in-degree mark at all,
        # and the pipeline modules below keep the number they always had.
        assert "(imported by" not in block
        assert "`tmpl/errors.py` (imported by 4)" in built[elsewhere:]

    def test_control_an_unscoped_item_gets_no_sibling_tier(self, create_run_tree):
        """The tier is derived from declared scope and from nothing else."""
        built = repomap.build_map(create_run_tree, _paths(create_run_tree))
        assert "### Beside this item's declared paths" not in built

    def test_a_root_only_pattern_implies_no_sibling_directory(self, create_run_tree):
        """``README.md`` would imply the repository root, which is the tree.

        Item 1 of the same run declared exactly that, and "every file here is
        a sibling" is not a ranking. The header must not promise the tier
        either.
        """
        built = repomap.build_map(
            create_run_tree, _paths(create_run_tree), scope_patterns=("conftest.py",)
        )
        assert ADMITS_NO_MATCH in built
        assert "### Beside this item's declared paths" not in built
        assert "the directories those patterns name" not in built

    def test_control_a_matched_scope_renders_exactly_as_it_did(self, create_run_tree):
        """Item 7's shape: the map doing its job, and the regression risk here.

        A scope that matches ten files, full signatures at the focus tier's own
        cap, honest per-file overflow counts, no sibling tier because a
        directory grant already covers everything under it, and inside budget.
        """
        built = repomap.build_map(
            create_run_tree, _paths(create_run_tree), scope_patterns=ITEM_7_SCOPE
        )

        assert "### In this item's declared scope (9 of 9 shown)" in built
        assert "def render(source, context=...)" in built
        assert "class Token: __init__, __eq__" in built
        # Twelve test functions, ten shown at `MAX_SYMBOLS_PER_FILE`, and the
        # remainder counted rather than dropped.
        assert "def test_loops_case_9()" in built
        assert "def test_loops_case_10()" not in built
        assert "(+2 more top-level declarations)" in built
        assert "### Beside this item's declared paths" not in built
        assert CLAIMS_A_RANKING in built
        assert len(built) <= repomap.BUDGET_CHARS

    def test_control_the_bound_holds_when_the_sibling_tier_is_the_map(self, big_tree):
        """A create-shaped scope over a tree far larger than the budget.

        ``pkg/new_module.py`` matches nothing, so all 398 remaining modules in
        ``pkg/`` become siblings and the tier that has to be cut is the new
        one. What it drops is counted the same way every other tier's is.
        """
        built = repomap.build_map(
            big_tree, _paths(big_tree), scope_patterns=("pkg/new_module.py",)
        )

        assert len(built) <= repomap.BUDGET_CHARS
        assert "### Beside this item's declared paths (same directory, not in its scope) (" in built
        assert " of 400 shown)" in built
        assert "### Not in this map" in built
        assert "of 460 tracked files are not listed above" in built


class TestATreeWithNothingInIt:
    def test_control_a_tree_of_documents_is_not_told_it_is_missing_structure(
        self, frozen_checklist_tree
    ):
        """Items 0 and 1 of run r_4ee74497d0f8, and the sentence they were sent.

        "Do not read the absence of symbols below as an absence of structure in
        the code" is right for a Node or a Rust target and wrong here: on the
        first item of a from-scratch Python build there is no structure, and
        that sentence tells the step there is some it cannot see.
        """
        built = repomap.build_map(
            frozen_checklist_tree,
            _paths(frozen_checklist_tree),
            scope_patterns=("tmpl/", "tmpl/*.py"),
        )

        assert CLAIMS_UNSEEN_STRUCTURE not in built
        assert "**No source code is tracked in this tree.**" in built
        assert len(built) <= repomap.BUDGET_CHARS

    def test_control_a_tree_with_unreadable_code_in_it_keeps_the_caveat(
        self, node_tree
    ):
        """The other direction, without which the fix trades one wrong sentence
        for another.

        ``.ts`` is source this map cannot read, so the warning is exactly
        right and must survive.
        """
        built = repomap.build_map(
            node_tree, _paths(node_tree), scope_patterns=("src/",)
        )

        assert CLAIMS_UNSEEN_STRUCTURE in built
        assert "**No source code is tracked in this tree.**" not in built

    def test_control_an_unrecognised_suffix_counts_as_code_it_could_not_read(
        self, tmp_path
    ):
        """The list is stale the day it is written, so it fails safe.

        Membership downgrades the warning, so an unknown suffix and a file
        with no suffix at all both keep it. Being told to look harder at an
        empty tree costs a sentence; being told a Rust tree is empty costs the
        step its orientation.
        """
        root = tmp_path / "unknown"
        _write(root, "README.md", "# thing\n")
        _write(root, "Makefile", "all:\n\t@true\n")
        _write(root, "src/main.zig", "pub fn main() void {}\n")

        built = repomap.build_map(root, _paths(root), scope_patterns=("nothing/here.py",))

        assert CLAIMS_UNSEEN_STRUCTURE in built
        assert "**No source code is tracked in this tree.**" not in built

    def test_control_a_map_that_is_only_shape_names_its_files(
        self, frozen_checklist_tree
    ):
        """823 characters of a 6000 budget, and it named no file in the tree.

        `_shape_rows` groups by directory, which is right when the grouping is
        summarising a remainder and wrong when it is the entire map: a flat
        tree collapsed to one ``(root)`` row is a map of a repository that
        names nothing in it. Four paths cost about sixty characters.
        """
        built = repomap.build_map(
            frozen_checklist_tree,
            _paths(frozen_checklist_tree),
            scope_patterns=("tmpl/", "tmpl/*.py"),
        )

        assert "`(root)` 4 files" not in built
        for name in ("ASSUMPTIONS.md", "MEMORY.md", "SPEC.md", "checklist.yaml"):
            assert f"- `{name}` (" in built
        # Still counted, and still not claiming files it did not list.
        assert "### Not read for symbols (4 of 4 files shown)" in built
        assert "### Not in this map" not in built

    def test_control_the_grouping_survives_where_it_is_summarising_a_remainder(
        self, create_run_tree
    ):
        """The negative control: naming files is for the map that is only shape.

        Item 6's tree has six documents at the root and nine ranked Python
        files above them. There the section is a remainder and the directory
        row is what it is for.
        """
        built = repomap.build_map(
            create_run_tree, _paths(create_run_tree), scope_patterns=ITEM_6_SCOPE
        )

        assert "shown, by directory)" in built
        assert "`(root)` 6 files" in built


# ---------------------------------------------------------------------------
# 5. It is reached: from `loop.run_item`, into a real step's rendered prompt
# ---------------------------------------------------------------------------


def _git(root, *args):
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    ).stdout


@pytest.fixture
def run_root(python_tree):
    _git(python_tree, "init", "-q")
    _git(python_tree, "config", "user.name", "repomap-test")
    _git(python_tree, "config", "user.email", "repomap-test@example.invalid")
    _git(python_tree, "config", "commit.gpgsign", "false")
    _git(python_tree, "add", "-A")
    _git(python_tree, "commit", "-q", "-m", "initial")
    return python_tree


@pytest.fixture
def db(tmp_path):
    state = tmp_path / "state"
    conn = open_db(state)
    with conn:
        conn.execute(
            "INSERT INTO run (id, prompt, mode, goal, disposition, backend, model,"
            " started_at) VALUES (?, 'p', 'closed', 'teach the parser about ranges',"
            " 'create', 'faux', 'faux-1', ?)",
            (RUN_ID, NOW),
        )
    yield conn, events_path(state)
    conn.close()


def _mk_item(conn, *, patterns=()):
    with conn:
        conn.execute(
            "INSERT INTO item (id, run_id, ordinal, statement, kind, owner, state,"
            " consecutive_failures, frozen, created_at)"
            " VALUES (?, ?, 0, 'extend the filter parser', 'build', 'agent',"
            " 'ready', 0, 0, ?)",
            (ITEM, RUN_ID, NOW),
        )
        conn.execute(
            "INSERT INTO verify_cmd (id, item_id, command, timeout_s)"
            " VALUES (?, ?, 'test -f out.txt', 60)",
            (f"v_{ITEM}_0", ITEM),
        )
        for pattern in patterns:
            conn.execute(
                "INSERT INTO item_scope (item_id, pattern) VALUES (?, ?)",
                (ITEM, pattern),
            )
        conn.execute("UPDATE item SET frozen = 1")


class RecordingExecutor:
    """Keeps every rendered prompt, which is the whole of what a step sees."""

    def __init__(self):
        self.prompts: dict[str, str] = {}

    def run_step(self, item_id, worktree, step_payload):
        self.prompts[step_payload.step] = step_payload.render()
        if step_payload.step == "EXECUTE":
            (worktree / "out.txt").write_text("built\n", encoding="utf-8")
        return StepResult(
            text=f"{step_payload.step} done",
            tool_calls=0,
            requeries=0,
            transport_retries=0,
            usages=(),
        )


class TestItIsReached:
    def test_prepare_and_execute_prompts_carry_the_map_of_the_real_tree(
        self, db, run_root
    ):
        conn, path = db
        _mk_item(conn, patterns=("filters/parse.py",))
        executor = RecordingExecutor()

        state = run_item(
            conn, path, ITEM, backend=None, root=run_root, now=NOW, executor=executor
        )

        assert state == "done"
        for step in ("PREPARE", "EXECUTE"):
            prompt = executor.prompts[step]
            assert "## Repository map" in prompt, f"{step} was sent no map"
            assert "### In this item's declared scope (1 of 1 shown)" in prompt
            # The real tree, ranked: the declared file in full, its imports
            # separated from its importers.
            assert "class Parser: parse, _peek" in prompt
            assert "`filters/lexer.py`" in prompt
            assert "`cli.py`" in prompt

    def test_control_commit_is_not_billed_for_a_map_it_cannot_use(self, db, run_root):
        """COMMIT has no tools and the work is already written and applied.

        The control that keeps the budget arithmetic in `repomap.BUDGET_CHARS`
        true: it is costed at two steps an attempt, not three.
        """
        conn, path = db
        _mk_item(conn, patterns=("filters/parse.py",))
        executor = RecordingExecutor()

        run_item(
            conn, path, ITEM, backend=None, root=run_root, now=NOW, executor=executor
        )

        assert "## Repository map" not in executor.prompts["COMMIT"]

    def test_control_an_item_with_no_declared_scope_still_gets_a_map(
        self, db, run_root
    ):
        conn, path = db
        _mk_item(conn)
        executor = RecordingExecutor()

        run_item(
            conn, path, ITEM, backend=None, root=run_root, now=NOW, executor=executor
        )

        prompt = executor.prompts["PREPARE"]
        assert "## Repository map" in prompt
        assert "This item declared no scope" in prompt

    def test_control_the_map_is_pinned_not_carried(self, db, run_root):
        """§4's exempt set, not the one condensable field.

        `carry` is where a map would most naturally have gone: it already held
        "repo orientation for PREPARE". Two things follow from it being
        elsewhere, and both are asserted rather than described. EXECUTE's carry
        is PREPARE's note, so a map in `carry` would never reach the step that
        writes the code; and `carry` is condensable, so §4's exemption would not
        cover it.
        """
        conn, path = db
        _mk_item(conn, patterns=("filters/parse.py",))
        executor = RecordingExecutor()

        run_item(
            conn, path, ITEM, backend=None, root=run_root, now=NOW, executor=executor
        )

        rendered = executor.prompts["EXECUTE"]
        assert "## Repository map" in rendered
        # EXECUTE's carry is PREPARE's returned note and nothing else, so the
        # map in this prompt cannot have arrived through `carry`.
        assert "## EXECUTE input\nPREPARE done" in rendered

    def test_control_a_payload_built_without_a_map_renders_as_it_always_did(self):
        """Every construction site that predates the field keeps its wording.

        The default is ``""`` and the block is empty for it, so the prompt-lock
        tests elsewhere in this suite are pinning the same string they were.
        """
        pinned = payload.PinnedContext(
            goal="g",
            item_id="i_1",
            statement="s",
            state="ready",
            verify_commands=("true",),
            blocked=(),
        )
        assert pinned.repo_map == ""
        for step in payload.STEPS:
            assert "Repository map" not in payload.assemble_payload(
                step, pinned, carry="c"
            ).render()


class TestFocusPatterns:
    """The ranking signal the harness has and aider does not: `item_scope`."""

    def test_the_items_declared_patterns_are_the_focus(self, db):
        conn, _ = db
        _mk_item(conn, patterns=("filters/parse.py", "filters/lexer.py"))

        assert repomap.focus_patterns(conn, ITEM) == (
            "filters/parse.py",
            "filters/lexer.py",
        )

    def test_control_an_item_with_no_scope_rows_focuses_on_nothing(self, db):
        conn, _ = db
        _mk_item(conn)

        assert repomap.focus_patterns(conn, ITEM) == ()

    def test_a_part_confined_item_focuses_on_its_part_directory(self, db):
        """The one place it may write is its scope, declared or not.

        `isolation.part_pathspec` is where a parallel inquiry item's output
        goes, and an item shown a map that ranked the whole tree ahead of its
        own directory would be ranked away from the only files it can change.
        """
        conn, _ = db
        _mk_item(conn)
        with conn:
            conn.execute("UPDATE item SET frozen = 0")
            conn.execute(
                "UPDATE item SET parallel = 1, kind = 'inquiry' WHERE id = ?", (ITEM,)
            )
            conn.execute("UPDATE item SET frozen = 1")

        assert repomap.focus_patterns(conn, ITEM) == (f"parts/{ITEM}/",)


class TestTrackedFiles:
    def test_control_tracked_files_are_raw_paths_not_quoted_ones(self, run_root):
        """``-z``, so a non-ASCII name is a path that can be opened.

        Without it `git ls-files` hands back ``"caf\\303\\251.py"``, quotes
        and octal escapes included, and every such file in the map would be
        listed under a name that is not its name and read as missing.
        """
        awkward = "filters/café.py"
        (run_root / awkward).write_text('"""Accented."""\n', encoding="utf-8")
        _git(run_root, "add", "-A")
        _git(run_root, "commit", "-q", "-m", "accented")

        listed = repo.tracked_files(run_root)

        assert awkward in listed
        assert list(listed) == sorted(listed)
        assert not any(name.startswith('"') for name in listed)
