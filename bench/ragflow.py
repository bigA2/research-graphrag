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
print('routes:', sh("docker exec ragflow-server sh -c \"grep -rhoE \\\"route\('[^']*(register|login|token|add_llm|set_tenant|tenant_info|set_api_key)[^']*'\\\" /ragflow/api | sort -u | head -30\""))
cr = sh("docker exec ragflow-server sh -c \"grep -rlE 'def (crypt|encrypt_password|rsa_encrypt)' /ragflow --include=*.py | head -3\"")
print('crypt files:', cr)
def enc(pw):  # same RSA scheme the web UI uses (public key shipped in the image)
    code = ("import base64,glob;from Cryptodome.PublicKey import RSA;from Cryptodome.Cipher import PKCS1_v1_5;"
            "k=RSA.importKey(open(glob.glob('/ragflow/conf/public.pem')[0]).read(),'Welcome');"
            f"print(base64.b64encode(PKCS1_v1_5.new(k).encrypt(base64.b64encode(b'{pw}'))).decode())")
    return sh(f"docker exec ragflow-server python3 -c \"{code}\"").splitlines()[-1]
pw = enc('bench-pass-1207'); print('enc len', len(pw))
email = 'bench@example.com'
for p in ['/v1/user/register', '/api/v1/user/register', '/api/v1/users/register', '/api/v1/users']:
    r = show('register ' + p, S.post(B + p, json={'nickname': 'bench', 'email': email, 'password': pw}))
    if r.ok and r.json().get('code') == 0: break
auth = None
for p in ['/v1/user/login', '/api/v1/user/login', '/api/v1/users/login', '/api/v1/auth/login']:
    r = show('login ' + p, S.post(B + p, json={'email': email, 'password': pw}))
    if r.ok and r.json().get('code') == 0: auth = r.headers.get('Authorization') or r.json().get('data', {}).get('access_token'); break
print('auth?', bool(auth)); S.headers['Authorization'] = auth or ''
OL = 'http://172.17.0.1:11434'
for typ, name in [('chat', 'qwen2.5:3b'), ('embedding', 'nomic-embed-text')]:
    for p in ['/v1/llm/add_llm', '/api/v1/llm/add_llm', '/api/v1/llms', '/api/v1/models']:
        r = show(f'add {typ} {p}', S.post(B + p, json={'llm_factory': 'Ollama', 'llm_name': name, 'model_type': typ, 'api_base': OL, 'api_key': 'x', 'max_tokens': 8192}))
        if r.ok and r.json().get('code') == 0: break
key = None
for p in ['/v1/system/new_token', '/api/v1/system/new_token', '/api/v1/system/tokens', '/api/v1/tokens']:
    r = show('token ' + p, S.post(B + p, json={}))
    if r.ok and r.json().get('code') == 0: d = r.json()['data']; key = d.get('token') if isinstance(d, dict) else d; break
for p in ['/v1/user/set_tenant_info', '/api/v1/user/tenant_info', '/api/v1/tenant']:
    ti = show('tenant get', S.get(B + '/v1/user/tenant_info'))
    try:
        t = ti.json()['data']; t.update(llm_id='qwen2.5:3b@Ollama', embd_id='nomic-embed-text@Ollama')
        r = show('tenant set ' + p, S.post(B + p, json=t))
        if r.ok and r.json().get('code') == 0: break
    except Exception as e: print('tenant', e)
H = {'Authorization': f'Bearer {key}'}
ds = show('dataset', requests.post(B + '/api/v1/datasets', headers=H, json={'name': 'fansa', 'embedding_model': 'nomic-embed-text@Ollama', 'chunk_method': 'naive'})).json()['data']['id']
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
