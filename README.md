# 전국 부동산 위계 지도

국토교통부 아파트 매매 실거래가로 시도 → 시군구 → 읍면동 → 단지의 가격 위계를 표시하는 웹페이지입니다.
GitHub Pages로 공개되고, 매일 06:23과 14:23(한국시간)에 전국 최근 13개월 실거래를 다시 받아 갱신합니다. GitHub의 예약 실행은 수십 분 늦어질 수 있습니다.

## 설치 (한 번만, 비용 없음)

### 1. 실거래가 API 인증키 발급
1. [공공데이터포털](https://www.data.go.kr) 회원가입 후 로그인합니다.
2. [국토교통부_아파트 매매 실거래가 자료](https://www.data.go.kr/data/15126469/openapi.do)에서 **활용신청**을 누릅니다.
   이름이 비슷한 "상세 자료"(15126468)가 아니라 **15126469**입니다.
3. 마이페이지에서 **일반 인증키**를 복사합니다. 발급 직후에는 등록 오류가 날 수 있으니 1~2시간 뒤 사용하십시오.

### 2. GitHub에 올리기
1. [GitHub](https://github.com) 가입 후 **New repository**로 저장소를 만듭니다. 이름 예: `price-map`, 공개 범위: **Public**
   (무료 계정은 Public이어야 Pages를 쓸 수 있습니다. 저장소 내용은 누구나 볼 수 있습니다.)
2. **먼저** Settings → Pages → Build and deployment → Source를 **GitHub Actions**로 바꿉니다.
3. Settings → Secrets and variables → Actions → New repository secret에서
   Name `MOLIT_API_KEY`, Secret에 인증키를 넣고 저장합니다. 인증키는 이곳에만 넣고 파일에는 적지 마십시오.
4. 압축을 푼 폴더 **안의** 파일과 폴더 전체를 저장소 첫 화면의 "uploading an existing file"에 끌어다 놓고 Commit합니다.
   `.github` 폴더가 함께 올라갔는지 확인하십시오. 빠졌다면 Add file → Create new file에서
   이름을 `.github/workflows/update.yml`로 적고 같은 파일의 내용을 붙여 넣으면 됩니다.

### 3. 확인
Actions 탭에서 작업이 초록색으로 끝나면 `https://<GitHub 아이디>.github.io/price-map/` 에서 열립니다.
즉시 갱신하려면 Actions → 시세 갱신과 배포 → **Run workflow**를 누릅니다.

## 문제가 생기면
| 증상 | 조치 |
| --- | --- |
| `API 오류 30` | 인증키가 틀렸거나 아직 등록 전입니다. 1~2시간 뒤 다시 실행 |
| `API 오류 20` | 15126469 활용신청이 되어 있는지 확인 |
| `API 오류 22` | 하루 호출 한도 초과. 1회 갱신에 약 3,400회를 사용합니다. 다음 날 자동 복구 |
| Pages 오류 | Settings → Pages → Source가 GitHub Actions인지 확인 |

수집에 실패하면 배포하지 않으므로 직전 지도가 그대로 유지됩니다.

## 산정 기준 바꾸기
`scripts/build.py` 상단: 최저층, 일괄매각 기준, 준공 연한, 면적 구간. `index.html`의 `CUT`: 등급 구간, `RATIO`: 전용률.

## 구성
- `data/` 집계 결과(처음에는 2025.12~2026.11 계약분), `geo/` 경계 도형
- `scripts/fetch.py` 수집, `scripts/build.py` 집계, `scripts/lookup.json` 법정동·지번 → 지도 단위 대응표
- 행정구역이 개편되면 `geo/`와 `lookup.json`을 다시 만들어야 합니다.

## 출처
- 국토교통부 아파트 매매 실거래가 자료(공공데이터포털). 최초 수록분은 [tanzanite9312-lang/seoul-apt-dashboard](https://github.com/tanzanite9312-lang/seoul-apt-dashboard)의 수집본을 집계
- 경계: 통계청 SGIS(공공누리 1유형), [vuski/admdongkor](https://github.com/vuski/admdongkor)(CC BY 4.0, 단순화), [southkorea/seoul-maps](https://github.com/southkorea/seoul-maps)(Apache 2.0)
- 서울 세대수: K-apt 단지 기본정보
