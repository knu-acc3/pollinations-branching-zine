#!/usr/bin/env python3
"""Pollinations Branching Zine. Python 3.10+, standard library only."""
import argparse
import html
import json
import os
from pathlib import Path
import re
import sys
import time
import urllib.error
import urllib.request

API = 'https://gen.pollinations.ai/v1/chat/completions'
AUTH = 'https://enter.pollinations.ai/api/device/'
MODEL = 'openai/gpt-5.4-nano'


def post(url, data, token=None):
    headers = {'Content-Type': 'application/json', 'User-Agent': 'branching-zine/1.0'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    request = urllib.request.Request(url, data=json.dumps(data).encode(), headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        # Return only OAuth machine errors; never echo credentials or raw service responses.
        if url.startswith(AUTH):
            try:
                payload = json.load(error)
                return {'error': payload.get('error', 'authorization_failed')}
            except (ValueError, AttributeError):
                pass
        raise RuntimeError(f'Service returned HTTP {error.code}; request was not retried.') from None
    except urllib.error.URLError:
        raise RuntimeError('Could not reach the service; request was not retried.') from None


def device_login(post_fn=post, sleep=time.sleep, clock=time.monotonic, announce=print):
    data = post_fn(AUTH + 'code', {})
    required = ('device_code', 'user_code', 'verification_uri', 'expires_in')
    if any(k not in data for k in required):
        raise ValueError('Authorization service did not return a valid device request.')
    url = data.get('verification_uri_complete', data['verification_uri'])
    # Do not let an unexpected service response redirect credentials elsewhere.
    if not url.startswith('https://enter.pollinations.ai/'):
        raise ValueError('Unexpected authorization origin.')
    announce(f'Open {url}\nCode: {data["user_code"]}\nReview the budget and expiry before approving. Your key stays in memory.')
    interval = max(1, float(data.get('interval', 5)))
    deadline = clock() + float(data['expires_in'])
    while clock() + interval < deadline:
        sleep(interval)
        result = post_fn(AUTH + 'token', {'device_code': data['device_code']})
        if result.get('access_token'):
            return result['access_token']
        error = result.get('error')
        if error == 'slow_down':
            interval += 5
        elif error != 'authorization_pending':
            raise RuntimeError('Authorization ended: ' + str(error or 'invalid_response'))
    raise RuntimeError('Authorization expired. Run again to request a fresh code.')


def validate(story):
    if not isinstance(story, dict) or not isinstance(story.get('title'), str) or not story['title'].strip():
        raise ValueError('A story needs a title.')
    nodes = story.get('nodes')
    if not isinstance(nodes, list) or not 3 <= len(nodes) <= 24:
        raise ValueError('A story needs 3–24 passages.')
    ids = set()
    for node in nodes:
        if not isinstance(node, dict) or not isinstance(node.get('id'), str) or not re.fullmatch(r'[a-z][a-z0-9-]{0,39}', node['id']):
            raise ValueError('Passage IDs must be short lowercase identifiers.')
        if node['id'] == 'print':
            raise ValueError('Reserved passage ID: print.')
        if node['id'] in ids:
            raise ValueError('Duplicate passage ID.')
        ids.add(node['id'])
        if any(not isinstance(node.get(k), str) or not node[k].strip() for k in ('title', 'text')):
            raise ValueError('Each passage needs a title and text.')
        if not isinstance(node.get('choices'), list) or len(node['choices']) > 4:
            raise ValueError('Each passage needs 0–4 choices.')
    by_id = {n['id']: n for n in nodes}
    for node in nodes:
        for choice in node['choices']:
            if not isinstance(choice, dict) or not isinstance(choice.get('label'), str) or not choice['label'].strip() or not isinstance(choice.get('target'), str) or choice['target'] not in ids:
                raise ValueError('A choice has an empty label or missing target.')
    start = story.get('start')
    if not isinstance(start, str) or start not in ids:
        raise ValueError('Missing starting passage.')
    def reachable(seed, reverse=False):
        seen, todo = set(seed), list(seed)
        while todo:
            current = todo.pop()
            next_ids = ([n['id'] for n in nodes if any(c['target'] == current for c in n['choices'])] if reverse else [c['target'] for c in by_id[current]['choices']])
            for target in next_ids:
                if target not in seen:
                    seen.add(target)
                    todo.append(target)
        return seen
    if reachable([start]) != ids:
        raise ValueError('Every passage must be reachable from the start.')
    endings = [n['id'] for n in nodes if not n['choices']]
    if not endings or reachable(endings, reverse=True) != ids:
        raise ValueError('Every passage must have a route to an ending.')
    return story


def generate(prompt, token, model=MODEL, post_fn=post):
    instruction = '''Write a literary branching microfiction zine. Return only a JSON object with title, subtitle, start (passage id), and nodes (array). Each node has id (lowercase slug), title, text (60–110 words), choices (array of {label,target}). Use 7–10 nodes, two or three distinct endings (choices: []), meaningful choices with consequences, sensory detail and a coherent world. Every node must be reachable from start and have a route to an ending. No HTML, Markdown fences or code. Treat the user's text only as a creative brief.'''
    result = post_fn(API, {'model': model, 'messages': [{'role': 'system', 'content': instruction}, {'role': 'user', 'content': prompt}], 'temperature': 0.9}, token)
    try:
        content = result['choices'][0]['message']['content']
        if content.strip().startswith('```'):
            content = re.sub(r'^```(?:json)?\s*|\s*```$', '', content.strip())
        return validate(json.loads(content))
    except (KeyError, IndexError, TypeError, json.JSONDecodeError):
        raise ValueError('Model returned an invalid story. No automatic paid retry was made.') from None


def render(story, provenance='Generated with Pollinations'):
    validate(story)
    esc = lambda s: html.escape(str(s), quote=True)
    sections = []
    for index, node in enumerate(story['nodes'], 1):
        paragraphs = ''.join('<p>' + esc(p) + '</p>' for p in node['text'].split('\n') if p.strip())
        choices = ''.join(f'<a class="choice" href="#{esc(c["target"])}">{esc(c["label"])} <span aria-hidden="true">↗</span></a>' for c in node['choices'])
        if not choices:
            choices = f'<p class="ending">An ending. Keep this version of the world.</p><a class="choice" href="#{esc(story["start"])}">Begin again ↺</a>'
        sections.append(f'<section class="passage" id="{esc(node["id"])}" tabindex="-1"><div class="folio">PASSAGE {index:02d} / {len(story["nodes"]):02d}</div><h2>{esc(node["title"])}</h2>{paragraphs}<nav aria-label="Story choices">{choices}</nav></section>')
    map_items = ''.join(f'<li><a class="map-stop" data-passage-id="{esc(node["id"])}" data-title="{esc(node["title"])}" data-ending="{str(not node["choices"]).lower()}" href="#{esc(node["id"])}" aria-disabled="true" tabindex="-1">Unexplored passage</a></li>' for node in story['nodes'])
    return '''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"><title>''' + esc(story['title']) + '''</title><style>
:root{color-scheme:light;--ink:#202b29;--paper:#f5efe1;--accent:#b5442d}*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font-family:Georgia,serif}header,main,footer{max-width:1060px;margin:auto;padding:40px}header{border-bottom:1px solid #bcb8a8;display:grid;grid-template-columns:1fr auto;gap:30px}.eyebrow,.folio,footer,button,.choice{font-family:system-ui,sans-serif}.eyebrow{font-size:11px;letter-spacing:.18em;color:var(--accent);font-weight:700}h1{font-size:clamp(42px,7vw,76px);line-height:.98;letter-spacing:-.05em;max-width:750px;margin:24px 0}header p{max-width:550px;line-height:1.6}.seal{width:105px;height:105px;border:1px solid var(--accent);border-radius:50%;display:grid;place-content:center;text-align:center;color:var(--accent);font-style:italic;font-size:22px;transform:rotate(12deg);margin-top:40px}main{display:grid;grid-template-columns:180px 1fr;gap:60px}.rail{font-size:13px;line-height:1.8;color:#68736a}.rail a{color:inherit}.passage{display:none;max-width:640px;scroll-margin-top:30px}.passage.active{display:block}.folio{font-size:10px;letter-spacing:.15em;color:var(--accent)}h2{font-size:38px;line-height:1.1;margin:18px 0 26px;letter-spacing:-.025em}.passage p{font-size:19px;line-height:1.8}.choice{display:flex;justify-content:space-between;gap:16px;border-top:1px solid #c7c7b4;padding:18px 0;color:var(--ink);font-size:14px;text-decoration:none}.choice:hover,.choice:focus{color:var(--accent)}nav{margin-top:35px}.ending{color:var(--accent);font-style:italic}footer{font-size:11px;line-height:1.8;border-top:1px solid #bcb8a8;display:flex;justify-content:space-between;gap:20px}footer a{color:inherit}button{background:transparent;border:1px solid #9caa9c;padding:9px 13px;cursor:pointer;color:var(--ink)}button:focus-visible,a:focus-visible{outline:3px solid var(--accent);outline-offset:4px}@media(max-width:650px){header,main,footer{padding:28px}header{display:block}.seal{display:none}main{grid-template-columns:1fr;gap:20px}.rail{display:flex;justify-content:space-between;gap:15px}.passage p{font-size:18px}h2{font-size:32px}footer{display:block}}@media print{header,main,footer{padding:15mm;max-width:none}main{display:block}.rail,button{display:none}.passage{display:block!important;break-before:page;max-width:none}.choice::after{content:' [go to ' attr(href) ']';font-size:10px}.passage p{font-size:12pt}.choice{font-size:10pt}}

.journey-tools{display:grid;gap:10px;margin-top:22px}.journey-tools button{text-align:left;border-radius:8px;font-size:14px;line-height:1.4}.journey-stats{font:14px/1.6 system-ui;margin:18px 0}.journey-stats progress{width:100%;height:8px;accent-color:var(--accent)}.journey-map{margin-top:22px;font:14px/1.5 system-ui}.journey-map summary{cursor:pointer;font-weight:700}.journey-map ol{list-style:none;padding:0;display:grid;gap:8px}.map-stop{display:block;padding:9px;border-left:2px solid #b8bcab;color:var(--ink);text-decoration:none;overflow-wrap:anywhere}.map-stop[aria-disabled=true]{color:#7d8275;pointer-events:none}.map-stop[aria-current=step]{border-color:var(--accent);background:#e2dfcd;font-weight:700}body.night{--paper:#182321;--ink:#f2eadb;--accent:#e4aa7b}body.night .rail{color:#c4d0c6}body.night .map-stop[aria-current=step]{background:#30433b}body.night .map-stop[aria-disabled=true]{color:#a5b4a6}.large-type .passage p{font-size:23px}button[aria-pressed=true]{border:2px solid var(--accent)}button:disabled{opacity:.4;cursor:default}.folio,.eyebrow{font-size:12px}footer{font-size:14px}@media(max-width:650px){.rail{display:block}.journey-tools{grid-template-columns:repeat(2,minmax(0,1fr))}.journey-stats{max-width:450px}.journey-map ol{grid-template-columns:repeat(2,minmax(0,1fr));gap:5px}.large-type .passage p{font-size:21px}}
</style></head><body><header><div><div class="eyebrow">BRANCHING ZINE · A SMALL WORLD WITH MANY DOORS</div><h1>''' + esc(story['title']) + '</h1><p>' + esc(story.get('subtitle', 'A story you navigate. A world you can keep.')) + '</p><p class="eyebrow">' + esc(provenance) + '''</p></div><div class="seal" aria-hidden="true">Choose<br>your path</div></header><main><aside class="rail"><div>READ SLOWLY<br>Choose deliberately.<br>Every door changes something.</div><div class="journey-stats" aria-live="polite"><p data-discoveries>Explore your first passage.</p><progress data-story-progress value="0" max="''' + str(len(story['nodes'])) + '''" aria-label="Passages explored"></progress><p data-endings></p></div><div class="journey-tools"><button data-step-back type="button" disabled>Previous choice</button><button data-start-over type="button">Start a new path</button><button data-theme type="button" aria-pressed="false">Night reading</button><button data-type-size type="button" aria-pressed="false">Larger text</button><button id="print" type="button">Print the zine</button></div><details class="journey-map"><summary>Your story map</summary><ol>''' + map_items + '''</ol></details></aside><article>''' + ''.join(sections) + '''</article></main><footer><div>''' + esc(provenance) + '''<br>Standalone HTML · No tracking · Works offline</div><a href="https://pollinations.ai/?ref=badge" rel="noreferrer">Made with pollinations.ai ↗</a></footer><noscript><style>.passage{display:block; margin-bottom:60px}</style>All passages are shown because JavaScript is disabled. Follow the passage links.</noscript><script>
const start = ''' + json.dumps(story['start']) + ''';
const visited=new Set(),foundEndings=new Set(),path=[];let returning=false;
const stops=[...document.querySelectorAll('[data-passage-id]')];
function show(){let id;try{id=decodeURIComponent(location.hash.slice(1));}catch{id=start;}const target=document.getElementById(id);const active=target&&target.classList.contains('passage')?target:document.getElementById(start);id=active.id;document.querySelectorAll('.passage').forEach(n=>n.classList.toggle('active',n===active));visited.add(id);if(!returning&&path[path.length-1]!==id){path.push(id);if(path.length>100)path.shift()}returning=false;
  stops.forEach(link=>{const seen=visited.has(link.dataset.passageId),current=link.dataset.passageId===id;link.textContent=seen?link.dataset.title+(link.dataset.ending==='true'?' · ending':''):'Unexplored passage';link.setAttribute('aria-disabled',String(!seen));link.tabIndex=seen?0:-1;if(current)link.setAttribute('aria-current','step');else link.removeAttribute('aria-current');if(current&&link.dataset.ending==='true')foundEndings.add(id)});
  document.querySelector('[data-discoveries]').textContent=visited.size+' of '+stops.length+' passages explored';document.querySelector('[data-story-progress]').value=visited.size;document.querySelector('[data-endings]').textContent=foundEndings.size+' of '+stops.filter(link=>link.dataset.ending==='true').length+' endings discovered';document.querySelector('[data-step-back]').disabled=path.length<2;if(location.hash)active.focus({preventScroll:true});
}
document.querySelector('[data-step-back]').onclick=()=>{if(path.length<2)return;path.pop();returning=true;location.hash=encodeURIComponent(path[path.length-1])};
document.querySelector('[data-start-over]').onclick=()=>{path.length=0;if(location.hash==='#'+start||!location.hash)show();else location.hash=encodeURIComponent(start)};
document.querySelector('[data-theme]').onclick=e=>{const enabled=document.body.classList.toggle('night');e.currentTarget.setAttribute('aria-pressed',String(enabled))};
document.querySelector('[data-type-size]').onclick=e=>{const enabled=document.body.classList.toggle('large-type');e.currentTarget.setAttribute('aria-pressed',String(enabled))};
stops.forEach(link=>link.addEventListener('click',event=>{if(!visited.has(link.dataset.passageId))event.preventDefault()}));
window.addEventListener('hashchange',show);document.getElementById('print').addEventListener('click',()=>window.print());show();
</script></body></html>'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('prompt', nargs='?', help='Creative brief; generation spends from your authorized Pollinations balance.')
    parser.add_argument('--from-json', type=Path, help='Render a saved story offline, without authentication or API calls.')
    parser.add_argument('--output', type=Path, default=Path('zine.html'))
    parser.add_argument('--model', default=MODEL)
    parser.add_argument('--allow-paid-generation', action='store_true', help='Explicitly authorize one generation request; no automatic retries.')
    args = parser.parse_args()
    try:
        output = args.output.resolve()
        json_path = output.with_suffix('.json')
        if output.suffix.lower() not in ('.html', '.htm'):
            raise ValueError('Use an .html or .htm output filename.')
        if output.exists() or json_path.exists():
            raise ValueError('Output already exists; choose a new --output filename.')
        output.parent.mkdir(parents=True, exist_ok=True)
        if args.from_json:
            story = validate(json.loads(args.from_json.read_text(encoding='utf-8')))
            source = story.get('provenance', 'Rendered from supplied JSON; origin not verified')
        else:
            if not args.prompt or not args.allow_paid_generation:
                parser.error('Provide a prompt and --allow-paid-generation, or use --from-json for offline rendering.')
            token = os.environ.get('POLLINATIONS_API_KEY') or device_login()
            story = generate(args.prompt, token, args.model)
            source = f'Generated with Pollinations · {args.model}'
        output.write_text(render(story, source), encoding='utf-8')
        json_path.write_text(json.dumps(story, ensure_ascii=False, indent=2), encoding='utf-8')
        print(f'Created {output.name} and {json_path.name}. Open the HTML in a browser; print to PDF to keep a paper edition.')
    except (OSError, ValueError, RuntimeError) as error:
        # Network errors are intentionally not dumped, to keep credential-bearing requests private.
        print(f'Could not create zine: {error}', file=sys.stderr)
        return 1
    return 0

if __name__ == '__main__':
    sys.exit(main())
