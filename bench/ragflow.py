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
OLB = 'http://172.17.0.1:11434'
show('PUT provider', S.put(B + '/api/v1/providers', json={'provider_name': 'Ollama'}))
show('GET providers', S.get(B + '/api/v1/providers'))
pid = 'Ollama'
show('POST instance', S.post(B + f'/api/v1/providers/{pid}/instances', json={'instance_name': 'local', 'base_url': OLB, 'api_key': 'x'}))
for typ, name in [('chat', 'qwen2.5:3b'), ('embedding', 'nomic-embed-text')]:
    show(f'POST model {typ}', S.post(B + f'/api/v1/providers/{pid}/instances/local/models', json={'model_name': name, 'model_type': [typ], 'max_tokens': 8192}))
show('GET instance models', S.get(B + f'/api/v1/providers/{pid}/instances/local/models'))
mm = S.get(B + '/api/v1/users/me/models').json().get('data', {}); print('me/models keys', list(mm)[:30])
EMB = 'nomic-embed-text@Ollama'; LLM = 'qwen2.5:3b@Ollama'
for llm, emb in [('qwen2.5:3b@Ollama', 'nomic-embed-text@Ollama'), ('qwen2.5:3b@local@Ollama', 'nomic-embed-text@local@Ollama'), ('qwen2.5:3b___local@Ollama', 'nomic-embed-text___local@Ollama')]:
    body = {k: mm.get(k) or '' for k in ['tenant_id', 'asr_id', 'img2txt_id']}; body.update(llm_id=llm, embd_id=emb)
    r = show('patch users/me/models', S.patch(B + '/api/v1/users/me/models', json=body))
    if r.ok and r.json().get('code') == 0: EMB = emb; LLM = llm; break
show('GET my models', S.get(B + '/api/v1/users/me/models'))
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
ds = show('dataset', requests.post(B + '/api/v1/datasets', headers=H, json={'name': 'fansa', 'language': 'English', 'parse_type': 1, 'parser_id': 'naive', 'embedding_model': EMB})).json()['data']['id']
files = sorted(os.listdir('docs')); ids = []; t0 = time.time()
for i in range(0, len(files), 20):
    fs = [('file', (f, open('docs/' + f, 'rb'), 'text/plain')) for f in files[i:i + 20]]
    r = requests.post(f'{B}/api/v1/datasets/{ds}/documents', headers=H, files=fs, timeout=300)
    if r.ok and r.json().get('code') == 0: ids += [d['id'] for d in r.json()['data']]
    else: show('upload', r)
st = []
for k in range(12):
    r = show('parse', requests.post(f'{B}/api/v1/datasets/{ds}/chunks', headers=H, json={'document_ids': ids}))
    if r.ok and r.json().get('code') == 0: break
    time.sleep(20)
for _ in range(180):
    docs = []
    for pg in (1, 2, 3):
        j = requests.get(f'{B}/api/v1/datasets/{ds}/documents?page={pg}&page_size=100', headers=H).json()
        if 'data' not in j: print('doclist', str(j)[:300]); break
        r = j['data']; docs += r.get('docs', []) if isinstance(r, dict) else r
    st = [('DONE' if (d.get('progress') or 0) >= 1 or (d.get('chunk_count') or 0) > 0 else str(d.get('run') or d.get('run_status') or d.get('status'))) for d in docs]
    if docs and _ == 0: print('doc keys', sorted(docs[0])[:40], flush=True)
    if not st: break
    if all(s in ('DONE', 'FAIL', '3', '4') for s in st): break
    time.sleep(10)
print('upload ids', len(ids), flush=True); print('ingest s', round(time.time() - t0), 'states', {s: st.count(s) for s in set(st)}, flush=True)
chat = show('chat', requests.post(B + '/api/v1/chats', headers=H, json={'name': 'fansa', 'dataset_ids': [ds], 'llm': {'model_name': LLM}})).json()['data']['id']
cases = json.load(open(os.environ.get('CASES') or 'cases.json', encoding='utf-8'))
if os.environ.get('SMOKE') == '1': cases = cases[:2]
for c in cases:
    t = time.time(); r = requests.post(B + '/api/v1/chat/completions', headers=H, timeout=600, json={'chat_id': chat, 'question': c['q'], 'stream': False})
    try: a = r.json()['data']['answer']
    except Exception: a = f'HTTP {r.status_code} {r.text[:300]}'
    out.append({**c, 'answer': a, 'ms': int((time.time() - t) * 1000)}); print(c['id'], out[-1]['ms'], a[:120].replace('\n', ' '), flush=True)
json.dump(out, open(('rt_' if os.environ.get('CASES') else '') + 'out_ragflow.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
