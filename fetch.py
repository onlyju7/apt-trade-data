"""국토교통부 아파트 매매 실거래가 API(공공데이터포털 15126469)에서 최근 13개월을 전국 수집한 뒤 집계합니다.
매번 전체를 다시 받으므로 뒤늦은 신고·계약 해제가 자동 반영됩니다. 환경변수 MOLIT_API_KEY 필요."""
import os, re, sys, time, datetime, json, random, urllib.request, urllib.parse, urllib.error
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from build import build, HERE

BASE = 'https://apis.data.go.kr/1613000/'
APIS = [('15126469 매매 실거래가', BASE + 'RTMSDataSvcAptTrade/getRTMSDataSvcAptTrade'),
        ('15126468 매매 실거래가 상세', BASE + 'RTMSDataSvcAptTradeDev/getRTMSDataSvcAptTradeDev')]   # 신청된 쪽을 자동 선택
URL = APIS[0][1]
KST = datetime.timezone(datetime.timedelta(hours=9))
PAGE = 1000
WORKERS = 4
TRIES = 7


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
                with urllib.request.urlopen(f'{URL}?{q}', timeout=40) as r: got, total = parse(r.read(), sgg)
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


def main():
    key = urllib.parse.unquote(os.environ.get('MOLIT_API_KEY', '').strip())   # 인코딩·디코딩 키 모두 허용
    if not key: sys.exit('MOLIT_API_KEY가 없습니다')
    now = datetime.datetime.now(KST)
    yms = []
    y, m = now.year, now.month
    for _ in range(13):
        yms.append(f'{y}{m:02d}'); y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    codes = list(json.load(open(os.path.join(HERE, 'lookup.json'), encoding='utf-8'))['names'])
    global URL
    errs = []
    for name, URL in APIS:
        try: print(f'사용 API: {name}, 서울 종로구 {yms[1]}', len(get(key, '11110', yms[1])), '건'); break
        except (Stop, RuntimeError) as e: errs.append(f'[{name}] {e}')
    else: raise Stop(' '.join(errs))
    with ThreadPoolExecutor(WORKERS) as ex:
        parts = list(ex.map(lambda a: get(key, *a), [(c, ym) for c in codes for ym in yms]))
    rows = [r for p in parts for r in p]
    # 이상 응답으로 지도가 비는 것을 막습니다: 전국 1년 실거래는 수십만 건입니다
    if len(rows) < 200000: raise RuntimeError(f'수집 {len(rows)}건으로 비정상적으로 적어 갱신을 중단합니다')
    build(rows, now.date(), now.isoformat(timespec='minutes'), True)


if __name__ == '__main__':
    try: main()
    except (Stop, RuntimeError) as e:
        # 원인을 실행 화면에 표시하고, 저장소의 기존 시세로 화면 배포는 계속합니다
        print(f'::error title=시세 수집 실패(기존 시세로 배포)::{e}')
