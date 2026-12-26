#!/usr/bin/env python3
"""List the page addresses whose content changed since an earlier commit, one per line.
   python3 _src/tools/changed_urls.py <commit>
Compares _src/lastmod.json (1 content hash per page, kept by build.py) and sitemap.xml with that commit.
A change to scripts, styles, menus or tracking code does not count. New and removed pages do.
"""
import json, re, subprocess, sys
base = sys.argv[1]
def old(path):
    r = subprocess.run(['git', 'show', f'{base}:{path}'], capture_output=True)
    return r.stdout.decode('utf-8') if r.returncode == 0 else ''
def new(path): return open(path, encoding='utf-8').read()
def locs(x): return set(re.findall(r'<loc>([^<]+)</loc>', x))
def hashes(x): return {u: v['h'] for u, v in json.loads(x or '{}').items()}
was, now = locs(old('sitemap.xml')), locs(new('sitemap.xml'))
if not was: sys.exit(f'No sitemap.xml in {base}')
ho, hn = hashes(old('_src/lastmod.json')), hashes(new('_src/lastmod.json'))
changed = {u for u in now if u not in was or hn.get(u) != ho.get(u)} | (was - now)
print('\n'.join(sorted(changed)))
