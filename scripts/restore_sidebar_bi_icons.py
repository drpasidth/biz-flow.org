#!/usr/bin/env python3
"""Restore the previous Bootstrap Icons sidebar glyphs while keeping icon captions.

Rail buttons keep their <span class="nav-group-icon"> wrapper (so caption layout is
unchanged) but render a Bootstrap Icon instead of an emoji, and flyout links go back
to {% ui_nav_item %} which renders "bi" icon + label.
"""
import io
import re
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent / 'templates' / 'accounting' / 'base.html'

EMOJI_TO_BI = {
    '\U0001F4D8': 'book',            # tutorial
    '\U0001F4C5': 'calendar3',       # fiscal year
    '\u2B06\uFE0F': 'arrow-up-circle',  # upgrade
    '\U0001F50D': 'search',
    '\U0001F3E0': 'house',
    '\u2699\uFE0F': 'gear',
    '\U0001F4DD': 'journal-text',
    '\U0001F465': 'people',
    '\U0001F6D2': 'cart3',
    '\U0001F6CD\uFE0F': 'shop-window',
    '\U0001F3EA': 'bag',
    '\U0001F3ED': 'building-gear',
    '\U0001F4B3': 'bank',
    '\U0001F4CA': 'bar-chart-line',
    '\U0001F4C1': 'folder2-open',
    '\U0001F4AC': 'chat-dots',       # support
    '\U0001F6AA': 'box-arrow-right',  # logout
}

ICON_SPAN = re.compile(
    r'(<span class="(?:nav-group-icon|sidebar-icon-glyph)" aria-hidden="true">)(.+?)(</span>)'
)
NAV_LINK_UI = re.compile(
    r'(class="nav-link[^"]*"[^>]*>)\{% ui "(nav\.(?!group\.|caption\.)[^"]+)" %\}'
)
BOOTSTRAP_CSS = '<link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/css/bootstrap.min.css" rel="stylesheet">'
ICONS_CSS = '<link href="https://cdn.jsdelivr.net/npm/bootstrap-icons@1.11.3/font/bootstrap-icons.min.css" rel="stylesheet">'
FLYOUT_ICON_CSS = """        .sidebar .nav-link-icon {
            display: inline-block;
            width: 1.15rem;
            margin-right: .4rem;
            font-size: 1rem;
            line-height: 1;
            text-align: center;
            opacity: .92;
        }
"""


def main():
    html = io.open(BASE, encoding='utf-8').read()
    original = html

    def swap_icon(match):
        glyph = match.group(2).strip()
        icon = EMOJI_TO_BI.get(glyph)
        if not icon:
            return match.group(0)
        return f'{match.group(1)}<i class="bi bi-{icon}"></i>{match.group(3)}'

    html, icon_hits = ICON_SPAN.subn(swap_icon, html)
    html, link_hits = NAV_LINK_UI.subn(r'\1{% ui_nav_item "\2" %}', html)

    if ICONS_CSS not in html:
        html = html.replace(BOOTSTRAP_CSS, f'{BOOTSTRAP_CSS}\n    {ICONS_CSS}', 1)

    if '.sidebar .nav-link-icon' not in html:
        anchor = '        .sidebar .nav-link.active, .sidebar .nav-link:hover'
        html = html.replace(anchor, FLYOUT_ICON_CSS + anchor, 1)

    if html == original:
        print('no changes')
        return
    io.open(BASE, 'w', encoding='utf-8', newline='').write(html)
    print(f'rail icons swapped: {icon_hits}')
    print(f'flyout links switched to ui_nav_item: {link_hits}')


if __name__ == '__main__':
    main()
