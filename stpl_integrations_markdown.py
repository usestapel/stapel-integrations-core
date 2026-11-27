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

from .stpl_integrations_net import RejectedError

#: Longer input is refused: a long transcript is a fraction of this.
MAX_INPUT = 600_000
#: Deeper quotes and lists are kept as plain text.
MAX_DEPTH = 12

_ESCAPABLE = "\\`*_{}[]()#+-.!|~>"
_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_ITEM = re.compile(r"^(\s*)([-*+]|\d{1,9}[.)])\s+(.*)$")
_TASK = re.compile(r"^\[([ xX])\]\s+(.*)$")
# One pass over the rest of the line: no two parts can match the same text.
_FENCE = re.compile(r"^\s{0,8}```([^`]*)$")
_LANGUAGE = re.compile(r"[\w+#.-]*")
_RULE = re.compile(r"^\s*(?:-{3,}|\*{3,}|_{3,})\s*$")
_BARE_URL = (r"https?://(?:[^\s<>()\[\]\"']|\([^\s<>()\[\]\"']{0,200}\))*"
             r"(?:[^\s<>()\[\]\"'.,;:!?\\]|\([^\s<>()\[\]\"']{0,200}\))")
# Every run is bounded and a link label holds no bare bracket, so a line of
# thousands of openers cannot make the scan quadratic in the line's length.
_INLINE = re.compile(
    r"(?P<escape>\\[\\`*_{}\[\]()#+\-.!|~>])"
    r"|(?P<code>`(?P<code_text>[^`]{1,1000})`)"
    r"|(?P<link>\[(?P<link_text>(?:\\.|[^\]\[\\]){1,500})\]"
    r"\((?P<href>(?:[^()\s]|\([^()\s]{0,200}\)){1,2000})\))"
    r"|(?P<strong>\*\*(?=\S)(?P<strong_text>.{1,300}?)(?<=\S)\*\*)"
    r"|(?P<strike>~~(?=\S)(?P<strike_text>.{1,300}?)(?<=\S)~~)"
    r"|(?P<em>(?<![\w*])\*(?=[^\s*])(?P<em_text>.{1,300}?)(?<=[^\s*\\])\*(?![\w*]))"
    rf"|(?P<url>{_BARE_URL})"
)
_URL_SPLIT = re.compile(f"({_BARE_URL})")
_NAMES_A_SITE = re.compile(
    r"^(?:https?://\S+|(?:www\.)?(?:[\w-]+\.)+[a-z]{2,24}(?:[/?#]\S*)?)$", re.IGNORECASE)


def _is_table_separator(line: str) -> bool:
    stripped = line.strip()
    return "-" in stripped and not stripped.strip("|:- \t")


def _host(url: str) -> str:
    if "://" not in url:
        url = "https://" + url
    try:
        return (urlsplit(url).hostname or "").lower().removeprefix("www.")
    except ValueError:
        return ""


def misleading(label: str, href: str) -> bool:
    """True when *label* reads as an address of another site than *href*."""
    label = label.strip()
    return bool(_NAMES_A_SITE.match(label)) and _host(label) != _host(href)


def escape(text: str) -> str:
    """Make *text* literal. Bare web addresses stay links, and stay intact."""
    pieces = _URL_SPLIT.split(text)
    return "".join(
        piece if index % 2 else "".join("\\" + c if c in _ESCAPABLE else c for c in piece)
        for index, piece in enumerate(pieces)
    )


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
                inner = parse_inline(label, marks + (("link", href),))
                if misleading("".join(n[1] for n in inner if n[0] == "text"), href):
                    # Show where it really goes.
                    inner = [("text", href, marks + (("link", href),))]
                nodes.extend(inner)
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


def _parse_list(lines: list, start: int, level: int = 0) -> tuple:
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
        if depth > indent and level < MAX_DEPTH:
            child, index = _parse_list(lines, index, level + 1)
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


def parse(markdown: str, _level: int = 0) -> list:
    """Block nodes of *markdown*."""
    if len(markdown or "") > MAX_INPUT:
        raise RejectedError(f"the text is longer than {MAX_INPUT} characters")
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
            language = _LANGUAGE.match(fence.group(1).strip()).group(0)
            blocks.append(("code", language, "\n".join(code)))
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
        if line.startswith(">") and _level < MAX_DEPTH:
            flush()
            quoted: list = []
            while index < len(lines) and lines[index].startswith(">"):
                quoted.append(lines[index][1:].removeprefix(" "))
                index += 1
            blocks.append(("quote", parse("\n".join(quoted), _level + 1)))
            continue
        if (line.lstrip().startswith("|") and index + 1 < len(lines)
                and _is_table_separator(lines[index + 1])):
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
