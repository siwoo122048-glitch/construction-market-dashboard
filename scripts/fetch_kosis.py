"""KOSIS OpenAPI에서 건설시장 지표를 받아 data/*.csv로 저장한다.

인증키는 환경변수 KOSIS_API_KEY에서 읽는다 (GitHub에서는 Secret으로 넣는다).
사용: KOSIS_API_KEY=... python scripts/fetch_kosis.py
"""
import csv
import collections
import concurrent.futures
import datetime
import json
import os
import sys
import time
import urllib.parse
import urllib.request

KEY = os.environ.get("KOSIS_API_KEY")
if not KEY:
    sys.exit("KOSIS_API_KEY 환경변수가 없습니다.")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data")
URL = "https://kosis.kr/openapi/Param/statisticsParameterData.do"
END = str(datetime.date.today().year + 1)
# 지표마다 KOSIS에 있는 가장 이른 때부터 받는다. 더 오래된 자료가 있어도 1990년에서 끊는다.
# 화면의 "왜 이때부터인지" 안내(src/page.html의 since 문구)와 함께 고칠 것
FROM = 1990


def fetch(org, tbl, prd, start, end, itm="ALL", **objs):
    p = {"method": "getList", "apiKey": KEY, "format": "json", "jsonVD": "Y",
         "orgId": org, "tblId": tbl, "itmId": itm, "prdSe": prd,
         "startPrdDe": start, "endPrdDe": end}
    p.update(objs)
    if "objL1" not in p:
        p["objL1"] = "ALL"
    url = URL + "?" + urllib.parse.urlencode(p)
    for i in range(4):
        try:
            with urllib.request.urlopen(url, timeout=120) as r:
                data = json.loads(r.read().decode("utf-8"))
            if isinstance(data, dict):
                raise RuntimeError(f"{tbl}: {data}")
            return data
        except Exception as e:  # 일시 오류는 재시도
            if i == 3:
                raise
            print("재시도", tbl, e, file=sys.stderr)
            time.sleep(5 * (i + 1))


def fetch_months(org, tbl, first, itm="ALL", step=5, **objs):
    """월 자료를 몇 해씩 나눠 받는다. 한 번에 받을 수 있는 칸 수(4만)를 넘지 않게 하려는 것."""
    now, spans = datetime.date.today().year, []
    for y in range(int(first[:4]), now, step):  # 마지막 묶음은 올해 끝까지 (올해분이 아직 없어도 비지 않게)
        a, b = max(first, f"{y}01"), f"{END if y + step >= now else y + step - 1}12"
        spans.append((a, b))
    # KOSIS 응답이 느려 네 묶음씩 함께 받는다 (1분에 200건 제한에는 한참 못 미침)
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        return [x for xs in pool.map(lambda s: fetch(org, tbl, "M", *s, itm=itm, **objs), spans) for x in xs]


def mon(p):
    return p[:4] + "-" + p[4:]


def num(x):
    return x["DT"] not in ("", "-", None)


REGION = {"서울특별시": "서울", "부산광역시": "부산", "대구광역시": "대구", "인천광역시": "인천",
          "광주광역시": "광주·전남", "전라남도": "광주·전남", "전남광주통합특별시": "광주·전남",
          "대전광역시": "대전", "울산광역시": "울산", "세종특별자치시": "세종", "경기도": "경기",
          "강원도": "강원", "강원특별자치도": "강원", "충청북도": "충북", "충청남도": "충남",
          "전라북도": "전북", "전북특별자치도": "전북", "경상북도": "경북", "경상남도": "경남",
          "제주특별자치도": "제주", "총계": "전국", "전국": "전국"}
CAP = {"서울", "인천", "경기"}


def area(r):
    return "전국" if r == "전국" else ("수도권" if r in CAP else "지방")


def write(name, header, rows):
    with open(os.path.join(OUT, name), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    print(name, len(rows), "행")


def main():
    os.makedirs(OUT, exist_ok=True)

    # 1) 발주자/공종별 건설수주액 (경상, 백만원 → 억원)
    o = fetch_months("101", "DT_1G1B002", f"{FROM}01", objL1="0+1+2+", objL2="ALL")
    own = {"0": "전체", "1": "공공", "2": "민간"}
    names = {x["C2"]: x["C2_NM"].strip() for x in o}
    names.update({"0": "전체", "15": "건축 기타", "2C": "토목 기타"})
    rows = sorted((mon(x["PRD_DE"]), own[x["C1"]], x["C2"], names[x["C2"]], round(float(x["DT"]) / 100))
                  for x in o if num(x) and x["C1"] in own)
    write("orders_monthly.csv", ["month", "owner", "work_code", "work", "value"], rows)

    # 2) 건설기성 (불변 공종별 + 경상 발주자별)
    out = collections.defaultdict(dict)
    for x in fetch_months("101", "DT_1G18011", "199707", step=10):
        k = {"0": "total", "1": "building", "2": "civil"}.get(x["C1"])
        if k and num(x):
            out[mon(x["PRD_DE"])][k] = round(float(x["DT"]) / 100)
    for x in fetch_months("101", "DT_1G18008", "199707", step=10):
        k = {"1": "public_nominal", "2": "private_nominal"}.get(x["C1"])
        if k and num(x):
            out[mon(x["PRD_DE"])][k] = round(float(x["DT"]) / 100)
    cols = ["total", "building", "civil", "public_nominal", "private_nominal"]
    write("output_monthly.csv", ["month"] + cols, [[m] + [out[m].get(c, "") for c in cols] for m in sorted(out)])

    # 3) 지역별 건설수주 (2000년부터, 연간 공종별 + 월별 합계)
    def once(xs):
        """2020년분부터는 광주·전남과 통합특별시가 함께 나온다. 두 번 더하지 않게 통합 값이 있는 때는 옛 두 지역을 뺀다."""
        both = {x["PRD_DE"] for x in xs if x["C1_NM"].strip() == "전남광주통합특별시" and num(x)}
        return [x for x in xs if not (x["PRD_DE"] in both and x["C1_NM"].strip() in ("광주광역시", "전라남도"))]

    ra = collections.defaultdict(float)
    for x in once(fetch("101", "DT_1G1B035", "Y", "2000", END, objL1="ALL", objL2="ALL")):
        r = REGION.get(x["C1_NM"].strip())
        if r and num(x):
            ra[(x["PRD_DE"], r, {"0": "전체", "1": "건축", "2": "토목"}[x["C2"]])] += float(x["DT"]) / 100
    ro = collections.defaultdict(float)
    for x in once(fetch_months("101", "DT_1G1B035", "200001", step=10, objL1="ALL", objL2="0")):
        r = REGION.get(x["C1_NM"].strip())
        if r and num(x):
            ro[(mon(x["PRD_DE"]), r)] += float(x["DT"]) / 100
    rows = [[y, "year", r, area(r), k, round(v)] for (y, r, k), v in sorted(ra.items())]
    rows += [[m, "month", r, area(r), "전체", round(v)] for (m, r), v in sorted(ro.items())]
    for m in sorted({m for m, _ in ro}):  # 시도 합계가 전국과 맞는지 확인
        gap = sum(v for (a, r), v in ro.items() if a == m and r != "전국") - ro[(m, "전국")]
        if abs(gap) > 0.01 * ro[(m, "전국")]:
            print("시도 합계가 전국과 다름", m, round(gap), file=sys.stderr)
    write("region_orders.csv", ["period", "period_type", "region", "area", "work", "value"], rows)

    # 4) 시도별 건축허가 · 착공 연면적 (국토교통부, ㎡ → 천㎡)
    ps = collections.defaultdict(lambda: [0.0, 0.0, False, False])
    permit = fetch_months("116", "DT_MLTM_2200", "201101", itm="13103792710T1",
                   objL1="ALL", objL2="13102792710B.0001", objL3="13102792710C.0001",
                   objL4="13102792710D.0002", objL5="13102792710E.0001")
    start = fetch_months("116", "DT_MLTM_2202", "201101", itm="13103792712T1",
                  objL1="ALL", objL2="13102792712B.0001", objL3="13102792712C.0001",
                  objL4="13102792712D.0002", objL5="13102792712E.0001")
    for i, src in enumerate([permit, start]):
        for x in src:
            r = REGION.get(x["C1_NM"].strip())
            if r and num(x):
                k = (mon(x["PRD_DE"]), r)
                ps[k][i] += float(x["DT"]) / 1000
                ps[k][2 + i] = True
    # 2010년까지는 시도별 표가 없어 전국 합계만 옛 표(동수별 연면적별)에서 받는다
    for i, (tbl, c, first) in enumerate([("DT_MLTM_564", "13102871029", "200101"), ("DT_MLTM_562", "13102871028", "200008")]):
        for x in fetch("116", tbl, "M", first, "201212", itm=c.replace("13102", "13103") + "T1", objL1="ALL", objL2=c + "B.0002", objL3="ALL"):
            if num(x) and x["C3_NM"].strip() == "합계":
                k, v = (mon(x["PRD_DE"]), "전국"), float(x["DT"]) / 1000
                if x["PRD_DE"] < "201101":
                    ps[k][i], ps[k][2 + i] = v, True
                elif abs(ps[k][i] / v - 1) > 0.01:  # 두 표가 겹치는 2년으로 같은 통계인지 확인
                    print("허가·착공 표가 다름", tbl, k[0], round(ps[k][i]), round(v), file=sys.stderr)
    write("permit_start_monthly.csv", ["month", "region", "area", "permit_area", "start_area"],
          [[m, r, area(r), round(v[0], 1) if v[2] else "", round(v[1], 1) if v[3] else ""] for (m, r), v in sorted(ps.items())])

    # 5) 건설공사비지수 (2020=100)
    cm = collections.defaultdict(dict)
    key = {"건설": "all", "주거용건물": "residential", "비주거용건물": "nonresidential", "토목건설": "civil"}
    for x in fetch_months("397", "DT_39701_A003", "200001", step=10, itm="16397AAA0",
                   objL1="15397AA2AA+15397AA2AA11+15397AA2AA12+15397AA2AA2+"):
        if num(x) and x["C1_NM"] in key:
            cm[mon(x["PRD_DE"])][key[x["C1_NM"]]] = float(x["DT"])
    cols = ["all", "residential", "nonresidential", "civil"]
    write("cost_index_monthly.csv", ["month"] + cols, [[m] + [cm[m].get(c, "") for c in cols] for m in sorted(cm)])

    # 6) 주택건설 인허가실적 (국토교통부, 연간, 호 → 천 호)
    hp = collections.defaultdict(dict)
    for x in fetch("116", "DT_MLTM_626", "Y", "2009", END, objL1="ALL", objL2="ALL", objL3="13102871093C.0001"):
        k = {("총계", "총계"): "total", ("공공부문", "소계"): "public", ("민간부문", "소계"): "private"}.get((x["C1_NM"].strip(), x["C2_NM"].strip()))
        if k and num(x):
            hp[x["PRD_DE"]][k] = round(float(x["DT"]) / 1000, 1)
    # 공공·민간 구분은 2009년부터라 그 전은 전국 합계(지역별 표)만 넣는다
    for x in fetch("116", "DT_MLTM_666", "Y", str(FROM), END, objL1="ALL"):
        if num(x) and x["C1_NM"].strip() == "실적":
            y, v = x["PRD_DE"], round(float(x["DT"]) / 1000, 1)
            if y not in hp:
                hp[y]["total"] = v
            elif abs(hp[y].get("total", 0) - v) > 0.2:
                print("인허가 표가 다름", y, hp[y], v, file=sys.stderr)
    write("housing_permits.csv", ["year", "total", "public", "private"],
          [[y, hp[y].get("total", ""), hp[y].get("public", ""), hp[y].get("private", "")] for y in sorted(hp) if "total" in hp[y]])

    # 7) 자본재형태별 건설투자 (한국은행 국민계정, 실질·연간, 십억원 → 조원)
    P = "13102136263ACC_ITEM."
    codes = {"10102": "total", "10103": "building", "1010310": "residential", "1010320": "nonresidential", "10104": "civil"}
    iv = collections.defaultdict(dict)
    for x in fetch("301", "DT_200Y130", "Y", str(FROM - 1), END, itm="13103136263999",
                   objL1="+".join(P + c for c in codes) + "+"):
        k = codes.get(x["C1"].replace(P, ""))
        if k and num(x):
            iv[x["PRD_DE"]][k] = float(x["DT"]) / 1000
    years = sorted(y for y in iv if "total" in iv[y])
    rows = []
    for i, y in enumerate(years):
        if y < str(FROM):
            continue
        d = iv[y]
        prev = iv.get(str(int(y) - 1), {}).get("total")
        yoy = round((d["total"] / prev - 1) * 100, 1) if prev else ""
        rows.append([y, round(d["total"], 1), yoy] + [round(d[c], 1) if c in d else "" for c in ["building", "residential", "nonresidential", "civil"]])
    write("investment.csv", ["year", "total", "yoy", "building", "residential", "nonresidential", "civil"], rows)


if __name__ == "__main__":
    main()
    # 모두 받은 날짜(한국시간)를 남긴다. 화면의 "받은 날"에 쓴다.
    kst = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
    with open(os.path.join(OUT, "fetched.txt"), "w", encoding="utf-8") as f:
        f.write(kst.date().isoformat() + "\n")
