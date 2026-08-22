"""Generate privacy/terms PDF from legal HTML body (fallback when no uploaded file)."""

from __future__ import annotations

import io
import re

from django.template.loader import render_to_string
from django.utils.html import strip_tags

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

from .exports import _thai_font


def _escape_pdf(text: str) -> str:
    return (
        (text or '')
        .replace('&', '&amp;')
        .replace('<', '&lt;')
        .replace('>', '&gt;')
    )


def _html_body_to_blocks(html: str) -> list[tuple[str, str]]:
    """Split legal HTML into (heading, body) blocks."""
    html = re.sub(r'<h2[^>]*>(.*?)</h2>', r'@@H2@@\1@@/H2@@', html, flags=re.I | re.S)
    html = re.sub(r'<li[^>]*>', '• ', html, flags=re.I)
    html = html.replace('</li>', '\n')
    html = re.sub(r'<br\s*/?>', '\n', html, flags=re.I)
    plain = strip_tags(html)
    plain = re.sub(r'\n{3,}', '\n\n', plain).strip()
    blocks: list[tuple[str, str]] = []
    title = ''
    meta = ''
    if '@@H2@@' not in plain:
        return [('', plain)]
    pre, rest = plain.split('@@H2@@', 1)
    pre = pre.strip()
    if pre:
        lines = [ln.strip() for ln in pre.splitlines() if ln.strip()]
        if lines:
            title = lines[0]
            meta = '\n'.join(lines[1:])
    chunks = rest.split('@@H2@@')
    for chunk in chunks:
        if '@@/H2@@' not in chunk:
            continue
        heading, body = chunk.split('@@/H2@@', 1)
        blocks.append((heading.strip(), body.strip()))
    if title:
        blocks.insert(0, ('', f'{title}\n{meta}'.strip()))
    return blocks


def _build_pdf_from_html(html: str, *, doc_title: str) -> bytes:
    regular, bold = _thai_font()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=doc_title,
    )
    title_style = ParagraphStyle(
        'LegalTitle', fontName=bold, fontSize=14, leading=18, spaceAfter=6,
    )
    meta_style = ParagraphStyle(
        'LegalMeta', fontName=regular, fontSize=9, leading=12, textColor='#444444', spaceAfter=10,
    )
    h_style = ParagraphStyle(
        'LegalH', fontName=bold, fontSize=11, leading=14, spaceBefore=8, spaceAfter=4,
    )
    body_style = ParagraphStyle(
        'LegalBody', fontName=regular, fontSize=10, leading=14, spaceAfter=4,
    )
    story = []
    for heading, body in _html_body_to_blocks(html):
        if not heading and body:
            lines = [ln.strip() for ln in body.splitlines() if ln.strip()]
            if lines:
                story.append(Paragraph(_escape_pdf(lines[0]), title_style))
            if len(lines) > 1:
                story.append(Paragraph(_escape_pdf('\n'.join(lines[1:])).replace('\n', '<br/>'), meta_style))
            continue
        if heading:
            story.append(Paragraph(_escape_pdf(heading), h_style))
        if body:
            story.append(
                Paragraph(_escape_pdf(body).replace('\n', '<br/>'), body_style)
            )
    doc.build(story)
    return buf.getvalue()


def _build_pdf(*, html_template: str, context: dict, doc_title: str) -> bytes:
    html = render_to_string(html_template, context)
    return _build_pdf_from_html(html, doc_title=doc_title)


def build_manual_pdpa_pdf() -> bytes:
    """PDF from manual_pdpa.html main sections."""
    from django.conf import settings

    path = settings.BASE_DIR / 'manual_pdpa.html'
    if not path.is_file():
        raise FileNotFoundError('manual_pdpa.html not found')
    html = path.read_text(encoding='utf-8')
    main = re.search(r'<main>(.*?)</main>', html, flags=re.I | re.S)
    if not main:
        raise ValueError('manual_pdpa.html: missing <main>')
    header = re.search(r'<header>(.*?)</header>', html, flags=re.I | re.S)
    prefix = ''
    if header:
        h1 = re.search(r'<h1[^>]*>(.*?)</h1>', header.group(1), flags=re.I | re.S)
        intro = re.search(r'<p[^>]*>(.*?)</p>', header.group(1), flags=re.I | re.S)
        if h1:
            prefix += f'<h2>{strip_tags(h1.group(1)).strip()}</h2>'
        if intro:
            prefix += f'<p>{strip_tags(intro.group(1)).strip()}</p>'
    return _build_pdf_from_html(prefix + main.group(1), doc_title='Biz-Flow PDPA Manual')


def build_privacy_pdf(context: dict) -> bytes:
    return _build_pdf(
        html_template='accounting/legal_privacy_body.html',
        context=context,
        doc_title='Privacy Notice',
    )


def build_terms_pdf(context: dict) -> bytes:
    return _build_pdf(
        html_template='accounting/legal_terms_body.html',
        context=context,
        doc_title='Terms of Service',
    )
