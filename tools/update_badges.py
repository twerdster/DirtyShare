#!/usr/bin/env python3
"""Refresh local Shields.io assets. Labels describe scope, not unrun CI results."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
BADGES = [
    ('status', 'status', 'alpha', 'd97706', None),
    ('license', 'license', 'MIT', '16a34a', None),
    ('ci', 'CI', 'configured', '64748b', 'githubactions'),
    ('c', 'C', 'core', '00599C', 'c'),
    ('cpp', 'C++', 'wrapper', '00599C', 'cplusplus'),
    ('rust', 'Rust', 'binding', 'a54b2a', 'rust'),
    ('python', 'Python', 'stdlib', '3776AB', 'python'),
    ('cli', 'CLI', 'included', '16a34a', 'gnubash'),
    ('web', 'Web', 'local console', '16a34a', None),
    ('matlab', 'MATLAB', 'source only', '64748b', None),
    ('swift', 'Swift', 'planned', '64748b', 'swift'),
    ('kotlin', 'Kotlin', 'planned', '64748b', 'kotlin'),
    ('macos', 'macOS', 'local tests', '16803d', 'apple'),
    ('linux', 'Linux', 'CI target', '64748b', 'linux'),
    ('ios', 'iOS', 'planned', '64748b', 'ios'),
    ('android', 'Android', 'planned', '64748b', 'android'),
    ('esp32', 'ESP32', 'planned', '64748b', 'espressif'),
]

def fetch(badge):
    name, label, message, color, logo = badge
    # Shields uses doubled hyphens/underscores for literal characters.
    def escape(s): return quote(s.replace('-', '--').replace('_', '__'), safe='')
    query = {'style': 'flat-square', 'logoColor': 'white'}
    if logo: query['logo'] = logo
    url = f'https://img.shields.io/badge/{escape(label)}-{escape(message)}-{color}?{urlencode(query)}'
    with urlopen(Request(url, headers={'User-Agent': 'dshare-badge-refresh'}), timeout=20) as r:
        svg = r.read()
    if b'<svg' not in svg or b'invalid' in svg[:1000].lower():
        raise RuntimeError(f'Unexpected badge response: {name}')
    destination = ROOT / 'assets/badges' / (name + '.svg')
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(svg)
    return name

if __name__ == '__main__':
    with ThreadPoolExecutor(max_workers=4) as pool:
        print('Refreshed ' + ', '.join(pool.map(fetch, BADGES)))
