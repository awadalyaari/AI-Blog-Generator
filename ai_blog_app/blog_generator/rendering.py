"""Presentation helpers: turning stored article text into safe HTML."""

import markdown
from django.utils.html import escape
from django.utils.safestring import mark_safe

# Markdown extensions that keep the generated articles readable.
MARKDOWN_EXTENSIONS = ["fenced_code", "tables"]


def render_article_html(text: str) -> str:
    """Render article text as HTML, safe to inject into a page.

    The text is HTML-escaped *before* Markdown conversion, so raw HTML produced
    by the LLM (or injected via the transcript) is displayed as text rather than
    executed — only Markdown syntax is interpreted.
    """
    if not text:
        return ""
    return mark_safe(markdown.markdown(escape(text), extensions=MARKDOWN_EXTENSIONS))
