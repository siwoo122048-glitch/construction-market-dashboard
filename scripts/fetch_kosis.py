"""KOSIS OpenAPI에서 건설시장 지표를 받아 data/*.csv로 저장한다.

인증키는 환경변수 KOSIS_API_KEY에서 읽는다 (GitHub에서는 Secret으로 넣는다).
사용: KOSIS_API_KEY=... python scripts/fetch_kosis.py
"""
import csv
import collections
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
    o = fetch("101", "DT_1G1B002", "M", "201501", END + "12", objL1="0+1+2+", objL2="ALL")
    own = {"0": "전체", "1": "공공", "2": "민간"}
    names = {x["C2"]: x["C2_NM"].strip() for x in o}
    names.update({"0": "전체", "15": "건축 기타", "2C": "토목 기타"})
    rows = sorted((mon(x["PRD_DE"]), own[x["C1"]], x["C2"], names[x["C2"]], round(float(x["DT"]) / 100))
                  for x in o if num(x) and x["C1"] in own)
    write("orders_monthly.csv", ["month", "owner", "work_code", "work", "value"], rows)

    # 2) 건설기성 (불변 공종별 + 경상 발주자별)
    out = collections.defaultdict(dict)
    for x in fetch("101", "DT_1G18011", "M", "201501", END + "12"):
        k = {"0": "total", "1": "building", "2": "civil"}.get(x["C1"])
        if k and num(x):
            out[mon(x["PRD_DE"])][k] = round(float(x["DT"]) / 100)
    for x in fetch("101", "DT_1G18008", "M", "201501", END + "12"):
        k = {"1": "public_nominal", "2": "private_nominal"}.get(x["C1"])
        if k and num(x):
            out[mon(x["PRD_DE"])][k] = round(float(x["DT"]) / 100)
    cols = ["total", "building", "civil", "public_nominal", "private_nominal"]
    write("output_monthly.csv", ["month"] + cols, [[m] + [out[m].get(c, "") for c in cols] for m in sorted(out)])

    # 3) 지역별 건설수주 (연간 공종별 + 최근 월별 합계)
    ra = collections.defaultdict(float)
    for x in fetch("101", "DT_1G1B035", "Y", "2015", END, objL1="ALL", objL2="ALL"):
        r = REGION.get(x["C1_NM"].strip())
        if r and num(x):
            ra[(x["PRD_DE"], r, {"0": "전체", "1": "건축", "2": "토목"}[x["C2"]])] += float(x["DT"]) / 100
    ro = collections.defaultdict(float)
    start_m = str(datetime.date.today().year - 2) + "01"
    for x in fetch("101", "DT_1G1B035", "M", start_m, END + "12", objL1="ALL", objL2="0"):
        r = REGION.get(x["C1_NM"].strip())
        if r and num(x):
            ro[(mon(x["PRD_DE"]), r)] += float(x["DT"]) / 100
    rows = [[y, "year", r, area(r), k, round(v)] for (y, r, k), v in sorted(ra.items())]
    rows += [[m, "month", r, area(r), "전체", round(v)] for (m, r), v in sorted(ro.items())]
    write("region_orders.csv", ["period", "period_type", "region", "area", "work", "value"], rows)

    # 4) 시도별 건축허가 · 착공 연면적 (국토교통부, ㎡ → 천㎡)
    ps = collections.defaultdict(lambda: [0.0, 0.0, False, False])
    permit = fetch("116", "DT_MLTM_2200", "M", "201801", END + "12", itm="13103792710T1",
                   objL1="ALL", objL2="13102792710B.0001", objL3="13102792710C.0001",
                   objL4="13102792710D.0002", objL5="13102792710E.0001")
    start = fetch("116", "DT_MLTM_2202", "M", "201801", END + "12", itm="13103792712T1",
                  objL1="ALL", objL2="13102792712B.0001", objL3="13102792712C.0001",
                  objL4="13102792712D.0002", objL5="13102792712E.0001")
    for i, src in enumerate([permit, start]):
        for x in src:
            r = REGION.get(x["C1_NM"].strip())
            if r and num(x):
                k = (mon(x["PRD_DE"]), r)
                ps[k][i] += float(x["DT"]) / 1000
                ps[k][2 + i] = True
    write("permit_start_monthly.csv", ["month", "region", "area", "permit_area", "start_area"],
          [[m, r, area(r), round(v[0], 1) if v[2] else "", round(v[1], 1) if v[3] else ""] for (m, r), v in sorted(ps.items())])

    # 5) 건설공사비지수 (2020=100)
    cm = collections.defaultdict(dict)
    key = {"건설": "all", "주거용건물": "residential", "비주거용건물": "nonresidential", "토목건설": "civil"}
    for x in fetch("397", "DT_39701_A003", "M", "201501", END + "12", itm="16397AAA0",
                   objL1="15397AA2AA+15397AA2AA11+15397AA2AA12+15397AA2AA2+"):
        if num(x) and x["C1_NM"] in key:
            cm[mon(x["PRD_DE"])][key[x["C1_NM"]]] = float(x["DT"])
    cols = ["all", "residential", "nonresidential", "civil"]
    write("cost_index_monthly.csv", ["month"] + cols, [[m] + [cm[m].get(c, "") for c in cols] for m in sorted(cm)])

    # 6) 주택건설 인허가실적 (국토교통부, 연간, 호 → 천 호)
    hp = collections.defaultdict(dict)
    for x in fetch("116", "DT_MLTM_626", "Y", "2016", END, objL1="ALL", objL2="ALL", objL3="13102871093C.0001"):
        k = {("총계", "총계"): "total", ("공공부문", "소계"): "public", ("민간부문", "소계"): "private"}.get((x["C1_NM"].strip(), x["C2_NM"].strip()))
        if k and num(x):
            hp[x["PRD_DE"]][k] = round(float(x["DT"]) / 1000, 1)
    write("housing_permits.csv", ["year", "total", "public", "private"],
          [[y, hp[y].get("total", ""), hp[y].get("public", ""), hp[y].get("private", "")] for y in sorted(hp) if "total" in hp[y]])

    # 7) 자본재형태별 건설투자 (한국은행 국민계정, 실질·연간, 십억원 → 조원)
    P = "13102136263ACC_ITEM."
    codes = {"10102": "total", "10103": "building", "1010310": "residential", "1010320": "nonresidential", "10104": "civil"}
    iv = collections.defaultdict(dict)
    for x in fetch("301", "DT_200Y130", "Y", "2018", END, itm="13103136263999",
                   objL1="+".join(P + c for c in codes) + "+"):
        k = codes.get(x["C1"].replace(P, ""))
        if k and num(x):
            iv[x["PRD_DE"]][k] = float(x["DT"]) / 1000
    years = sorted(y for y in iv if "total" in iv[y])
    rows = []
    for i, y in enumerate(years):
        if y < "2019":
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
