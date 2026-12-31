"""국토교통부 아파트 매매 실거래가 API(공공데이터포털 15126469)에서 최근 13개월을 전국 수집한 뒤 집계합니다.
받은 자료는 저장소의 trade-cache 브랜치에 보관해, 중간에 끊겨도 다음 실행이 이어받습니다.
최근 2개월은 매번, 그 이전 달은 오래된 순서로 다시 받아 뒤늦은 신고·계약 해제를 반영합니다. 환경변수 MOLIT_API_KEY 필요."""
import os, re, sys, time, datetime, json, random, gzip, subprocess, tempfile, threading, urllib.request, urllib.parse, urllib.error
import xml.etree.ElementTree as ET
from build import build, HERE, ROOT

BASE = 'https://apis.data.go.kr/1613000/'
APIS = [('15126469 매매 실거래가', BASE + 'RTMSDataSvcAptTrade/getRTMSDataSvcAptTrade'),
        ('15126468 매매 실거래가 상세', BASE + 'RTMSDataSvcAptTradeDev/getRTMSDataSvcAptTradeDev')]   # 신청된 쪽을 자동 선택
URL = APIS[0][1]
KST = datetime.timezone(datetime.timedelta(hours=9))
PAGE = 1000
WORKERS = 4
TRIES = 3
BUDGET = 65 * 60      # 새 요청을 시작하는 시간 한도(초). 작업 제한 90분 안에 저장·배포까지 끝내기 위함
MAX_FAIL = 25         # 연속 실패가 이만큼이면 접속 장애로 보고 이번 실행을 마칩니다
BRANCH = 'trade-cache'
MISS_OK = 10          # 전국 3,328개(지역×월) 중 이만큼까지 비어도 지도를 갱신합니다. 단 최근 2개월은 모두 있어야 합니다
FIELDS = ('umd', 'jibun', 'name', 'year', 'area', 'floor', 'price', 'date', 'direct', 'cancelled', 'lease')


class Stop(Exception): pass


WHY = {'20': '활용신청이 승인되지 않았습니다', '22': '하루 호출 한도를 넘었습니다. 내일 다시 실행하십시오',
       '30': '인증키가 틀렸거나 아직 등록 처리 전입니다. 키를 다시 복사하거나 1~2시간 뒤 실행하십시오',
       '31': '인증키 사용 기한이 끝났습니다', '32': '등록되지 않은 IP입니다', '29': '차단된 IP입니다',
       401: '인증키가 틀렸거나 아직 등록 처리 전입니다. 키를 다시 복사하거나 1~2시간 뒤 실행하십시오',
       403: '접근 거부'}


def parse(xml, sgg):
    root = ET.fromstring(xml)
    code = (root.findtext('.//resultCode') or root.findtext('.//returnReasonCode') or '').strip()
    msg = root.findtext('.//resultMsg') or root.findtext('.//returnAuthMsg') or root.findtext('.//errMsg') or ''
    if code.strip('0'):   # 정상은 00 또는 000
        raise Stop(f'API 오류 {code} {msg}: {WHY[code]}') if code in WHY else RuntimeError(f'API {code} {msg}')
    if not code: raise RuntimeError('응답 형식 이상')
    out = []
    for i in root.iter('item'):
        g = lambda k: (i.findtext(k) or '').strip()
        try:
            out.append(dict(sgg=sgg, umd=g('umdNm'), jibun=g('jibun'), name=g('aptNm'), year=int(g('buildYear') or 0),
                            area=float(g('excluUseAr')), floor=int(g('floor') or 0), price=int(g('dealAmount').replace(',', '')),
                            date=f"{int(g('dealYear')):04d}-{int(g('dealMonth')):02d}-{int(g('dealDay')):02d}",
                            direct=g('dealingGbn') == '직거래', cancelled=bool(g('cdealType') or g('cdealDay')), lease=g('landLeaseholdGbn') == 'Y'))
        except ValueError: pass
    return out, int(root.findtext('.//totalCount') or 0)


def reply(e, key):
    """서버가 보낸 오류 원문. 인증키는 지웁니다."""
    try: t = e.read(2000).decode('utf-8', 'replace')
    except Exception: return ''
    for k in {key, urllib.parse.quote(key, safe=''), urllib.parse.quote_plus(key), urllib.parse.quote(key)}: t = t.replace(k, '(인증키)')
    return ' '.join(re.sub(r'<[^>]+>', ' ', t).split())[:200]


def get(key, sgg, ym):
    rows, page = [], 1
    while True:
        q = urllib.parse.urlencode(dict(serviceKey=key, LAWD_CD=sgg, DEAL_YMD=ym, pageNo=page, numOfRows=PAGE))
        for t in range(TRIES):
            time.sleep(0.1 + random.random() * 0.2)
            try:
                with urllib.request.urlopen(f'{URL}?{q}', timeout=25) as r: got, total = parse(r.read(), sgg)
                break
            except Stop: raise
            except urllib.error.HTTPError as e:
                if e.code in WHY: raise Stop(f'HTTP {e.code} {WHY[e.code]} / 서버 응답: {reply(e, key) or "없음"}')
                why = f'HTTP {e.code}'
            except Exception as e:
                why = str(e) if isinstance(e, RuntimeError) else type(e).__name__   # 주소에 키가 있어 원문은 남기지 않음
            if t == TRIES - 1: raise RuntimeError(f'{sgg} {ym} 수집 실패({TRIES}회): {why}')
            time.sleep(min(60, 3 * 2 ** t) + random.random() * 2)
        rows += got
        if page * PAGE >= total: return rows
        page += 1


def git(*a, cwd=None):
    return subprocess.run(['git', *a], cwd=cwd or ROOT, capture_output=True)


def load():
    """이전 실행에서 받아 둔 자료: {"시군구|연월": [받은 시각, 행 목록]}"""
    if git('fetch', '--depth=1', 'origin', BRANCH).returncode: return {}
    p = git('show', 'FETCH_HEAD:trades.json.gz')
    try: return json.loads(gzip.decompress(p.stdout)) if p.returncode == 0 else {}
    except (ValueError, OSError, EOFError): return {}


def save(cache):
    """이력이 쌓이지 않도록 커밋 하나로 된 별도 브랜치를 매번 교체합니다. 지도 파일이 있는 main은 건드리지 않습니다."""
    with tempfile.TemporaryDirectory() as d:
        f = os.path.join(d, 'trades.json.gz')
        with open(f, 'wb') as o: o.write(gzip.compress(json.dumps(cache, ensure_ascii=False, separators=(',', ':')).encode(), 6, mtime=0))
        blob = git('hash-object', '-w', f).stdout.decode().strip()
        tree = subprocess.run(['git', 'mktree'], cwd=ROOT, input=f'100644 blob {blob}\ttrades.json.gz\n'.encode(), capture_output=True).stdout.decode().strip()
        c = git('-c', 'user.name=github-actions[bot]', '-c', 'user.email=41898282+github-actions[bot]@users.noreply.github.com', 'commit-tree', tree, '-m', '수집 자료').stdout.decode().strip()
        p = git('push', '--force', 'origin', f'{c}:refs/heads/{BRANCH}') if c else None
        if not p or p.returncode: note('warning', '받은 자료 저장 실패', '다음 실행은 처음부터 다시 받습니다')


def note(kind, title, msg): print(f'::{kind} title={title}::{msg}', flush=True)


def months(y, m, n=13):
    out = []
    for _ in range(n): out.append(f'{y}{m:02d}'); y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    return out


def check(key, ym):
    global URL
    errs = []
    for name, URL in APIS:
        try: print(f'사용 API: {name}, 서울 종로구 {ym}', len(get(key, '11110', ym)), '건', flush=True); return
        except (Stop, RuntimeError) as e: errs.append(f'[{name}] {e}')
    raise Stop(' '.join(errs))


def collect(key, cache, todo, start):
    """할 일을 순서대로 받습니다. 일부가 실패해도 나머지는 계속합니다. (받은 수, 실패 수, 중단 사유)를 돌려줍니다."""
    lock, it, st = threading.Lock(), iter(todo), dict(ok=0, bad=0, run=0, why='', last='', failed=[])

    def work():
        while True:
            with lock:
                if st['why']: return
                if time.time() - start > BUDGET: st['why'] = '시간 한도'; return
                k = next(it, None)
            if k is None: return
            sgg, ym = k.split('|')
            try: rows = [[r[f] for f in FIELDS] for r in get(key, sgg, ym)]
            except Stop as e:
                with lock: st['why'] = str(e)
                return
            except Exception as e:
                with lock:
                    st['bad'] += 1; st['run'] += 1; st['failed'].append(k); st['last'] = str(e)
                    if st['run'] >= MAX_FAIL: st['why'] = f'연속 접속 실패: {e}'
                continue
            with lock:
                cache[k] = [int(time.time()), rows]; st['ok'] += 1; st['run'] = 0
                if st['ok'] % 200 == 0: print(f"{st['ok']}/{len(todo)} 받음, 실패 {st['bad']}, {int(time.time() - start)}초", flush=True)
    ts = [threading.Thread(target=work) for _ in range(WORKERS)]
    for t in ts: t.start()
    for t in ts: t.join()
    return st


def main():
    key = urllib.parse.unquote(os.environ.get('MOLIT_API_KEY', '').strip())   # 인코딩·디코딩 키 모두 허용
    if not key: raise Stop('MOLIT_API_KEY가 없습니다')
    start, now = time.time(), datetime.datetime.now(KST)
    git('config', 'rebase.autoStash', 'true')   # 뒤따르는 실행 기록 단계가 바뀐 시세 파일 때문에 멈추지 않게 함
    codes = list(json.load(open(os.path.join(HERE, 'lookup.json'), encoding='utf-8'))['names'])
    yms = months(now.year, now.month)
    cache = load()
    keep = set(months(now.year, now.month, 14))
    cache = {k: v for k, v in cache.items() if k.split('|')[1] in keep}
    every = [f'{c}|{ym}' for ym in yms for c in codes]
    # 순서: 한 번도 못 받은 것 → 최근 2개월 → 나머지를 받은 지 오래된 순. 최근 2개월은 3시간, 그 이전은 20시간 안에 받았으면 건너뜀
    todo = [k for k in every if k not in cache]
    old = [k for k in every if k in cache and start - cache[k][0] > (3 if k.split('|')[1] in yms[:2] else 20) * 3600]
    todo += sorted(old, key=lambda k: (k.split('|')[1] not in yms[:2], cache[k][0]))
    try:
        check(key, yms[1])
        st = collect(key, cache, todo, start)
        for wait in (20, 60):   # 연결이 끊겨 실패한 것만 같은 실행 안에서 다시 받습니다
            if not st['failed'] or st['why']: break
            time.sleep(wait)
            ok, st = st['ok'], collect(key, cache, st['failed'], start)
            st['ok'] += ok
        if st['ok']: save(cache)
        print('이번 실행', st, flush=True)
        if st['why'] and st['why'] != '시간 한도': note('error', '시세 수집 중단', st['why'])
    except Stop as e: note('error', '시세 수집 실패', e)
    # 13개월이 모두 모인 가장 최근 기준으로 집계합니다. 월초에 새 달을 아직 못 받았으면 지난달 기준을 유지합니다
    p = now.replace(day=1) - datetime.timedelta(1)
    for back, ms in enumerate((yms, months(p.year, p.month))):
        need = [f'{c}|{ym}' for ym in ms for c in codes]
        gone = [k for k in need if k not in cache]
        if len(gone) > MISS_OK or any(k.split('|')[1] in ms[:2] for k in gone): continue
        got = datetime.datetime.fromtimestamp(min(cache[k][0] for k in need if k.split('|')[1] in ms[:2]), KST)   # 최근 2개월을 모두 받은 시각
        rows = [dict(zip(FIELDS, r), sgg=k[:5]) for k in need if k in cache for r in cache[k][1]]
        if len(rows) < 200000: raise RuntimeError(f'수집 {len(rows)}건으로 비정상적으로 적어 갱신을 중단합니다')
        asof = min(got.date(), p.date()) if back else got.date()
        build(rows, asof, got.isoformat(timespec='minutes'), True)
        note('notice', '시세 갱신 완료', f'{asof} 기준, 신고 {len(rows):,}건' + (f", 아직 못 받은 지역·월 {len(gone)}개: {' '.join(gone)}" if gone else ''))
        return
    n = sum(k in cache for k in every)
    note('warning', '시세 수집 진행 중', f'전체 {len(every):,}개 중 {n:,}개({n * 100 // len(every)}%)를 받았습니다. 다음 실행에서 이어받으며, 그때까지 기존 시세를 표시합니다')


if __name__ == '__main__':
    try: main()
    except (Stop, RuntimeError) as e:
        # 원인을 실행 화면에 표시하고, 저장소의 기존 시세로 화면 배포는 계속합니다
        note('error', '시세 수집 실패(기존 시세로 배포)', e)
