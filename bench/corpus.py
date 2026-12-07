# Public corpus only: every page in fansachat.com/sitemap.xml -> plain text. Also the list of app names (from /apps/ pages).
import re, json, os, html, urllib.request
def get(u):
    return urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'rag-bench'}), timeout=30).read().decode('utf-8', 'ignore')
urls = re.findall(r'<loc>([^<]+)', get('https://fansachat.com/sitemap.xml')); os.makedirs('docs', exist_ok=True); apps = set()
for u in urls:
    try: h = get(u)
    except Exception as e: print('skip', u, e); continue
    t = re.sub(r'(?is)<(script|style|svg|noscript)[^>]*>.*?</\1>', ' ', h); title = html.unescape(re.search(r'(?is)<title>(.*?)</title>', t).group(1).strip()) if '<title>' in t.lower() else u
    t = html.unescape(re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', t))).strip()
    name = re.sub(r'[^a-z0-9]+', '_', u.split('//')[1].lower()).strip('_')[:90]
    open(f'docs/{name}.txt', 'w', encoding='utf-8').write(f'{title}\nSource: {u}\n\n{t}')
    m = re.search(r'/apps/([^/]+)/?$', u)
    if m: apps.add(re.sub(r'^Automate\s+', '', re.split(r'\s+(Automation|Integrations?)|:', title)[0]).strip())
json.dump(sorted(apps), open('apps.json', 'w'), indent=0); print('pages', len(os.listdir('docs')), 'apps', len(apps))
