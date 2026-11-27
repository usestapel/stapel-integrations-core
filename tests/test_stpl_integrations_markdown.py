from stapel_integrations_core.stpl_integrations_markdown import escape, parse, parse_inline, safe_href


def kinds(source):
    return [b[0] for b in parse(source)]


def links(nodes):
    return [m[1] for n in nodes if n[0] == "text" for m in n[2] if isinstance(m, tuple)]


def test_fence_with_attributes_does_not_swallow_the_document():
    source = '```python title="a.py"\nx = 1\n```\n\n## After\n\ntext'
    assert kinds(source) == ["code", "heading", "paragraph"]
    assert parse(source)[0] == ("code", "python", "x = 1")


def test_urls_with_parentheses_stay_whole():
    url = "https://en.wikipedia.org/wiki/A_(b)"
    assert links(parse_inline(f"[w]({url})")) == [url]
    assert links(parse_inline(f"see {url}.")) == [url]
    assert links(parse_inline("(see https://example.com/a)")) == ["https://example.com/a"]


def test_dangerous_schemes():
    assert not safe_href("javascript:alert(1)") and not safe_href("data:text/html,x")


def test_escaped_text_is_literal():
    nodes = parse_inline(escape("use *stars* | [a](b) # `x`"))
    assert [n[2] for n in nodes] == [()] and nodes[0][1] == "use *stars* | [a](b) # `x`"


def test_blocks():
    assert kinds("# h\n\np\n\n- a\n\n> q\n\n---\n\n|a|\n|---|\n|b|") == [
        "heading", "paragraph", "list", "quote", "rule", "table"]
