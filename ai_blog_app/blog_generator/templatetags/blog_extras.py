from django import template

from ..rendering import render_article_html

register = template.Library()


@register.filter
def markdown(text):
    """Render article text as sanitized HTML (see rendering.render_article_html)."""
    return render_article_html(text or "")
