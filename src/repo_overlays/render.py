"""Mustache {{>partial}} rendering with cross-source resolution and drift detection."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Literal

import chevron

from .events import record
from .sources import SourceStack, SourceConfig


RenderStatus = Literal["ok", "diverged", "unchanged", "invalid"]


class _PartialLoader:
    """Resolves {{>ref}} partial names to text across the source stack."""

    def __init__(self, stack: SourceStack, requesting: SourceConfig | None) -> None:
        self._stack = stack
        self._requesting = requesting

    def get(self, name: str) -> str:
        path = self._stack.resolve_partial(name, self._requesting)
        return path.read_text()


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def resolve_template_text(
    src: Path,
    stack: SourceStack,
    requesting: SourceConfig | None = None,
) -> str:
    """Resolve a template's partials to text, without data rendering.

    The tags stay intact, which is what the status lint needs; see
    :func:`render_text` for the full render.
    """
    loader = _PartialLoader(stack, requesting)
    return _resolve_partials(src.read_text(), loader)


def render_text(
    src: Path,
    stack: SourceStack,
    requesting: SourceConfig | None = None,
    key: str | None = None,
) -> str:
    """Resolve a template to the exact text a render would write.

    Pure (no filesystem writes); used for content hashing in the manifest so
    an apply can tell whether a live file is current without re-rendering.

    *key* gates variable rendering: only a key carrying a ``data.toml`` gets
    Mustache variables and sections (chevron over the partial-resolved text).
    Without one, only comments and delimiter changes render (see
    :func:`_strip_comments`), and ``{{variable}}``/``{{#section}}`` stay
    verbatim.
    """
    text = resolve_template_text(src, stack, requesting)
    data = stack.data_for_key(key, requesting) if key is not None else None
    if data is not None:
        return chevron.render(text, data, partials_path="", partials_dict={})
    return _strip_comments(text)


def render_bytes(
    src: Path,
    stack: SourceStack,
    requesting: SourceConfig | None = None,
    key: str | None = None,
) -> bytes:
    """UTF-8 encoding of :func:`render_text`."""
    return render_text(src, stack, requesting, key).encode()


def render_hash(
    src: Path,
    stack: SourceStack,
    requesting: SourceConfig | None = None,
    key: str | None = None,
) -> str:
    """SHA-256 of the render output for *src* (see render_bytes)."""
    return _sha256(render_bytes(src, stack, requesting, key))


#: Every tag a data-active template can contain. Plain refs (group 2 with an
#: empty group 1) are the ones the status lint checks against the data.
_TAG_RE = re.compile(r"(?<!\{)\{\{([#^/&!>]?)\s*([\w.]+?)\s*\}\}")


def lint_data_refs(text: str, data: dict) -> list[str]:
    """Return plain-variable refs in *text* that resolve against no data key.

    Section context is tracked like chevron's context stack: a ref resolves
    against the innermost open section's item, falling back to the root data
    (Mustache stack lookup). ``{{.}}``, triple-stache, partials, comments and
    delimiter changes are exempt. Best-effort by design: the daily digest eats
    the output, so a false positive costs more than a missed typo.
    """
    unknown: list[str] = []
    sections: list[dict | None] = []  # context node per open section, or None

    def section_node(name: str) -> dict | None:
        node = data.get(name)
        if isinstance(node, list) and node:
            node = node[0]
        return node if isinstance(node, dict) else None

    def resolves(node: dict | None, name: str) -> bool:
        if node is None:
            return False
        for segment in name.split("."):
            if isinstance(node, dict) and segment in node:
                node = node[segment]
            else:
                return False
        return True

    def known(name: str) -> bool:
        if name == ".":
            return True
        for node in reversed(sections):
            if resolves(node, name):
                return True
        return resolves(data, name)

    for m in _TAG_RE.finditer(text):
        kind, name = m.group(1), m.group(2)
        if kind in ("#", "^"):
            sections.append(section_node(name))
        elif kind == "/":
            if sections:
                sections.pop()
        elif kind in ("", "&"):
            if not known(name):
                unknown.append(name)
    return unknown


def render_template(
    src: Path,
    rendered_dest: Path,
    stack: SourceStack,
    requesting: SourceConfig | None = None,
    live_dest: Path | None = None,
    key: str | None = None,
) -> RenderStatus:
    """Render a *.mo template to rendered_dest; detect drift against live_dest.

    Args:
        src: Source .mo file.
        rendered_dest: Where to write the rendered output (in _rendered/).
        stack: Source stack for partial resolution.
        requesting: Source that owns the template (for privacy checks).
        live_dest: The live symlink target; used for drift detection.
        key: Overlay key; gates data-driven rendering (see render_bytes).

    Returns:
        "ok"       — rendered and written (first render or re-render of unchanged live file).
        "unchanged" — rendered content identical to what was already at rendered_dest.
        "diverged"  — live file has been externally modified; .proposed written.
        "invalid"   — a *.json.mo rendered to unparseable JSON; nothing written.
    """
    rendered_bytes = render_bytes(src, stack, requesting, key)

    # A template that produces a *.json destination must render to parseable
    # JSON, or the harness reading the live file breaks (dirge would fall back
    # to its Exa default, omp/pi to no servers). Refuse to write anything —
    # the previous render stays live and last-good — and record the event so
    # `repo-overlay status` and the drift digest can surface it.
    if rendered_dest.suffix == ".json":
        try:
            json.loads(rendered_bytes)
        except ValueError as e:
            print(f"  invalid-json: {rendered_dest}: {e}", file=sys.stderr)
            record("invalid-json", str(rendered_dest))
            return "invalid"

    rendered_dest.parent.mkdir(parents=True, exist_ok=True)

    # Drift detection: compare against the live file (not the previous render).
    if live_dest is not None and live_dest.exists() and not live_dest.is_symlink():
        live_bytes = live_dest.read_bytes()
        live_hash = _sha256(live_bytes)

        # Check if live file has diverged from a prior render at rendered_dest.
        prior_render_hash = (
            _sha256(rendered_dest.read_bytes()) if rendered_dest.exists() else None
        )
        if prior_render_hash is not None and live_hash != prior_render_hash:
            # Live file was edited after the last render → diverged.
            mark_diverged(live_dest, rendered_bytes, live_hash)
            return "diverged"

    # First render or re-render.
    if rendered_dest.exists() and _sha256(rendered_dest.read_bytes()) == _sha256(rendered_bytes):
        return "unchanged"

    rendered_dest.write_bytes(rendered_bytes)
    return "ok"


def mark_diverged(live: Path, proposed: bytes, live_hash: str) -> None:
    """Keep an edited *live* file and put the fresh content beside it.

    Writes `<live>.proposed` and a `.divergent` marker holding the live
    hash, then notifies: the three things `repo-overlay promote` and
    `status` read. Shared by rendered links and by copies.
    """
    live.with_suffix(live.suffix + ".proposed").write_bytes(proposed)
    (live.parent / ".divergent").write_text(live_hash)
    _notify(live)


_PARTIAL_RE = re.compile(r"\{\{>\s*(.+?)\s*\}\}")


def _resolve_partials(template: str, loader: _PartialLoader) -> str:
    """Recursively resolve {{>ref}} partials using loader."""

    def _replace(m: re.Match) -> str:
        partial_content = loader.get(m.group(1))
        return _resolve_partials(partial_content, loader)

    return _PARTIAL_RE.sub(_replace, template)


def _strip_comments(text: str) -> str:
    """Remove Mustache comment and set-delimiter tags; keep every other byte.

    The tag rules are chevron's, so a key gains or loses a ``data.toml``
    without a comment changing meaning: the sigil follows the opening
    delimiter directly (``{{ !x}}`` is no comment), a comment may span lines,
    and ``{{=<% %>=}}`` switches the delimiters until the next such tag. A
    tag alone on its line (whitespace aside) takes the whole line with it,
    newline included; any other takes only itself. An unclosed tag stays text.
    """
    otag, ctag = "{{", "}}"
    out: list[str] = []
    kept = 0  # text[kept:start] is still to be copied
    pos = 0
    while (start := text.find(otag, pos)) != -1:
        body = start + len(otag)
        sigil = text[body : body + 1]
        end = text.find(ctag, body + 1) if sigil in ("!", "=") else -1
        if end == -1:
            pos = body
            continue
        delims = None
        if sigil == "=":
            inner = text[body + 1 : end]
            delims = inner[:-1].split()
            if not inner.endswith("=") or len(delims) != 2:
                pos = body
                continue
        stop = end + len(ctag)
        line_start = text.rfind("\n", 0, start) + 1
        newline = text.find("\n", stop)
        line_end = len(text) if newline == -1 else newline + 1
        if not text[line_start:start].strip() and not text[stop:line_end].strip():
            start, stop = line_start, line_end
        out.append(text[kept:start])
        kept = pos = stop
        if delims is not None:
            otag, ctag = delims
    out.append(text[kept:])
    return "".join(out)


def _notify(path: Path) -> None:
    """Raise a desktop notification for drift, and record it.

    Desktop notifications are ephemeral and the interactive apply that emitted
    one may have scrolled away in a terminal nobody is watching, so every
    notification is also appended to a log: "what was that notification?" has
    to be answerable afterwards.
    """
    if os.environ.get("REPO_OVERLAYS_NO_NOTIFY"):
        # Test runs (and any batch/CI use) must not raise desktop notifications
        # on a real session: a drift fixture is not a drift.
        return

    record("drift", str(path))

    try:
        subprocess.run(
            ["notify-send", "-u", "normal", "repo-overlays drift", str(path)],
            check=False,
            capture_output=True,
        )
    except FileNotFoundError:
        pass
