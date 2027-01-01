#!/usr/bin/env python3
"""Hoppo website generator, adapted from the Pawty site (v31).

Builds every page of hoppoapp.com from the source in this _src folder.
Run from the repository root:   python3 _src/build.py
Output is written next to _src (the repository root), overwriting pages.

Source layout
  config.json            languages, page list, sitemap data
  lastmod.json           sitemap dates, kept by the build: one content hash and date per URL.
                         A page's date moves to the build date only when its text changes.
  guides.json            the 35 "Is this normal?" guides: slug, app id, stage, date.
                         Written by tools/sync_app.mjs from the app, never by hand
  templates/             page shell, guide page, store badges, small partials
  assets/site.css|js     the one stylesheet and the one script, published to /assets/
  lang/<xx>/chrome.json  navigation, footer, badges and guide headings
  lang/<xx>/pages.json   title, description and headline per page
  lang/<xx>/guides.json  optional website-only overrides per guide: title, description, card
  lang/<xx>/pages/*.html the body of every non-guide page
  app/                   the app's own text (en.json, copied by tools/sync_app.mjs)
                         guide text comes from here, word for word, so app and site never drift

  lang/<xx>/shop_ui.json strings for the shop scripts that the app does not already translate
  lang/<xx>/blog.json    headline, description and card per translated post
  app/<xx>.json          the app's own translations (ui, content), copied by tools/sync_app.mjs

One source for every string
  chrome.json and shop_ui.json hold English. For every other language a string is taken from the
  app's translation of the same English text when the app has one. Only strings the app does not
  have are translated in lang/<xx>/chrome.json and lang/<xx>/shop_ui.json. Edit once, in the app.

Rules
  English lives at the root. Every other language lives in /<xx>/ with identical file names.
  A missing {{placeholder}} stops the build. Nothing is ever silently left blank.
"""
import json, os, re, sys, html, hashlib, subprocess, shutil

SRC = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(SRC)
CSS_MODE = os.environ.get('HOPPO_CSS', 'external')

def rd(p): return open(os.path.join(SRC, p), encoding='utf-8').read()
def js(p): return json.loads(rd(p))
def wr(path, s):
    full = os.path.join(ROOT, path); os.makedirs(os.path.dirname(full), exist_ok=True)
    open(full, 'w', encoding='utf-8', newline='\n').write(s)

PH = re.compile(r'\{\{([a-z0-9_]+)\}\}')
def render(tpl, v, where):
    def rep(m):
        k = m.group(1)
        if k not in v: raise SystemExit(f'Missing placeholder {{{{{k}}}}} in {where}')
        return v[k]
    return PH.sub(rep, tpl)

cfg = js('config.json')
DOMAIN = cfg['domain']
LANGS = [l[0] for l in cfg['languages'] if not os.environ.get('HOPPO_LANGS') or l[0] in os.environ['HOPPO_LANGS'].split(',')]
NATIVE = {l[0]: l[1] for l in cfg['languages']}
LOCALE = {l[0]: l[2] for l in cfg['languages']}
BLOG = json.load(open(os.path.join(SRC, 'lang', 'en', 'blog.json'), encoding='utf-8')) if os.path.exists(os.path.join(SRC, 'lang', 'en', 'blog.json')) else []
BLOG_LIVE = [b for b in BLOG if os.path.exists(os.path.join(SRC, 'lang', 'en', 'pages', 'blog', b['slug'] + '.html'))]
GROUPS = [('Pregnancy and newborn', 'blog_group_1'), ('Baby', 'blog_group_2'), ('Toddler and preschool', 'blog_group_3'), ('School age', 'blog_group_5'), ('Family life', 'blog_group_4')]
SELLER = cfg.get('seller', {})
SELLER_READY = bool(cfg.get('shop_terms_live')) and all(SELLER.get(k) for k in ('name', 'address', 'country'))  # set shop_terms_live true in config.json when the shop goes live
GUIDE_LINKS = json.loads(rd('guide_links.json'))   # per guide: related guides, blog articles, sources with links
PAGES = [p for p in cfg['pages'] if p.get('when') != 'seller' or SELLER_READY] + ([{'path': 'blog.html', 'kind': 'page', 'lastmod': max(b['date'] for b in BLOG_LIVE), 'priority': '0.8'}] if BLOG_LIVE else []) + [
    {'path': f"blog/{b['slug']}.html", 'kind': 'post', 'lastmod': b['date'], 'date': b['date'], 'priority': '0.8'} for b in BLOG_LIVE] + [
    {'path': f"guides/{g['slug']}.html", 'kind': 'guide', 'lastmod': g['date'], 'priority': '0.8'}
    for g in json.load(open(os.path.join(SRC, 'guides.json'), encoding='utf-8'))]
PAGE_PATHS = {p['path'] for p in PAGES}
T = {n: rd(f'templates/{n}.html') for n in ['base', 'stores', 'guide', 'guide-card', 'posthog', 'lang-switch', 'cta', 'home']}
SHARED = {'index.html': 'home', 'guides.html': 'pages/guides', 'blog.html': 'pages/blog', 'shop.html': 'pages/shop', 'partners.html': 'pages/partners', 'support.html': 'pages/support'}   # one body for every language, text from chrome.json
T.update({k: rd(f'templates/{v}.html') for k, v in SHARED.items() if v != 'home'})
T['index.html'] = T['home']
NOCTA = {'shop.html', 'partners.html', 'product.html', 'cart.html', 'order-complete.html', '404.html', 'shop-terms.html'}
BLOG_IMGS = ['book', 'steps', 'celebrate', 'words', 'peekaboo', 'pretend']
CSS = rd('assets/site.css'); JS = rd('assets/site.js')
SHOPJS = rd('assets/shop.js')
def h8(s): return hashlib.md5(s.encode()).hexdigest()[:8]
OG_V = hashlib.md5(open(os.path.join(SRC, '..', 'og-image.png'), 'rb').read()).hexdigest()[:8]    # a new share image gets a new address, so apps do not show the old one

EN_CHROME = js('lang/en/chrome.json')
EN_SHOP_UI = js('lang/en/shop_ui.json')
_APP = {}
def app_json(lang):
    if lang not in _APP: _APP[lang] = js('app/en.json' if lang == 'en' else f'app/{lang}.json')
    return _APP[lang]
def opt(p, default):
    return js(p) if os.path.exists(os.path.join(SRC, p)) else default

def resolve(lang, en, own, where):
    """English strings for English. Otherwise the app's translation of the same English text,
    then the website's own translation. A string with neither stops the build."""
    if lang == 'en': return dict(en)
    ui = app_json(lang).get('ui', {}); out = {}; missing = []
    for k, v in en.items():
        if k in own: out[k] = own[k]
        elif not v: out[k] = v
        elif ui.get(v): out[k] = ui[v]
        else: missing.append(k)
    if missing: raise SystemExit(f'{where} ({lang}) has no translation for {len(missing)} strings, for example {missing[:6]}')
    return out

def blog_posts(lang):
    """Posts that exist in this language, with the language's own headline, description and card."""
    own = opt(f'lang/{lang}/blog.json', {}) if lang != 'en' else {}
    out = []
    for b in BLOG_LIVE:
        if not os.path.exists(os.path.join(SRC, 'lang', lang, 'pages', 'blog', b['slug'] + '.html')): continue
        t = b if lang == 'en' else own.get(b['slug'])
        if not t: raise SystemExit(f'lang/{lang}/blog.json has no entry for {b["slug"]}')
        out.append(dict(b, headline=t['headline'], description=t['description'], card=t['card']))
    return out

import datetime
TODAY = os.environ.get('HOPPO_DATE', datetime.date.today().isoformat())
LM_PATH = os.path.join(SRC, 'lastmod.json')
LM_SEED = not os.path.exists(LM_PATH)          # first run: English keeps its config date
LM = {} if LM_SEED else json.load(open(LM_PATH, encoding='utf-8'))
def touch(lang, pg, u, content):
    h = hashlib.sha256(content.encode()).hexdigest()[:16]
    old = LM.get(u)
    if old and old['h'] == h: return
    d = pg.get('lastmod', TODAY) if (LM_SEED and lang == 'en') else TODAY
    LM[u] = {'h': h, 'd': d}

def prefix(lang): return '' if lang == 'en' else lang + '/'
def url(lang, path):
    p = prefix(lang) + ('' if path == 'index.html' else path)
    return f'{DOMAIN}/{p}'

def available(lang, path):
    """A page exists in a language once its text exists. Until then links fall back to English."""
    if lang == 'en': return True
    pg = next(p for p in PAGES if p['path'] == path)
    if pg.get('noindex'): return os.path.exists(os.path.join(SRC, 'lang', lang, 'pages', path))   # shop pages (product, cart, order-complete) are not indexed but exist in every language
    if pg['kind'] == 'guide': return os.path.exists(os.path.join(SRC, 'lang', lang, 'guides.json'))
    if path in SHARED: return os.path.exists(os.path.join(SRC, 'lang', lang, 'chrome.json')) or lang == 'en'
    return os.path.exists(os.path.join(SRC, 'lang', lang, 'pages', path))

def target(lang, path):
    """Where a link to `path` should go for a reader of `lang`."""
    return path if lang == 'en' or not available(lang, path) else f'{lang}/{path}'

def localize_links(s, lang):
    """Point internal page links at the same language. Images, assets and files stay shared."""
    if lang == 'en': return s
    def rep(m):
        tgt = m.group(2); bare = tgt.split('#')[0].split('?')[0].lstrip('/')
        if bare == '' : bare = 'index.html'
        if bare in PAGE_PATHS and available(lang, bare):
            if bare == 'index.html' and '#' not in tgt: return f'{m.group(1)}"/{lang}/"'
            return f'{m.group(1)}"/{lang}/{tgt.lstrip("/")}"'
        return m.group(0)
    return re.sub(r'(href=)"(/[^"]*)"', rep, s)

def load_app(lang):
    """Guide text and stage names, word for word from the app."""
    if lang == 'en':
        c = js('app/en.json')['content']
    else:
        c = js(f'app/{lang}.json')['content']
    return c['guides'], c['guideStages']

def first_sentence(s):
    m = re.match(r'(.+?[.?])(\s|$)', s)
    return m.group(1) if m else s


def seo_title(h, suffix, total=60):
    """Search-result title: the first clause of a long headline, cut at a word boundary. The full headline stays as the page H1."""
    lim = total - len(suffix)
    h = h.strip()
    if len(h) <= lim: return h
    segs = [s.strip() for s in re.split(r'(?<=[:?!])\s+|(?<=[a-z0-9\u00e0-\u024f])\.\s+(?=[A-Z0-9\u00c0-\u024f])|\s[\u2013\u2014-]\s', h) if s.strip()]
    out = segs[0] if segs else h
    i = 1
    while len(out) < 24 and i < len(segs) and len(out) + 1 + len(segs[i]) <= lim:
        out = out.rstrip(':.') + ': ' + segs[i] if not out.endswith(('?', '!')) else out + ' ' + segs[i]; i += 1
    if len(out) > lim:
        cand = out[:lim + 1]; k = cand.rfind(',')
        out = cand[:k] if k >= 20 else cand.rsplit(' ', 1)[0]
    out = out.rstrip(' ,;:.-')
    words = out.split(' ')
    stop = {'and','or','the','an','to','of','in','for','with','what','how','und','oder','der','die','das','den','dem','ein','eine','mit','y','el','la','los','las','et','ou','le','les','une','des','du','ili','kaj','lahko','ali','oraz','lub','sau','si','of','het','een','met','en','van','voor','per','com','ou','um','uma','para','che','per','con','gli','dei'}
    while len(words) > 3 and (words[-1].lower().strip(',') in stop or (len(words[-1]) <= 2 and not words[-1].isdigit())): words.pop()
    return ' '.join(words).rstrip(' ,;:.-')

def trim_desc(d, limit=158):
    d = d.strip()
    if len(d) <= 160: return d
    out = ''
    for part in re.findall(r'[^.?!]+[.?!]', d):
        part = part.strip()
        if len(out) + len(part) + 1 > limit: break
        out = (out + ' ' + part).strip()
    if len(out) >= 90: return out
    cut = d[:limit - 1].rsplit(' ', 1)[0].rstrip(' ,;:.-')
    return cut + '\u2026'

def short_desc(s, limit=158):
    """Whole sentences up to the limit, for meta descriptions."""
    out = ''
    for part in re.findall(r'[^.?]+[.?]', s):
        part = part.strip()
        if len(out) + len(part) + 1 > limit: break
        out = (out + ' ' + part).strip()
    return out or s[:limit]

def esc(s): return html.escape(s, quote=False)

def article_ld(headline, desc, u, date):
    return json.dumps({"@context": "https://schema.org", "@type": "Article", "headline": headline,
        "description": desc, "author": {"@type": "Person", "name": "Matej Mesko"},
        "publisher": {"@type": "Organization", "name": "Hoppo"}, "mainEntityOfPage": u,
        "datePublished": date}, ensure_ascii=False)


def page_ld(lang, path, title, desc, u, home_label, suffix):
    dom = cfg['domain'].rstrip('/')
    name = title[:-len(suffix)] if suffix and title.endswith(suffix) else title
    kind = 'CollectionPage' if path in ('guides.html', 'blog.html') else ('ContactPage' if path == 'support.html' else 'WebPage')
    return json.dumps({"@context": "https://schema.org", "@graph": [
        {"@type": "Organization", "@id": dom + "/#org", "name": "Hoppo", "url": dom + "/", "logo": dom + "/img/icon-512.png", "email": SELLER.get('email') or 'info@hoppoapp.com'},
        {"@type": kind, "@id": u + "#page", "url": u, "name": name, "description": desc, "inLanguage": lang,
         "isPartOf": {"@type": "WebSite", "name": "Hoppo", "url": dom + "/"}, "publisher": {"@id": dom + "/#org"}},
        {"@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": home_label, "item": url(lang, 'index.html')},
            {"@type": "ListItem", "position": 2, "name": name, "item": u}]}]}, ensure_ascii=False)

def build_lang(lang):
    L = f'lang/{lang}/'
    chrome = resolve(lang, EN_CHROME, opt(L + 'chrome.json', {}), L + 'chrome.json'); meta = js(L + 'pages.json')
    shop_ui = resolve(lang, EN_SHOP_UI, opt(L + 'shop_ui.json', {}), L + 'shop_ui.json')
    gtext = js(L + 'guides.json') if os.path.exists(os.path.join(SRC, L + 'guides.json')) else {}
    posts = blog_posts(lang)
    gapp, stages = load_app(lang); gshared = js('guides.json')
    stores_v = dict(chrome, ios_id='', play_id='', appstore_url=cfg['appstore_url'], play_url=cfg['play_url'])
    stores = render(T['stores'], stores_v, 'stores')
    stores_hero = render(T['stores'], dict(stores_v, ios_id=' id="get-ios"', play_id=' id="get-android"'), 'stores')
    css = f'<style>{CSS}</style>' if CSS_MODE == 'inline' else f'<link rel="stylesheet" href="/assets/site.css?v={h8(CSS)}">'
    jsx = f'<script>{JS}</script>' if CSS_MODE == 'inline' else f'<script src="/assets/site.js?v={h8(JS)}"></script>'
    written = []
    def card_of(g):
        t = gtext.get(g['id'], {})
        return render(T['guide-card'], {'slug': g['slug'], 'n': esc(gapp[g['id']]['title']),
            'card': esc(t.get('card') or first_sentence(gapp[g['id']]['intro']))}, 'card')
    groups = {st: ''.join(card_of(g) for g in gshared if g['stage'] == st) for st in ['pregnancy', 'baby', 'any', 'toddler', 'school', 'parent']}
    bmeta = {b['slug']: b for b in posts}
    def img_of(b): return '/img/art-' + BLOG_IMGS[[x['slug'] for x in BLOG_LIVE].index(b['slug']) % len(BLOG_IMGS)] + '.webp'
    gname = {g: (chrome.get(key) or stages['school']['name']) for g, key in GROUPS}
    def blog_card(b):
        return (f'<a class="cardx blob3 card-h" data-group="{esc(b["group"])}" href="/blog/{b["slug"]}.html"><img src="{img_of(b)}" alt="" width="500" height="425" loading="lazy">'
                f'<div class="tx"><span class="tag">{esc(gname[b["group"]])}</span><h3>{esc(b["headline"])}</h3><p>{esc(b["card"])}</p></div></a>\n')
    latest = sorted(posts, key=lambda b: (b['date'], b.get('order', 0)), reverse=True)[:3]
    blog_chips = ''.join(f'<button type="button" class="chip" data-f="{esc(g)}" aria-pressed="false">{esc(gname[g])}</button>\n' for g, key in GROUPS if any(b['group'] == g for b in posts))
    blog_grid = ''.join(blog_card(b) for b in sorted(posts, key=lambda b: (b['date'], b.get('order', 0)), reverse=True))
    blog_feat = ''
    if latest:
        f0 = latest[0]
        blog_feat = (f'<div class="featwrap"><a class="feat blob3 card-h" href="/blog/{f0["slug"]}.html"><div class="im"><img src="{img_of(f0)}" alt="" width="500" height="425"></div>'
                     f'<div class="tx"><span class="pill">{esc(chrome["b_latest"])}</span><h2>{esc(f0["headline"])}</h2><p>{esc(f0["card"])}</p><p class="go">{esc(chrome["b_read"])}</p></div></a></div>\n')
    home_blog_cards = ''.join(blog_card(b) for b in latest)
    def gcard_html(slug):
        g = next(x for x in gshared if x['slug'] == slug); t = gtext.get(g['id'], {}); i = ['art-words', 'art-steps', 'art-peekaboo'][['crying', 'first-foods', 'tantrums'].index(slug)]
        return (f'<a class="cardx blob3 card-h" href="/guides/{slug}.html"><img src="/img/{i}.webp" alt="" width="500" height="425" loading="lazy"><div class="tx"><span class="tag">{esc(stages[g["stage"]]["name"])}</span>'
                f'<h3>{esc(gapp[g["id"]]["title"])}</h3><p>{esc(t.get("card") or first_sentence(gapp[g["id"]]["intro"]))}</p></div></a>\n')
    home_guides = ''.join(gcard_html(x) for x in ['crying', 'first-foods', 'tantrums'])
    sup = rd(L + 'pages/support.html')
    faqs = re.findall(r'<div class="faq"><h3>(.*?)</h3><p>(.*?)</p></div>', sup, re.S)[:4]
    home_faq = ''.join(f'<details class="fq"><summary>{q}</summary><p>{a}</p></details>\n' for q, a in faqs)
    def _body(name):
        f = os.path.join(SRC, 'lang', lang, 'pages', name)
        return open(f, encoding='utf-8').read() if os.path.exists(f) else ''
    _fx = (lambda t: t.replace('Shop', 'Marketplace')) if lang == 'en' else (lambda t: t)    # English texts say Shop, the page is now called Marketplace
    pb, sb = _body('partners.html'), _body('support.html')
    pw = re.findall(r'<div class="w"><h3>(.*?)</h3><p>(.*?)</p></div>', pb); ph = re.findall(r'<h2>(.*?)</h2>\s*<p>(.*?)</p>', pb)
    plead = re.search(r'<p class="guide-intro">(.*?)</p>', pb, re.S)
    if pb:
        assert len(pw) == 3 and len(ph) == 5 and plead, 'partners body shape in ' + lang
        psent = re.split(r'(?<=[.!?])\s+', ph[2][1]); assert len(psent) == 4, 'partners links sentences in ' + lang
    pvars = {}
    if pb:
        pvars = dict(pa_lead=_fx(plead.group(1)), pa_comm_h=ph[0][0], pa_comm_p=_fx(ph[0][1]), pa_works_h=ph[1][0], pa_works_p=_fx(ph[1][1]),
                     pa_links_h=ph[2][0], pa_l1=' '.join(psent[:2]), pa_l2=psent[2], pa_l3=psent[3], pa_fam_h=ph[4][0], pa_fam_p=_fx(ph[4][1]))
        for i, (h, t) in enumerate(pw, 1): pvars[f'pa_a{i}h'] = h; pvars[f'pa_a{i}p'] = _fx(t)
    sup_intro = re.search(r'<p class="meta">.*?</p>\s*<p>(.*?)</p>', sb, re.S)
    sup_h2 = re.search(r'<h2>(.*?)</h2>', sb)
    sup_faq = ''.join(f'<details class="fq"><summary>{q}</summary><p>{a}</p></details>\n' for q, a in re.findall(r'<div class="faq"><h3>(.*?)</h3><p>(.*?)</p></div>', sb))
    pvars.update(sup_intro=_fx(sup_intro.group(1)) if sup_intro else '', sup_faq_h=sup_h2.group(1) if sup_h2 else '', sup_faq=_fx(sup_faq))
    chrome = dict(chrome, p_who_p_html=esc(chrome['p_who_p']).replace('{names}', '<span id="who-names"></span>').replace('{link}', '<a href="/shop.html">' + chrome['p_who_link'] + '</a>'),
                  p_early_html=chrome['p_early_p'].replace('{mail}', '<a href="mailto:info@hoppoapp.com?subject=Partnership">info@hoppoapp.com</a>'))
    chrome = dict(chrome, nav_blog_link=f'<a href="/blog.html">{esc(chrome["nav_blog"])}</a>' if BLOG_LIVE else '',
                  footer_shop_terms_link=(f'<a href="/shop-terms.html">{esc(chrome["footer_shop_terms"])}</a>' if SELLER_READY else ''),
                  h_all_guides=chrome['h_all_guides'].replace('{n}', str(len(gshared))), g_intro=chrome['g_intro'].replace('{n}', str(len(gshared))),
                  s_retail_text=chrome['s_retail_p'].replace('{link}', f'<a href="/partners.html">{chrome["s_retail_link"]}</a>').replace('{mail}', '<a href="mailto:info@hoppoapp.com">info@hoppoapp.com</a>'),
                  blog_total=str(len(posts)))
    cats = {k: v['name'] for k, v in app_json(lang)['content']['shopCats'].items()} if lang != 'en' else {k: v['name'] for k, v in app_json('en')['content']['shopCats'].items()}
    base = '' if lang == 'en' else '/' + lang
    hoppo = dict(lang=lang, base=base, locale=LOCALE[lang].replace('_', '-'), sb=cfg['supabase_url'], key=cfg['supabase_anon_key'],
                 get_ios=chrome['store_get_ios'], get_play=chrome['store_get_play'], cart=chrome['nav_cart'])
    boot = '<script>window.HOPPO=' + json.dumps(hoppo, ensure_ascii=False) + '</script>'
    shop_boot = ('<script>Object.assign(window.HOPPO,' + json.dumps(dict(ui=shop_ui, cats=cats, terms=('/shop-terms.html' if SELLER_READY else ''), email='info@hoppoapp.com'), ensure_ascii=False)
                 + ')</script>' + (f'<script src="/assets/shop.js?v={h8(SHOPJS)}"></script>' if CSS_MODE != 'inline' else f'<script>{SHOPJS}</script>'))
    seller_vars = {'seller_' + k: esc(SELLER.get(k, '')) for k in ('name', 'address', 'country', 'vat_id', 'email')}
    LS = dict({'vat_line': 'VAT number: {vat}. ', 'shop_terms_sentence': '<p>Products from the Hoppo family are bought on hoppoapp.com, never inside the app. They are sold under our <a href="/shop-terms.html">terms of sale</a>.</p>'},
              **(opt(f'lang/{lang}/legal_strings.json', {}) if lang != 'en' else {}))      # per language, written by tools/import_legal.py
    seller_vars['seller_vat_line'] = LS['vat_line'].replace('{vat}', esc(SELLER['vat_id'])) if SELLER.get('vat_id') else ''
    seller_vars['shop_terms_sentence'] = LS['shop_terms_sentence'] if SELLER_READY else ''
    seller_vars.update({k: esc(v) for k, v in chrome.items() if k.startswith('stage_')})
    for _k, _v in stages.items(): seller_vars.setdefault('stage_' + _k, esc(_v['name']))     # stages the app names but the page shell does not (school): the app's own translation
    page_vars = dict(shot_dir=('/img' if lang == 'en' else '/img/' + lang), stores=stores, stores_hero=stores_hero, guide_count=str(len(gshared)), blog_cards=blog_grid, blog_feat=blog_feat, blog_chips=blog_chips, home_blog_cards=home_blog_cards, home_guides=home_guides, home_faq=home_faq,
                     shop_boot=shop_boot, **pvars, **seller_vars, **{'guide_cards_' + k: v for k, v in groups.items()})
    gby = {'guides/' + g['slug'] + '.html': g for g in gshared}
    for pg in PAGES:
        path = pg['path']; u = url(lang, path)
        if not available(lang, path): continue
        langs_here = [l for l in LANGS if available(l, path)]
        if pg['kind'] == 'guide':
            g = gby[path]; b = gapp[g['id']]; t = gtext.get(g['id'], {})
            li = lambda xs: ''.join(f'<li>{esc(x)}</li>\n' for x in xs)
            help_block = f'<div class="warn"><h2>{chrome["guide_help"]}</h2>\n<ul>\n{li(b["help"])}</ul></div>\n\n' if b.get('help') else ''
            urgent_block = (f'<div class="urgent"><h2>{chrome["guide_urgent"]}</h2>\n<ul>\n{li(b["urgent"])}</ul>\n'
                            f'<p class="note">{chrome["guide_urgent_note"]}</p></div>\n\n') if b.get('urgent') else ''
            stage_name = chrome.get('stage_' + g['stage']) or esc(stages[g['stage']]['name'])
            gl = GUIDE_LINKS[g['slug']]
            gt = lambda s: esc(gapp[next(x['id'] for x in gshared if x['slug'] == s)]['title'])
            links_block = (f'<h2>{chrome["guide_related"]}</h2>\n<ul>\n' + ''.join(f'<li><a href="/guides/{s}.html">{gt(s)}</a></li>\n' for s in gl['related']) + '</ul>\n\n')
            posts = [s for s in gl['blog'] if s in bmeta]
            if posts: links_block += f'<h2>{chrome["home_blog_title"]}</h2>\n<ul>\n' + ''.join(f'<li><a href="/blog/{s}.html">{esc(bmeta[s]["headline"])}</a></li>\n' for s in posts) + '</ul>\n\n'
            links_block += f'<h2>{chrome["guide_sources"]}</h2>\n<ul class="sources">\n' + ''.join(f'<li><a href="{esc(h)}">{esc(t)}</a></li>\n' for t, h in gl['sources']) + '</ul>\n'
            v = dict(chrome, n=esc(b['title']), intro=esc(b['intro']), common=li(b['common']), helps=li(b['helps']),
                     help_block=help_block, urgent_block=urgent_block, stage_name=stage_name, stores=stores, links_block=links_block)
            main = render(T['guide'], v, path)
            head = t.get('title') or b['title']
            title = seo_title(head, chrome['title_suffix']) + chrome['title_suffix']; desc = trim_desc(t.get('description') or short_desc(b['intro'] if len(b['intro']) >= 100 else (b['intro'] + ' ' + ' '.join(b['common']))))
            ld = article_ld(head, desc, u, g['date'])
        elif pg['kind'] == 'post':
            b = bmeta[path[5:-5]]
            body = rd(L + 'pages/' + path)
            main = render(body, page_vars, path)
            title = seo_title(b['headline'], chrome['title_suffix']) + chrome['title_suffix']; desc = trim_desc(b['description'])
            ld = article_ld(b['headline'], desc, u, b['date'])
        else:
            m = meta[path]
            body = T[path] if path in SHARED else rd(L + 'pages/' + path)
            main = render(body, dict(chrome, **page_vars) if path in SHARED else page_vars, path)
            title = m['title'].replace('{guide_count}', str(len(gshared))); desc = trim_desc(m['description'].replace('{guide_count}', str(len(gshared))))
            ld = article_ld(m['headline'], desc, u, pg['date']) if pg.get('ld') == 'article' else m.get('ld')
            if ld and '"SoftwareApplication"' in ld:
                d = json.loads(ld); d['downloadUrl'] = cfg['appstore_url']; d['sameAs'] = [h for _, h in cfg['social']] + [cfg['appstore_url']]
                ld = json.dumps(d, ensure_ascii=False)
            if not ld and not pg.get('noindex') and path != 'index.html': ld = page_ld(lang, path, title, desc, u, chrome['nav_home'], chrome['title_suffix'])
        touch(lang, pg, u, title + '\n' + desc + '\n' + main)
        canonical = '<meta name="robots" content="noindex">' if pg.get('noindex') else f'<link rel="canonical" href="{u}">'
        if pg['path'] == 'index.html':
            if cfg.get('google_verification'): canonical += f'\n<meta name="google-site-verification" content="{cfg["google_verification"]}">'
            if cfg.get('bing_verification'): canonical += f'\n<meta name="msvalidate.01" content="{cfg["bing_verification"]}">'
        alts = ''
        if len(langs_here) > 1 and not pg.get('noindex'):
            alts = ''.join(f'\n<link rel="alternate" hreflang="{l}" href="{url(l, path)}">' for l in langs_here)
            alts += f'\n<link rel="alternate" hreflang="x-default" href="{url("en", path)}">'
        v = dict(chrome, lang=lang, title=title, description=desc, url=u, canonical=canonical + alts, og_locale=(f'\n<meta property="og:locale" content="{LOCALE[lang]}">' if len(LANGS) > 1 else ''),
                 css=css, posthog=T['posthog'], ld=(f'<script type="application/ld+json">{ld}</script>\n' if ld else ''),
                 main=main, js=jsx, boot=boot,
                 og_v=OG_V, social=''.join(f'<a href="{esc(h)}" rel="noopener me">{esc(t)}</a>' for t, h in cfg['social']),
                 cta='' if (path in NOCTA or pg['kind'] == 'page' and path in ('404.html',)) else render(T['cta'], dict(chrome, stores=stores), 'cta'))
        out = localize_links(render(T['base'], v, path), lang)
        out = out.replace('@@LANGSWITCH@@', lang_switch(lang, path, chrome)).replace('@@LANGFOOT@@', lang_footer(lang, path))
        wr(prefix(lang) + path, out); written.append(prefix(lang) + path)
    return written

def lang_href(l, path):
    p = path if available(l, path) else 'index.html'
    return '/' + prefix(l) + ('' if p == 'index.html' else p)

def lang_switch(lang, path, chrome):
    if len(LANGS) < 2: return ''
    links = ''.join(f'<a href="{lang_href(l, path)}" hreflang="{l}" lang="{l}"' + (' aria-current="true"' if l == lang else '') + f'>{NATIVE[l]}</a>' for l in LANGS)
    return render(T['lang-switch'], dict(lang_label=chrome['lang_label'], native=NATIVE[lang], code=lang.upper(), links=links), 'lang-switch')

def lang_footer(lang, path):
    if len(LANGS) < 2: return ''
    return '<div class="langrow">' + ''.join(f'<a href="{lang_href(l, path)}" hreflang="{l}" lang="{l}"' + (' aria-current="true"' if l == lang else '') + f'>{NATIVE[l]}</a>' for l in LANGS) + '</div>\n'

def sitemap():
    rows = []
    for pg in PAGES:
        if 'lastmod' not in pg: continue
        for l in LANGS:
            if not available(l, pg['path']): continue
            rows.append(f'  <url><loc>{url(l, pg["path"])}</loc><lastmod>{LM[url(l, pg["path"])]["d"]}</lastmod><priority>{pg["priority"]}</priority></url>')
    return '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + '\n'.join(rows) + '\n</urlset>\n'


def llms_txt():
    dom = cfg['domain'].rstrip('/')
    ng = sum(1 for p in PAGES if p['kind'] == 'guide'); nb = sum(1 for p in PAGES if p['kind'] == 'post')
    L = ['# Hoppo', '',
         '> Hoppo is a free parenting app and website for families from pregnancy to age 10. It gives one small skill to practise each week, milestones with keepsake cards, a pregnancy view week by week, and short practical guides.', '',
         '## Main pages', '',
         f'- [Home]({dom}/): what Hoppo does and how it works',
         f'- [Hoppo on the App Store]({cfg["appstore_url"]}): free download for iPhone and iPad',
         f'- [Guides]({dom}/guides.html): {ng} short "Is this normal?" guides covering what is common, what can help and when to talk to a doctor, midwife or health visitor',
         f'- [Blog]({dom}/blog.html): {nb} researched articles for parents, from the first weeks to age 10',
         f'- [Marketplace]({dom}/shop.html): family products from Hoppo and partner shops',
         f'- [Partners]({dom}/partners.html): how shops can join the Hoppo Marketplace',
         f'- [Support]({dom}/support.html): answers to common questions about the app',
         f'- [Privacy]({dom}/privacy.html)',
         f'- [Terms]({dom}/terms.html)', '',
         '## Languages', '',
         'Every page is available in 11 languages. English is at the root. Other languages use a folder:', '']
    L += [f'- {NATIVE[l]}: {dom}/' + (prefix(l) if l != 'en' else '') for l in LANGS] + ['',
         '## Notes', '',
         '- Guides and articles are general information for parents and are not medical advice.',
         f'- Sitemap: {dom}/sitemap.xml',
         f'- Contact: {SELLER.get("email") or "info@hoppoapp.com"}', '']
    return '\n'.join(L)

if __name__ == '__main__':
    allw = []
    for l in LANGS: allw += build_lang(l)
    wr('sitemap.xml', sitemap())
    wr('llms.txt', llms_txt())
    if cfg.get('indexnow_key'): wr(cfg['indexnow_key'] + '.txt', cfg['indexnow_key'])
    json.dump(dict(sorted(LM.items())), open(LM_PATH, 'w', encoding='utf-8'), indent=0)
    if CSS_MODE != 'inline':
        wr('assets/site.css', CSS); wr('assets/site.js', JS); wr('assets/shop.js', SHOPJS)
    print(f'Built {len(allw)} pages in {len(LANGS)} language(s), css mode {CSS_MODE}')
