import json, sys, time, urllib.request
P = 'https://gitlab.com/api/v4/projects/90715478/pipelines/3244704237'
seen = {}
while True:
    try:
        pl = json.load(urllib.request.urlopen(P, timeout=30))
        jobs = json.load(urllib.request.urlopen(P + '/jobs?per_page=100', timeout=30))
    except Exception as e:
        time.sleep(60); continue
    for j in jobs:
        if j['status'] in ('success', 'failed', 'canceled', 'skipped') and seen.get(j['name']) != j['status']:
            seen[j['name']] = j['status']
            print(time.strftime('%H:%M'), j['status'].upper(), j['name'], j['web_url'] if j['status'] == 'failed' else '', flush=True)
    if pl['status'] not in ('running', 'pending', 'created', 'waiting_for_resource', 'preparing'):
        print('PIPELINE', pl['status'], flush=True); break
    time.sleep(180)
