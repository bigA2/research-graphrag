# AnythingLLM (docker, single-user, Ollama for chat + embeddings). Same corpus, same questions.
import json, os, time, requests, sys
B = 'http://localhost:3001'; out = []
def j(r): print(r.status_code, r.text[:300], flush=True); return r.json()
for _ in range(60):
    try:
        if requests.get(B + '/api/ping', timeout=5).ok: break
    except Exception: pass
    time.sleep(5)
key = requests.post(B + '/api/system/generate-api-key', timeout=30).json(); print('api key created (not printed)')
key = (key.get('apiKey') or {}).get('secret') or key.get('secret'); H = {'Authorization': f'Bearer {key}'}
slug = j(requests.post(B + '/api/v1/workspace/new', json={'name': 'fansa'}, headers=H, timeout=30))['workspace']['slug']
files = sorted(os.listdir('docs')); t0 = time.time()
for f in files:
    txt = open('docs/' + f, encoding='utf-8').read()
    r = requests.post(B + '/api/v1/document/raw-text', headers=H, timeout=300, json={'textContent': txt, 'addToWorkspaces': slug,
        'metadata': {'title': f, 'docSource': txt.split('\n')[1]}})
    if not r.ok: print('upload fail', f, r.status_code, r.text[:200])
print('ingest s', round(time.time() - t0), flush=True)
cases = json.load(open(os.environ.get('CASES') or 'cases.json', encoding='utf-8'))
if os.environ.get('SMOKE') == '1': cases = cases[:2]
for c in cases:
    t = time.time(); r = requests.post(f'{B}/api/v1/workspace/{slug}/chat', headers=H, timeout=600, json={'message': c['q'], 'mode': 'query'})
    a = r.json().get('textResponse', r.text[:500]) if r.ok else f'HTTP {r.status_code} {r.text[:300]}'
    out.append({**c, 'answer': a, 'ms': int((time.time() - t) * 1000)}); print(c['id'], out[-1]['ms'], a[:120].replace('\n', ' '), flush=True)
json.dump(out, open(('rt_' if os.environ.get('CASES') else '') + 'out_anythingllm.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
