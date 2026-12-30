#!/usr/bin/env python3
"""Genera prodotti-scelti.json dal catalogo pubblico di nexotech.it.
Uso: python3 generate_prodotti_scelti.py [percorso_output]
Solo libreria standard Python. Non pubblica nulla.
"""
import json, re, sys, os, tempfile, time, urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

def fetch_category(c):
    items=[]
    url=f'https://www.nexotech.it/shop/{c}?format=json'
    seen=set()
    while url:
        if url in seen: raise RuntimeError('Paginazione ripetuta: '+url)
        seen.add(url)
        last=None
        for attempt in range(3):
            try:
                req=urllib.request.Request(url,headers={'User-Agent':'Mozilla/5.0','Cache-Control':'no-cache'})
                with urllib.request.urlopen(req,timeout=45) as r:
                    d=json.load(r)
                break
            except Exception as e:
                last=e
                if attempt<2: time.sleep(2*(attempt+1))
        else:
            raise RuntimeError(f'Lettura fallita: {url}: {last}')
        if not isinstance(d.get('items'),list):
            raise RuntimeError('JSON inatteso: '+url)
        items.extend(d['items'])
        p=d.get('pagination') or {}
        url=('https://www.nexotech.it'+p['nextPageUrl']+'&format=json') if p.get('nextPage') else None
    return {'items':items}

# ---------- feed ----------
cats = ['smartphone','tablet','notebook','desktop-all-in-one','smartwatch-wearable','stampanti','audio-accessori']
brands = ['Apple','Samsung','Lenovo','Motorola','Epson']

def brand_of(x):
    for b in brands:
        if b in (x.get('tags') or []): return b
    first = x['title'].split()[0]
    return first if first in brands else first.title()

def short(x, b):
    t = x['title'].replace('™','').replace('®','')
    if t.lower().startswith(b.lower()+' '): t = t[len(b)+1:]
    # shorten well-known model names while preserving the actual model
    patterns = [
      r'(moto g\d+)', r'(Galaxy A\d+(?: 5G)?)', r'(Galaxy Tab A\d+\+?)', r'(Tab Mediatek)',
      r'(IdeaPad Slim 3 \w+)', r'(ThinkCentre neo \w+ Gen \d+)', r'(V100t)',
      r'(Galaxy Watch\d+)', r'(Watch SE \d+)', r'(EcoTank ET-\d+)', r'(Moto Buds \d+)',
    ]
    for p in patterns:
        m = re.search(p, t, re.I)
        if m:
            s = m.group(1)
            if s == 'Tab Mediatek':
                mm = re.search(r'\[([\d.]+)\]', t)
                return 'Tab ' + (mm.group(1).replace('.', ',') + ' pollici' if mm else 'Mediatek')
            if s == 'V100t':
                cpu = re.search(r'Core (i\d)', t)
                return 'V100t Tower' + (' Core '+cpu.group(1) if cpu else '')
            if s.lower().startswith('moto '): s = 'Moto ' + s[5:]
            return s
    return t if len(t) <= 40 else t[:37].rsplit(' ',1)[0]

data = {}
counts = {}
for c in cats:
    d = fetch_category(c)
    rows = []
    for x in d.get('items',[]):
        if x.get('workflowState') != 1 or x.get('visibility') in ('hidden','hidden-page'): continue
        if not str(x.get('fullUrl','')).startswith('/shop/p/'): continue
        pics = x.get('items') or []
        def vprice(v):
            p=float((v.get('priceMoney') or {}).get('value') or 0)
            sale=float((v.get('salePriceMoney') or {}).get('value') or 0)
            return sale if v.get('onSale') and sale>0 else p
        variants=(x.get('structuredContent',{}).get('variants') or [])
        for v in sorted(variants,key=vprice):
            q = v.get('qtyInStock') or 0
            if not (v.get('unlimited') or q > 0): continue
            price = float(v['priceMoney']['value'])
            if v.get('onSale') and float(v.get('salePriceMoney',{}).get('value') or 0) > 0:
                price = float(v['salePriceMoney']['value'])
            if price <= 0 or not pics: continue
            b = brand_of(x)
            rows.append(dict(brand=b, name=short(x,b), full_title=x['title'], price_value=price,
                price=f'{price:,.2f}'.replace(',','X').replace('.',',').replace('X','.')+' €',
                stock=q, unlimited=bool(v.get('unlimited')), workflow_state=x.get('workflowState'),
                category=c, sku=v.get('sku'), url='https://www.nexotech.it'+x['fullUrl'],
                image=pics[0]['assetUrl']+'?format=750w'))
            break
    # use lowest available price for each product
    data[c] = sorted(rows,key=lambda r:r['price_value'])
    counts[c] = len({r['url'] for r in rows})

chosen=[]
def add(r):
    if any(p['url']==r['url'] or (p['brand'],p['name'].lower())==(r['brand'],r['name'].lower()) for p in chosen):
        return False
    chosen.append(r); return True

def candidates(c):
    rows=data[c]
    return [r for r in rows if r['stock']>=5 or r['unlimited']] or rows

for c in cats[:6]:
    for r in candidates(c):
        if add(r): break
for c in ['audio-accessori','smartphone','tablet','stampanti','smartwatch-wearable']:
    if len(chosen)>=8: break
    used={p['brand'] for p in chosen}
    opts=candidates(c)
    for r in sorted(opts,key=lambda r:(r['brand'] in used, r['price_value'])):
        if add(r): break

feed=dict(generated_at=datetime.now(ZoneInfo('Europe/Rome')).isoformat(timespec='seconds'),
          source='https://www.nexotech.it',categories=counts,products=chosen)
if len(chosen)<4:
    raise SystemExit('Meno di 4 prodotti validi: file non aggiornato.')
out=sys.argv[1] if len(sys.argv)>1 else 'prodotti-scelti.json'
folder=os.path.dirname(os.path.abspath(out))
fd,tmp=tempfile.mkstemp(prefix='.prodotti-',dir=folder)
with os.fdopen(fd,'w',encoding='utf-8') as f:
    json.dump(feed,f,ensure_ascii=False,indent=2)
    f.write(chr(10))
os.chmod(tmp,0o644)
os.replace(tmp,out)
print(f'{out}: {len(chosen)} prodotti, {feed["generated_at"]}')
