"""실거래 행 → 지도용 집계 파일(data/*.json). 표준 라이브러리만 사용합니다.

행 형식(dict): sgg, umd, jibun, name, year(준공), area(전용㎡), floor, date(YYYY-MM-DD), price(만원),
              direct(직거래), cancelled(해제), lease(토지임대부)
"""
import json, os, datetime
from collections import defaultdict, Counter

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
MIN_FLOOR = 4        # 4층 이상
BULK = 5             # 같은 날 같은 단지 5건 이상 = 일괄매각으로 보고 제외
NEW_YEARS = 10       # 준공 10년 이내
SIZES = ((83, 86), (58, 61), (0, 1e9))   # 전용 84㎡, 59㎡, 전체


def back(d, months):
    y, m = divmod(d.year * 12 + d.month - 1 - months, 12)
    last = (datetime.date(y + (m == 11), (m + 1) % 12 + 1, 1) - datetime.timedelta(1)).day
    return datetime.date(y, m + 1, min(d.day, last)) + datetime.timedelta(1)


def dump(o, name):
    with open(os.path.join(ROOT, 'data', name), 'w', encoding='utf-8') as f:
        json.dump(o, f, ensure_ascii=False, separators=(',', ':'))


def build(rows, asof, built, auto):
    look = json.load(open(os.path.join(HERE, 'lookup.json'), encoding='utf-8'))
    hh = json.load(open(os.path.join(HERE, 'households_seoul.json'), encoding='utf-8'))
    y1, m6 = back(asof, 12).isoformat(), back(asof, 6).isoformat()
    newest = asof.isoformat()
    st = Counter(); ok = []
    for r in rows:
        if not y1 <= r['date'] <= newest: continue
        st['total'] += 1
        for k in ('cancelled', 'direct', 'lease'):
            if r[k]: st[k] += 1; break
        else:
            ok.append(r)
    day = Counter((r['sgg'], r['umd'], r['name'], r['date']) for r in ok)
    C = {}
    for r in ok:
        if day[r['sgg'], r['umd'], r['name'], r['date']] >= BULK: st['bulk'] += 1; continue
        if r['floor'] < MIN_FLOOR: st['low'] += 1; continue
        m = look['map'].get(r['sgg'], {})
        u = m.get(r['umd']) or m.get(r['umd'].split()[0])
        if isinstance(u, list): u = u[1].get(r['jibun'], u[0])
        if not u: st['unmapped'] += 1; u = r['sgg'] + '?'
        st['used'] += 1
        k = (u, r['name'], r['year'], r['umd'], r['jibun'])
        if k not in C: C[k] = [[0, 0, 0.0] for _ in range(6)]
        for i, (lo, hi) in enumerate(SIZES):
            if lo <= r['area'] < hi:
                for p in (0, 1):
                    if p == 0 or r['date'] >= m6:
                        s = C[k][i * 2 + p]; s[0] += 1; s[1] += r['price']; s[2] += r['area']
    by, find = defaultdict(list), []
    for (u, n, y, umd, j), s in sorted(C.items()):
        h = 0
        if u[:2] == '11':
            c = hh.get('|'.join((u[:5], umd, j)))
            if c:
                b = min(c, key=lambda t: abs(t[1] - y))
                if abs(b[1] - y) <= 2: h = b[0]
        by[u[:2]].append([u, n, y, h, f'{umd} {j}'.strip(), *[[q[0], round(q[1]), round(q[2], 1)] if q[0] else 0 for q in s]])
        find.append([n, u, umd, s[4][0]])

    def agg(keylen):
        out = {}
        for sido, L in by.items():
            for o in L:
                a = out.setdefault(o[0][:keylen], [[0, 0, 0, None] for _ in range(12)])
                for i in range(6):
                    s = o[5 + i]
                    if not s: continue
                    for age in (0, 1):
                        if age and o[2] < asof.year - NEW_YEARS: continue
                        t = a[i * 2 + age]
                        t[0] += s[0]; t[1] += s[1]; t[2] += s[2]
                        pp = s[1] / s[2]; q = (s[0] >= 3, pp)
                        if t[3] is None or q > t[3][0]: t[3] = (q, [o[1], o[2], o[3], look['names'][o[0][:5]] + ' ' + o[4].rsplit(' ', 1)[0], *s])
        for a in out.values():
            for t in a: t[2] = round(t[2], 1); t[3] = t[3] and t[3][1]
        return out

    os.makedirs(os.path.join(ROOT, 'data'), exist_ok=True)
    for sido, *_ in look['sido']: dump(by.get(sido, []), sido + '.json')
    units = []
    for sido, *_ in look['sido']:
        units += [d[:2] for d in json.load(open(os.path.join(ROOT, 'geo', sido + '.json'), encoding='utf-8'))['dong']]
    find.sort(key=lambda t: -t[3])
    dump({'units': units, 'cx': [t[:3] for t in find]}, 'search.json')
    dump({'asof': newest, 'from': y1, 'from6': m6, 'newYear': asof.year - NEW_YEARS, 'built': built, 'auto': auto, 'stats': dict(st),
          'sido': agg(2), 'sgg': agg(5)}, 'nation.json')
    dump({'built': built}, 'version.json')
    print(newest, dict(st))
    return st
