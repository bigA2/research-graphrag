"""GEO/SEO audit worker. Runs on a free GitHub runner against a local Ollama model. No keys, public page text only.
usage: python audit.py worker <lane> <shard> <nshards>   -> out_<lane>_<shard>.json
       python audit.py supervise                         -> merges out_*.json, re-audits missing pages, writes GEO.json SEO.json"""
import json, sys, re, glob, time, urllib.request

D = json.load(open('geoseo_input.json', encoding='utf-8'))
PAGES = {p['url']: p for p in D['pages']}
MODEL = 'qwen2.5:7b'
FACTS = ("FansaChat = workflow automation run by chatting. One chat has an ASSISTANT (ideas, answers) and a BUILDER (one sentence -> workflow). "
         "You approve once. Failed runs are spotted in about 10 seconds and FIXED BY ITSELF, so no manual upkeep. 700+ apps, 478 templates, "
         "22 MCP servers, from $15/mo, early access via waitlist. MUST-HIGHLIGHT: 1) fixes broken flows by itself 2) assistant + builder in one chat "
         "3) no manual work / no code 4) 700+ apps. Never claim instant/real time, no invented numbers or customers.")


def system(lane):
    return (f"You are the {lane} auditor, one of 6 supervised audit groups. Checklist from our {lane} skill:\n{D['rubric'][lane]}\n\n"
            f"Product facts:\n{FACTS}\n\nFor EACH page give an honest {lane} score 0-10, the 3 biggest {lane} issues and 3 concrete fixes "
            "(exact wording to add where useful). Say whether the 4 must-highlight messages are clear. Output ONLY one JSON object keyed by "
            'page url: {"<url>":{"score":n,"issues":[...],"fixes":[...],"messages_ok":true|false}}')


def ask(lane, urls):
    tasks = {u: {k: v for k, v in PAGES[u].items() if k != 'url'} for u in urls}
    prompt = 'Audit these pages:\n\n' + '\n\n'.join(f'### {u}\n{json.dumps(t, ensure_ascii=False)}' for u, t in tasks.items())
    body = {'model': MODEL, 'stream': False, 'format': 'json', 'options': {'num_ctx': 12288, 'temperature': 0.2, 'num_predict': 1800},
            'messages': [{'role': 'system', 'content': system(lane)}, {'role': 'user', 'content': prompt}]}
    r = urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:11434/api/chat', data=json.dumps(body).encode(),
                                                      headers={'content-type': 'application/json'}), timeout=1500)
    txt = json.loads(r.read())['message']['content']
    try: j = json.loads(txt)
    except Exception: j = json.loads(txt[txt.index('{'):txt.rindex('}') + 1])
    return {u: v for u, v in j.items() if u in tasks and isinstance(v, dict) and 'score' in v}


def run(lane, urls, out):
    done = {}
    for i in range(0, len(urls), 2):          # 2 pages per call keeps a 7B model accurate
        b = urls[i:i + 2]
        for attempt in range(2):
            try: got = ask(lane, b); done.update(got); break
            except Exception as e: print('retry', lane, b, str(e)[:120], flush=True); time.sleep(3)
        print(lane, len(done), '/', len(urls), flush=True)
    json.dump(done, open(out, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    return done


if sys.argv[1] == 'worker':
    lane, k, n = sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
    urls = D['todo'][lane][k::n]
    run(lane, urls, f'out_{lane}_{k}.json')
else:  # supervisor: merge, then re-audit anything a worker dropped
    for lane in ('GEO', 'SEO'):
        allr = {}
        for f in glob.glob(f'parts/**/out_{lane}_*.json', recursive=True): allr.update(json.load(open(f, encoding='utf-8')))
        miss = [u for u in D['todo'][lane] if u not in allr]
        print(lane, 'merged', len(allr), 'missing', len(miss), flush=True)
        if miss: allr.update(run(lane, miss, f'fix_{lane}.json'))
        json.dump(allr, open(f'{lane}.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
        sc = [v['score'] for v in allr.values() if isinstance(v.get('score'), (int, float))]
        print(lane, len(allr), '/', len(D['todo'][lane]), 'avg', round(sum(sc) / max(1, len(sc)), 1), flush=True)
