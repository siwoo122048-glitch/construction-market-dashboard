# 국내 건설시장 동향 대시보드

KOSIS 공식 통계로 건설수주·기성·건축허가·착공·공사비지수를 기간·공종·발주자·지역별로 비교하고, 수주→기성 시차로 앞으로의 동향을 가늠하는 대시보드입니다. GitHub Actions가 매달 KOSIS에서 자료를 새로 받아 GitHub Pages에 다시 올립니다.

## 구조
- `scripts/fetch_kosis.py`: KOSIS OpenAPI에서 자료를 받아 `data/*.csv`로 저장 (인증키는 `KOSIS_API_KEY` 환경변수)
- `scripts/lead_lag.py`: 수주와 기성의 시차 상관·단순 회귀로 기성 증감률 추정
- `scripts/build.py`: 자료와 `src/page.html`로 단독 실행 HTML `site/index.html`을 생성
- `data/manual/`: API가 없는 자료(시공능력평가 상위 10개사, 연구기관 전망). Claude 예약 작업이 매년 발표 시기(8월, 12월)에 찾아서 고쳐 올리고, 직접 고쳐도 됩니다.
- 건설투자(한국은행 국민계정)와 주택 인허가(국토교통부)도 KOSIS에서 자동으로 받습니다.
- `.github/workflows/update.yml`: 매월 3일·18일 자동 실행, 수동 실행도 가능

## 처음 설정
1. Settings → Secrets and variables → Actions → New repository secret: 이름 `KOSIS_API_KEY`, 값에 KOSIS 인증키
2. Settings → Pages → Source를 **GitHub Actions**로 선택
3. Actions 탭 → "매월 자료 갱신과 배포" → Run workflow

## 직접 실행
```
KOSIS_API_KEY=발급키 python scripts/fetch_kosis.py
python scripts/lead_lag.py data data/lead_lag.json data/lag_corr.csv
python scripts/build.py   # site/index.html 을 크롬으로 열기
```

## 자료 출처
국가데이터처 「건설경기동향조사」, 국토교통부·국가데이터처 「건축허가·착공통계」, 한국건설기술연구원 「건설공사비지수」(이상 KOSIS), 한국은행 「국민계정」, 국토교통부 「주택건설실적통계」·「시공능력평가」, 한국건설산업연구원·대한건설정책연구원·한국건설경영협회 전망 발표.
