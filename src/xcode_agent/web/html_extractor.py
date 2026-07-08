from __future__ import annotations

import re
from html import unescape
from html.parser import HTMLParser


class ReadableHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.title_parts: list[str] = []
        self._ignore_depth = 0
        self._in_title = False

    def handle_starttag(self, tag: str, attrs) -> None:
        lowered = tag.lower()
        if lowered in {"script", "style", "noscript", "svg", "nav", "footer"}:
            self._ignore_depth += 1
            return
        if lowered == "title":
            self._in_title = True
        if lowered in {"p", "div", "section", "article", "br", "li", "h1", "h2", "h3", "h4"}:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        lowered = tag.lower()
        if (
            lowered in {"script", "style", "noscript", "svg", "nav", "footer"}
            and self._ignore_depth
        ):
            self._ignore_depth -= 1
            return
        if lowered == "title":
            self._in_title = False
        if lowered in {"p", "div", "section", "article", "li", "h1", "h2", "h3", "h4"}:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._ignore_depth:
            return
        if self._in_title:
            self.title_parts.append(data)
            return
        self.parts.append(data)

    def result(self) -> tuple[str, str]:
        title = _clean_text(" ".join(self.title_parts))
        text = _clean_text(" ".join(self.parts))
        return title, text


def html_to_text(html: str) -> tuple[str, str]:
    parser = ReadableHTMLParser()
    parser.feed(html)
    return parser.result()


def plain_text(value: str) -> str:
    return _clean_text(value)


def _clean_text(value: str) -> str:
    value = unescape(value)
    value = re.sub(r"[ \t\r\f\v]+", " ", value)
    value = re.sub(r"\n\s+", "\n", value)
    value = re.sub(r"\n{3,}", "\n\n", value)
    return value.strip()
