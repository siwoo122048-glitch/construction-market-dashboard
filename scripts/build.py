"""data/*.csv 와 src/page.html 로 site/index.html (단독 실행 HTML)을 만든다.

가장 최근 자료 달에 맞춰 화면의 날짜 문구, 기준 연도 목록, 전망 구간을 바꾼다.
사용: python scripts/build.py
"""
import csv
import datetime
import glob
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
SITE = os.path.join(ROOT, "site")


def add_months(ym, k):
    y, m = int(ym[:4]), int(ym[5:]) + k
    while m > 12:
        m -= 12
        y += 1
    while m < 1:
        m += 12
        y -= 1
    return f"{y}-{m:02d}"


def ko(ym):
    return f"{int(ym[:4])}년 {int(ym[5:])}월"


def sub(s, old, new):
    assert old in s, f"템플릿에서 찾지 못함: {old[:60]}"
    return s.replace(old, new)


def build_companies():
    """data/companies/companies.csv → site/companies.js. 커서 회사별 탭을 열 때만 불러온다."""
    folder = os.path.join(DATA, "companies")
    meta = json.load(open(os.path.join(folder, "meta.json"), encoding="utf-8"))
    years, fields = meta["years"], ["토건", "토목", "건축", "산설", "조경"]
    comps = {}
    for r in csv.DictReader(open(os.path.join(folder, "companies.csv"), encoding="utf-8")):
        c = comps.setdefault(r["company_id"], [r["company"], r["region"], []])
        c[2].append([fields.index(r["field"])] + [",".join(r[f"{k}_{y}"] for y in years) for k in ("value", "rank", "work")]
                    + [",".join(r[k] for k in ("perf", "mgmt", "tech", "trust", "engineers")), r["names"]])
    out = json.dumps({"years": years, "rows": list(comps.values())}, ensure_ascii=False, separators=(",", ":"))
    os.makedirs(SITE, exist_ok=True)
    open(os.path.join(SITE, "companies.js"), "w", encoding="utf-8").write(f"window.COMPANIES={out};\n")
    print("site/companies.js 생성:", len(comps), "개사", f"{len(out) // 1024}KB")


def build_specialty():
    """data/companies/specialty.csv → site/specialty.js(검색·목록용 최근 두 해)와 site/specialty/N.js(500개사씩 연도별 추이)."""
    folder = os.path.join(DATA, "companies")
    years = json.load(open(os.path.join(folder, "specialty_meta.json"), encoding="utf-8"))["years"]
    rows = list(csv.DictReader(open(os.path.join(folder, "specialty.csv"), encoding="utf-8")))
    fields = ["철근·콘크리트", "지반조성·포장", "실내건축", "금속·창호·지붕", "도장·습식·방수·석공", "조경식재·시설물",
              "상·하수도", "구조물해체·비계", "철강구조물", "수중·준설", "승강기·삭도", "철도·궤도"]
    parts = [sorted({t for r in rows if r["field"] == f for t in r["parts"].split("|") if t}) for f in fields]
    comps, history = {}, {}
    for r in rows:
        f, last = fields.index(r["field"]), years.index(int(r["last_year"]))
        at = lambda k, i: r[f"{k}_{years[i]}"] if i >= 0 else ""
        mask = sum(1 << parts[f].index(t) for t in r["parts"].split("|") if t)
        lic = [f, last, at("value", last), at("value", last - 1), at("work", last), at("work", last - 1), r["engineers"], mask or ""]
        c = comps.setdefault(r["company_id"], [r["company"], r["region"], [], []])
        c[2].append(",".join(map(str, lic)))
        c[3] += [n[5:] for n in r["names"].split("|") if n]
        history.setdefault(r["company_id"], []).append(
            [",".join(r[f"{k}_{y}"] for y in years) for k in ("value", "rank", "work")] + [",".join(r[k] for k in ("perf", "mgmt", "tech", "trust"))])
    dump = lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":"))
    out = dump({"years": years, "fields": fields, "parts": parts,
                "rows": [[n, g, ";".join(ls)] + (["|".join(dict.fromkeys(olds))] if olds else []) for n, g, ls, olds in comps.values()]})
    os.makedirs(os.path.join(SITE, "specialty"), exist_ok=True)
    open(os.path.join(SITE, "specialty.js"), "w", encoding="utf-8").write(f"window.SPECIALTY={out};\n")
    hist = list(history.values())
    for n in range(0, len(hist), 500):
        open(os.path.join(SITE, "specialty", f"{n // 500}.js"), "w", encoding="utf-8").write(f"SPECIALTY_PART({n // 500},{dump(hist[n:n + 500])});\n")
    print("site/specialty.js 생성:", len(comps), "개사", f"{len(out) // 1024}KB")


def main():
    build_companies()
    build_specialty()
    raw = {}
    for f in glob.glob(os.path.join(DATA, "*.csv")) + glob.glob(os.path.join(DATA, "manual", "*.csv")) + [os.path.join(DATA, "lead_lag.json")]:
        name, ext = os.path.splitext(os.path.basename(f))
        raw[name] = {"csv": ext == ".csv", "text": open(f, encoding="utf-8").read()}

    orders = list(csv.DictReader(open(os.path.join(DATA, "orders_monthly.csv"), encoding="utf-8")))
    latest = max(r["month"] for r in orders)
    ly, lm = int(latest[:4]), int(latest[5:])
    proj = [r["month"] for r in json.load(open(os.path.join(DATA, "lead_lag.json"), encoding="utf-8"))["rows"] if r["kind"] == "projection"]
    n1, n12 = add_months(latest, 1), add_months(latest, 12)
    full_years = [y for y in sorted({m[:4] for m in proj}) if sum(1 for m in proj if m[:4] == y) == 12]
    far = full_years[-1] if full_years else proj[-1][:4]
    # KOSIS 자료를 마지막으로 받은 날 (fetch_kosis.py 가 기록)
    today = datetime.date.fromisoformat(open(os.path.join(DATA, "fetched.txt"), encoding="utf-8").read().strip())

    s = open(os.path.join(ROOT, "src", "page.html"), encoding="utf-8").read()
    s = sub(s, "KOSIS 월별 자료는 2026년 10월까지 반영", f"KOSIS 월별 자료는 {ko(latest)}까지 반영")
    years = "".join(f"<option>{y}</option>" for y in range(ly, 2016, -1))
    s = sub(s, "<option>2026</option><option>2025</option><option>2024</option><option>2023</option><option>2022</option><option>2021</option><option>2020</option><option>2019</option><option>2018</option><option>2017</option>", years)
    s = sub(s, "앞으로 12개월(2026년 11월–2027년 10월)", f"앞으로 12개월({ko(n1)}–{ko(n12)})")
    s = sub(s, "2028년은 평균", f"{far}년은 평균")
    s = sub(s, "2026년 월별 자료 일부는 잠정치로, 확정치 발표 때 바뀔 수 있습니다. 2026년 11월 이후를 고르면 가장 최근 달(10월)로 계산합니다.",
            f"최근 월별 자료 일부는 잠정치로, 확정치 발표 때 바뀔 수 있습니다. {ko(n1)} 이후를 고르면 가장 최근 달({ko(latest)})로 계산합니다.")
    s = sub(s, "원자료는 KOSIS OpenAPI로 2026년 12월 18일에 받은 파일입니다. 새 달 자료는 파일을 다시 받아 올려야 반영됩니다.",
            f"원자료는 KOSIS OpenAPI로 {today.year}년 {today.month}월 {today.day}일에 자동으로 받았습니다. 매달 자동으로 새로 받습니다.")
    s = sub(s, "const LATEST = '2026-10';", f"const LATEST = '{latest}';")
    s = sub(s, "let y = +(p.ref_year || 2026), m = +(p.ref_month || 10);", f"let y = +(p.ref_year || {ly}), m = +(p.ref_month || {lm});")
    s = sub(s, "if (ref > LATEST) { ref = LATEST; y = 2026; m = 10; }", f"if (ref > LATEST) {{ ref = LATEST; y = {ly}; m = {lm}; }}")
    s = sub(s, "const defaults = { ref_year: '2026', ref_month: '10',", f"const defaults = {{ ref_year: '{ly}', ref_month: '{lm}',")
    s = sub(s, "r.month >= '2026-11' && r.month <= '2027-10'", f"r.month >= '{n1}' && r.month <= '{n12}'")
    s = sub(s, "r.month.slice(0, 4) === '2028'", f"r.month.slice(0, 4) === '{far}'")
    s = sub(s, "계산 코드는 출처 패널의 \"수주→기성 시차 분석\"에서 볼 수 있습니다.", "계산 코드는 저장소의 scripts/lead_lag.py에 있습니다.")

    shim = """
const RAW=__RAW__;
const draws={},calcs={};let params={ref_year:'__LY__',ref_month:'__LM__',work:'0',owner:'전체'};
function rows(id){const r=RAW[id];if(r.csv){return d3.csvParse(r.text).map(o=>{for(const k in o) if(o[k]==='') o[k]=null; return o;});} return JSON.parse(r.text).rows;}
const cache={};
window.dash={colors:['var(--c0)','var(--c1)','var(--c2)','var(--c3)','var(--c4)'],
data(id){ if(RAW[id]){ if(!cache[id]) cache[id]=rows(id); return {status:'ok',data:cache[id]}; } if(calcs[id]){const c=calcs[id];return {status:'ok',data:c.fn(...c.inputs.map(i=>dash.data(i).data))};} return {status:'missing',data:[]};},
calc(id,o){calcs[id]=o}, onData(f){f()}, params(){return params}, setParams(o){Object.assign(params,o);Object.keys(draws).forEach(run);}, setLink(){},
draw(n,fn){ if(fn) draws[n]=fn; else run(n); } };
function run(n){document.querySelectorAll('[data-draw="'+n+'"]').forEach(el=>{try{draws[n](el)}catch(e){console.error('draw '+n+': '+e.stack)}})}
window.addEventListener('DOMContentLoaded',()=>{const root=document.getElementById('dash-root');root.innerHTML=PAGE;
root.querySelectorAll('script').forEach(s=>{(0,eval)(s.textContent)});
Object.keys(draws).forEach(run);let t;window.addEventListener('resize',()=>{clearTimeout(t);t=setTimeout(()=>Object.keys(draws).forEach(run),150)});});
const PAGE=__PAGE__;
"""
    esc = lambda o: json.dumps(o, ensure_ascii=False).replace("</", "<\\/")
    shim = shim.replace("__RAW__", esc(raw)).replace("__PAGE__", esc(s)).replace("__LY__", str(ly)).replace("__LM__", str(lm))
    css = open(os.path.join(ROOT, "src", "theme.css"), encoding="utf-8").read()
    d3 = open(os.path.join(ROOT, "vendor", "d3.min.js"), encoding="utf-8").read()
    html = f"""<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>국내 건설시장 동향 대시보드</title><style>{css}</style><script>{d3}</script><script>{shim}</script></head>
<body><div id="dash-root"></div><p class="foot">자료: KOSIS(국가데이터처·국토교통부·한국건설기술연구원), 한국은행, 대한건설협회·대한전문건설협회 시공능력평가 공시 · {ko(latest)} 자료까지 반영 · {today.isoformat()} 자동 갱신</p></body></html>"""
    os.makedirs(SITE, exist_ok=True)
    open(os.path.join(SITE, "index.html"), "w", encoding="utf-8").write(html)
    print("site/index.html 생성:", latest, f"{len(html) // 1024}KB")


if __name__ == "__main__":
    main()
