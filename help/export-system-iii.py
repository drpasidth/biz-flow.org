#!/usr/bin/env python3
"""Render the System III infographic to PNG using headless Edge/Chrome (no extra deps)."""
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
HTML = HERE / 'managerial-accounting-system-iii.html'
OUT = HERE / 'exports'
PNG = OUT / 'Managerial-Accounting-System-III.png'

BROWSERS = [
    r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
    r'C:\Program Files\Microsoft\Edge\Application\msedge.exe',
    r'C:\Program Files\Google\Chrome\Application\chrome.exe',
    r'C:\Program Files (x86)\Google\Chrome\Application\chrome.exe',
]


def main():
    if not HTML.exists():
        raise SystemExit(f'Not found: {HTML}')
    browser = next((b for b in BROWSERS if Path(b).exists()), None)
    if not browser:
        raise SystemExit('Edge or Chrome not found — install one or adjust BROWSERS')

    OUT.mkdir(parents=True, exist_ok=True)
    url = HTML.as_uri() + '?export=1'
    cmd = [
        browser,
        '--headless=new',
        '--disable-gpu',
        '--hide-scrollbars',
        '--force-device-scale-factor=2',
        '--window-size=1600,900',
        '--virtual-time-budget=6000',
        f'--screenshot={PNG}',
        url,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if not PNG.exists():
        sys.stderr.write(result.stderr)
        raise SystemExit('Screenshot failed')
    print(f'PNG: {PNG} ({PNG.stat().st_size:,} bytes, 3200x1800 @2x)')


if __name__ == '__main__':
    main()
