# RAGFlow v1.0.0 (docker compose, Ollama for chat + embeddings). Same corpus, same questions. Logs every setup reply (headless bootstrap).
import json, os, time, requests, subprocess, re, base64
B = 'http://localhost:9380'; S = requests.Session(); out = []
def sh(c): r = subprocess.run(c, shell=True, capture_output=True, text=True); return (r.stdout + r.stderr).strip()
def show(tag, r): print(tag, r.status_code, r.text[:400].replace('\n', ' '), flush=True); return r
for _ in range(120):
    try:
        if requests.get(B + '/v1/system/healthz', timeout=5).status_code < 500: break
    except Exception: pass
    time.sleep(10)
C = [n for n in sh("docker ps --format '{{.Names}}'").split() if 'ragflow' in n and not re.search('es0|mysql|minio|redis|infinity|opensearch', n)]
C = C[0] if C else 'ragflow-server'; print('container', C, '| all:', sh("docker ps --format '{{.Names}}'").replace(chr(10), ' '))
print('ls /ragflow:', sh(f"docker exec {C} ls /ragflow").replace(chr(10), ' '))
RT = subprocess.run(["docker", "exec", C, "sh", "-c", "grep -rhoaE '/(api/)?v[0-9]+/[A-Za-z0-9_/{}<>:.-]*' /ragflow/bin /ragflow/internal /ragflow/web 2>/dev/null | sort -u"], capture_output=True, text=True).stdout
routes = sorted(set(RT.split()))
print('N routes', len(routes), 'ROUTES:', [r for r in routes if re.search('llm|model|tenant|provider|factor|api_key|user', r, re.I)][:90], flush=True)
pw = 'bench-pass-1207'
email = 'bench@example.com'
for p in ['/v1/user/register', '/api/v1/user/register', '/api/v1/users/register', '/api/v1/users']:
    r = show('register ' + p, S.post(B + p, json={'nickname': 'bench', 'email': email, 'password': pw}))
    if r.ok and r.json().get('code') == 0: break
auth = None
for p in ['/v1/user/login', '/api/v1/user/login', '/api/v1/users/login', '/api/v1/auth/login']:
    r = show('login ' + p, S.post(B + p, json={'email': email, 'password': pw}))
    if r.ok and r.json().get('code') == 0: auth = r.headers.get('Authorization') or r.json().get('data', {}).get('access_token'); break
print('auth?', bool(auth)); S.headers['Authorization'] = auth or ''
WEB = subprocess.run(["docker", "exec", C, "sh", "-c", "grep -rhoaE '[\"`][^\"`]{0,30}(provider|users/me|/llm|instances?)[^\"`]{0,50}[\"`]' /ragflow/web 2>/dev/null | sort -u | head -120"], capture_output=True, text=True).stdout
print('WEB provider strings:', WEB.replace(chr(10), ' || ')[:6000], flush=True)
for pth in ['/api/v1/providers', '/api/v1/users/me/providers', '/api/v1/llm/factories', '/api/v1/users/me/models/providers']: show('GET ' + pth, S.get(B + pth))
for pth in [r for r in routes if re.search('provider|factor|/models', r, re.I)][:12]: show('GET ' + pth, S.get(B + pth.replace('{', '').replace('}', '')))
for pth, body in [('/api/v1/users/me/models', {'provider': 'Ollama', 'model_type': 'chat', 'model_name': 'qwen2.5:3b', 'base_url': 'http://172.17.0.1:11434', 'api_key': 'x', 'max_tokens': 8192}),
                  ('/api/v1/users/me/models', {'llm_factory': 'Ollama', 'model_type': 'chat', 'llm_name': 'qwen2.5:3b', 'api_base': 'http://172.17.0.1:11434', 'api_key': 'x', 'max_tokens': 8192})]:
    show('POST ' + pth, S.post(B + pth, json=body))
OL = 'http://172.17.0.1:11434'
for typ, name in [('chat', 'qwen2.5:3b'), ('embedding', 'nomic-embed-text')]:
    for p in [r for r in routes if re.search('add_llm|llm/add|models?/add|set_api_key|providers?$', r, re.I)][:6] or ['/v1/llm/add_llm']:
        r = show(f'add {typ} {p}', S.post(B + p, json={'llm_factory': 'Ollama', 'llm_name': name, 'model_type': typ, 'api_base': OL, 'api_key': 'x', 'max_tokens': 8192}))
        if r.ok and r.json().get('code') == 0: break
key = None
for p in ['/v1/system/new_token', '/api/v1/system/new_token', '/api/v1/system/tokens', '/api/v1/tokens']:
    r = S.post(B + p, json={}); print('token', p, r.status_code)
    if r.ok and r.json().get('code') == 0: d = r.json()['data']; key = d.get('token') if isinstance(d, dict) else d; print('token ok (not printed)'); break
TR = [r for r in routes if 'tenant' in r.lower()][:4]
for p in TR:
    ti = show('tenant get ' + p, S.get(B + p))
    try:
        t = ti.json()['data']; t.update(llm_id='qwen2.5:3b@Ollama', embd_id='nomic-embed-text@Ollama')
        r = show('tenant set ' + p, S.post(B + p, json=t))
        if r.ok and r.json().get('code') == 0: break
    except Exception as e: print('tenant', e)
H = {'Authorization': f'Bearer {key}'}
ds = show('dataset', requests.post(B + '/api/v1/datasets', headers=H, json={'name': 'fansa', 'language': 'English', 'parse_type': 1, 'parser_id': 'naive', 'embedding_model': 'nomic-embed-text@Ollama'})).json()['data']['id']
files = sorted(os.listdir('docs')); ids = []; t0 = time.time()
for i in range(0, len(files), 20):
    fs = [('file', (f, open('docs/' + f, 'rb'), 'text/plain')) for f in files[i:i + 20]]
    r = requests.post(f'{B}/api/v1/datasets/{ds}/documents', headers=H, files=fs, timeout=300)
    if r.ok and r.json().get('code') == 0: ids += [d['id'] for d in r.json()['data']]
    else: show('upload', r)
show('parse', requests.post(f'{B}/api/v1/datasets/{ds}/chunks', headers=H, json={'document_ids': ids}))
for _ in range(180):
    r = requests.get(f'{B}/api/v1/datasets/{ds}/documents?page_size=500', headers=H).json()['data']
    docs = r.get('docs', r) if isinstance(r, dict) else r; st = [d.get('run') for d in docs]
    if all(s in ('DONE', 'FAIL', '3', '4') for s in st): break
    time.sleep(10)
print('ingest s', round(time.time() - t0), 'states', {s: st.count(s) for s in set(st)}, flush=True)
chat = show('chat', requests.post(B + '/api/v1/chats', headers=H, json={'name': 'fansa', 'dataset_ids': [ds], 'llm': {'model_name': 'qwen2.5:3b@Ollama'}})).json()['data']['id']
cases = json.load(open('cases.json', encoding='utf-8'))
if os.environ.get('SMOKE') == '1': cases = cases[:2]
for c in cases:
    t = time.time(); r = requests.post(B + '/api/v1/chat/completions', headers=H, timeout=600, json={'chat_id': chat, 'question': c['q'], 'stream': False})
    try: a = r.json()['data']['answer']
    except Exception: a = f'HTTP {r.status_code} {r.text[:300]}'
    out.append({**c, 'answer': a, 'ms': int((time.time() - t) * 1000)}); print(c['id'], out[-1]['ms'], a[:120].replace('\n', ' '), flush=True)
json.dump(out, open('out_ragflow.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
