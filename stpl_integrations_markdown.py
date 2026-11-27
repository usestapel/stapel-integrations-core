"""The Markdown subset both writers understand, parsed into a small tree.

Integrations render it into their own format (ADF, Confluence storage,
Slack mrkdwn, HTML). Headings,
paragraphs, bullet / numbered / task lists (nested by indentation), fenced
code, quotes, rules, pipe tables; inline bold, italic, strike, code and
links. There is **no raw HTML**: markup in the input is shown as text.

Text that must not be read as Markdown (a transcript line) goes through
:func:`escape` first, or into a fenced block.

Nodes are tuples — blocks: ``("heading", level, inline)``,
``("paragraph", inline)``, ``("list", kind, items)`` with
``kind in {"bullet", "ordered", "task"}`` and
``items = [(inline, done, children_blocks)]``, ``("code", language, text)``,
``("quote", blocks)``, ``("rule",)``, ``("table", header, rows)``.
Inline: ``("text", value, marks)`` and ``("break",)``, where ``marks`` is a
tuple of ``"strong" | "em" | "strike" | "code" | ("link", href)``.
"""
from __future__ import annotations

import re
from urllib.parse import urlsplit

_ESCAPABLE = "\\`*_{}[]()#+-.!|~>"
_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_ITEM = re.compile(r"^(\s*)([-*+]|\d{1,9}[.)])\s+(.*)$")
_TASK = re.compile(r"^\[([ xX])\]\s+(.*)$")
# Only the first word is the language; the rest of the line is ignored.
_FENCE = re.compile(r"^\s*```\s*([\w+#.-]*)[^`]*$")
_RULE = re.compile(r"^\s*(?:-{3,}|\*{3,}|_{3,})\s*$")
_TABLE_SEPARATOR = re.compile(r"^\s*\|?[\s:|-]*-[\s:|-]*\|?\s*$")
_INLINE = re.compile(
    r"(?P<escape>\\[\\`*_{}\[\]()#+\-.!|~>])"
    r"|(?P<code>`(?P<code_text>[^`]+)`)"
    r"|(?P<link>\[(?P<link_text>(?:\\.|[^\]\\])+)\]\((?P<href>(?:[^()\s]|\([^()\s]*\))+)\))"
    r"|(?P<strong>\*\*(?=\S)(?P<strong_text>.+?)(?<=\S)\*\*)"
    r"|(?P<strike>~~(?=\S)(?P<strike_text>.+?)(?<=\S)~~)"
    r"|(?P<em>(?<![\w*])\*(?=[^\s*])(?P<em_text>.+?)(?<=[^\s*\\])\*(?![\w*]))"
    r"|(?P<url>https?://(?:[^\s<>()\[\]\"']|\([^\s<>()\[\]\"']*\))*"
    r"(?:[^\s<>()\[\]\"'.,;:!?]|\([^\s<>()\[\]\"']*\)))"
)


def escape(text: str) -> str:
    """Backslash-escape *text* so that every character is literal."""
    escaped = "".join("\\" + c if c in _ESCAPABLE else c for c in text)
    # A bare URL stays a link; escaping its punctuation would break it.
    return escaped


def safe_href(href: str) -> bool:
    """Only web and mail links survive; ``javascript:`` and friends do not."""
    try:
        scheme = urlsplit(href).scheme.lower()
    except ValueError:
        return False
    return scheme in ("http", "https", "mailto")


def parse_inline(text: str, marks: tuple = ()) -> list:
    nodes: list = []

    def plain(value: str, own: tuple = ()) -> None:
        if not value:
            return
        wanted = marks + own
        if nodes and nodes[-1][0] == "text" and nodes[-1][2] == wanted:
            nodes[-1] = ("text", nodes[-1][1] + value, wanted)
        else:
            nodes.append(("text", value, wanted))

    position = 0
    for match in _INLINE.finditer(text):
        plain(text[position:match.start()])
        position = match.end()
        kind = match.lastgroup
        if kind == "escape":
            plain(match.group("escape")[1])
        elif kind == "code":
            plain(match.group("code_text"), ("code",))
        elif kind == "link":
            href = match.group("href")
            label = match.group("link_text")
            if safe_href(href):
                nodes.extend(parse_inline(label, marks + (("link", href),)))
            else:
                plain(match.group("link"))
        elif kind == "url":
            url = match.group("url")
            plain(url, (("link", url),))
        else:
            nodes.extend(parse_inline(match.group(f"{kind}_text"), marks + (kind,)))
    plain(text[position:])
    return nodes


def _cells(line: str) -> list:
    stripped = line.strip().strip("|")
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", stripped)]


def _parse_list(lines: list, start: int) -> tuple:
    """One list starting at ``lines[start]``; deeper items become children."""
    first = _ITEM.match(lines[start])
    indent = len(first.group(1))
    ordered = first.group(2)[0].isdigit()
    kind = "ordered" if ordered else ("task" if _TASK.match(first.group(3)) else "bullet")
    items: list = []
    index = start
    while index < len(lines):
        match = _ITEM.match(lines[index])
        if not match:
            break
        depth = len(match.group(1))
        if depth < indent:
            break
        if depth > indent:
            child, index = _parse_list(lines, index)
            items[-1][2].append(child)
            continue
        body = match.group(3)
        task = _TASK.match(body)
        item_kind = "ordered" if match.group(2)[0].isdigit() else ("task" if task else "bullet")
        if item_kind != kind:
            break
        done = bool(task) and task.group(1).lower() == "x"
        items.append((parse_inline(task.group(2) if task else body), done, []))
        index += 1
    return ("list", kind, items), index


def parse(markdown: str) -> list:
    """Block nodes of *markdown*."""
    lines = (markdown or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks: list = []
    paragraph: list = []

    def flush() -> None:
        if not paragraph:
            return
        inline: list = []
        for number, line in enumerate(paragraph):
            if number:
                inline.append(("break",))
            inline.extend(parse_inline(line))
        blocks.append(("paragraph", inline))
        paragraph.clear()

    index = 0
    while index < len(lines):
        line = lines[index]
        fence = _FENCE.match(line)
        if fence:
            flush()
            index += 1
            code: list = []
            while index < len(lines) and not lines[index].strip().startswith("```"):
                code.append(lines[index])
                index += 1
            blocks.append(("code", fence.group(1), "\n".join(code)))
            index += 1
            continue
        if not line.strip():
            flush()
            index += 1
            continue
        heading = _HEADING.match(line)
        if heading:
            flush()
            blocks.append(("heading", len(heading.group(1)), parse_inline(heading.group(2).strip())))
            index += 1
            continue
        if _RULE.match(line):
            flush()
            blocks.append(("rule",))
            index += 1
            continue
        if line.startswith(">"):
            flush()
            quoted: list = []
            while index < len(lines) and lines[index].startswith(">"):
                quoted.append(lines[index][1:].removeprefix(" "))
                index += 1
            blocks.append(("quote", parse("\n".join(quoted))))
            continue
        if (line.lstrip().startswith("|") and index + 1 < len(lines)
                and _TABLE_SEPARATOR.match(lines[index + 1])):
            flush()
            header = [parse_inline(c) for c in _cells(line)]
            index += 2
            rows: list = []
            while index < len(lines) and lines[index].lstrip().startswith("|"):
                cells = _cells(lines[index])[: len(header)]
                cells += [""] * (len(header) - len(cells))
                rows.append([parse_inline(c) for c in cells])
                index += 1
            blocks.append(("table", header, rows))
            continue
        if _ITEM.match(line):
            flush()
            block, index = _parse_list(lines, index)
            blocks.append(block)
            continue
        paragraph.append(line.strip())
        index += 1
    flush()
    return blocks


__all__ = ["escape", "parse", "parse_inline", "safe_href"]
