# 국내 건설시장 동향 대시보드

KOSIS 공식 통계로 건설수주·기성·건축허가·착공·공사비지수를 기간·공종·발주자·지역별로 비교하고, 수주→기성 시차로 앞으로의 동향을 가늠하는 대시보드입니다. GitHub Actions가 매달 KOSIS에서 자료를 새로 받아 GitHub Pages에 다시 올립니다. KOSIS는 GitHub 서버 주소에 따라 접속이 막힐 때가 있어서, 막히면 새 서버에서 최대 3번까지 다시 받습니다(`.github/workflows/kosis.yml`).

## 구조
- `scripts/fetch_kosis.py`: KOSIS OpenAPI에서 자료를 받아 `data/*.csv`로 저장 (인증키는 `KOSIS_API_KEY` 환경변수)
- `scripts/fetch_companies.py`: 대한건설협회 시공능력평가 공시(2007년 이후, 종합건설사 전체)을 받아 `data/companies/`로 저장. 새 공시나 정정이 있을 때만 다시 받음 (`openpyxl`, `xlrd`, `pymupdf` 필요)
- `scripts/fetch_specialty.py`: 대한전문건설협회 시공능력평가 공시(2021년 이후, 전문건설업체 전체)를 받아 `data/companies/specialty.csv`로 저장. 2021~2023년은 PDF라 글자 위치로 표를 읽고 합계로 검산 (`openpyxl`, `pymupdf` 필요)
- `scripts/lead_lag.py`: 수주와 기성의 시차 상관·단순 회귀로 기성 증감률 추정
- `scripts/build.py`: 자료와 `src/page.html`로 `site/index.html`과 회사 자료 `site/companies.js`·`site/companies/`(종합), `site/specialty.js`·`site/specialty/`(전문)를 생성 (모두 같은 폴더에 두면 인터넷 없이도 열림)
- `scripts/make_map.mjs`: 지역별 탭의 지도 경계 `data/korea_map.json`(시도)과 `data/sigungu_map.json`(시군구)을 생성. 행정구역이 바뀔 때만 실행 (원본: 통계청·행정안전부 경계를 정리한 [vuski/admdongkor](https://github.com/vuski/admdongkor) 2026년 2월판, MIT)
- `data/manual/`: API가 없는 자료(연구기관 전망). Claude 예약 작업이 매년 발표 시기(12월)에 찾아서 고쳐 올리고, 직접 고쳐도 됩니다.
- 건설투자(한국은행 국민계정)와 주택 인허가(국토교통부)도 KOSIS에서 자동으로 받습니다.
- `.github/workflows/update.yml`: 매월 3일·18일 자동 실행, 수동 실행도 가능

## 처음 설정
1. Settings → Secrets and variables → Actions → New repository secret: 이름 `KOSIS_API_KEY`, 값에 KOSIS 인증키
2. Settings → Pages → Source를 **GitHub Actions**로 선택
3. Actions 탭 → "매월 자료 갱신과 배포" → Run workflow

## 직접 실행
```
KOSIS_API_KEY=발급키 python scripts/fetch_kosis.py
KOSIS_API_KEY=발급키 python scripts/fetch_kosis.py sigungu   # 시군구별 연간 건축허가
pip install openpyxl xlrd pymupdf && python scripts/fetch_companies.py && python scripts/fetch_specialty.py
python scripts/lead_lag.py data data/lead_lag.json data/lag_corr.csv
python scripts/build.py   # site/index.html 을 크롬으로 열기
```

## 자료 출처
국가데이터처 「건설경기동향조사」, 국토교통부·국가데이터처 「건축허가·착공통계」, 한국건설기술연구원 「건설공사비지수」(이상 KOSIS), 한국은행 「국민계정」, 국토교통부 「주택건설실적통계」, 대한건설협회 「종합건설사업자 시공능력평가액 공시」, 대한전문건설협회 「전문건설업 시공능력평가 공시」, 한국건설산업연구원·대한건설정책연구원·한국건설경영협회 전망 발표.
