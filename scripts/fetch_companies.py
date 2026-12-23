"""대한건설협회(국토교통부 위탁) 「종합건설사업자 시공능력평가액 공시」 엑셀을 받아 data/companies/ 에 저장한다.

2007년 이후 5개 업종(토목건축·토목·건축·산업환경설비·조경)의 모든 종합건설사가 대상이다.
2007~2015년은 옛 양식 엑셀, 2016년은 업종별 PDF라 따로 읽는다. 2007년보다 이른 공시는 게시판에 없다.
공시 파일이 지난번과 같으면 아무것도 하지 않는다. 정정 공시는 파일 주소가 바뀌므로 다시 받는다.
대표자와 전화번호는 회사 구분에만 쓰고 저장하지 않는다.
사용: pip install openpyxl xlrd pymupdf && python scripts/fetch_companies.py [--force]
"""
import collections
import csv
import html
import io
import json
import os
import re
import sys
import time
import urllib.request

import openpyxl
import pymupdf
import xlrd

BASE = "https://info.cak.or.kr"
BOARD = BASE + "/lay1/bbs/S1T10C14/A/4/list.do?rows=10&cpage=%d"
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "companies")
FIRST_YEAR = 2007  # 게시판에 있는 가장 이른 공시
FIELDS = ["토건", "토목", "건축", "산설", "조경"]


def get(url, tries=3):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            return urllib.request.urlopen(req, timeout=120).read()
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(5 * (i + 1))


def find_files():
    """게시판에서 연도별 첨부 파일을 찾는다. 같은 해가 여럿이면 위(최신) 글을 쓴다. 2016년만 업종별 PDF 5개다."""
    files = {}
    for page in (1, 2):
        s = get(BOARD % page).decode("utf-8", "replace")
        for uuid, name in re.findall(r"fnFileView\('attach',\s*'([0-9a-f-]+\.(?:xlsx?|pdf))'\)\"[^>]*>(.*?)</a>", s, re.S):
            name = html.unescape(re.sub(r"<[^>]+>", "", name)).strip()
            m = re.match(r"(?:\[[^]]*\]|\d{6}_)?(20\d\d|\d\d)년도?", name)
            if not m or "시공능력평가" not in name:
                continue
            year = int(m[1]) if len(m[1]) == 4 else 2000 + int(m[1])
            if year < FIRST_YEAR or uuid.endswith(".pdf") != (year == 2016):
                continue
            if year == 2016:
                field = next(f for f in FIELDS if f"({f})" in name)
                files.setdefault(year, {}).setdefault(field, {"uuid": uuid, "name": name})
            else:
                files.setdefault(year, {"uuid": uuid, "name": name})
    return dict(sorted(files.items()))


def norm(name):
    return re.sub(r"\s|\(주\)|㈜|주식회사|\(유\)|유한회사", "", name)


def num(v):
    return int(round(v)) if isinstance(v, (int, float)) else None


def parse(year, blob):
    """한 해 파일 → 행 목록. 열 배치는 연도마다 뒤쪽(실적·기술인)만 다르다."""
    wb = openpyxl.load_workbook(io.BytesIO(blob), read_only=True, data_only=True)
    out = []
    for ws in wb:
        field = next((f for f in FIELDS if f in ws.title), None)
        assert field, f"{year}: 모르는 시트 {ws.title}"
        head, count = [], 0
        for r in ws.iter_rows(values_only=True):
            r = list(r) + [None] * (18 - len(r))
            if not isinstance(r[6], (int, float)) or not r[1]:
                head.append(r)
                continue
            if not count:
                # 머리글 여러 줄을 열마다 합쳐서 실적·기술인 열을 찾는다
                h = ["".join(str(x[i] or "") for x in head[1:]) for i in range(18)]
                eng = next(i for i in range(11, 18) if "보유기술" in h[i] or "기술자수" in h[i])
                start = 13 if field == "토건" else 11
                works = list(range(start, eng))
                assert len(works) in (1, 2, 3), f"{year} {field}: 실적 열 {h}"
                assert "경영" in h[8] and "신인도" in h[10], f"{year} {field}: 머리글이 바뀜 {h}"
            count += 1
            # 토건 실적: 합계 열이 있으면 합계, 토목·건축 두 열뿐이면 더한다
            w = [num(r[i]) for i in works]
            work = (None if w == [None, None] else sum(x or 0 for x in w)) if len(works) == 2 else w[0]
            civil, build = (num(r[11]), num(r[12])) if field == "토건" else (None, None)
            out.append(dict(year=year, field=field, rank=num(r[0]), name=re.sub(r"\s+", " ", str(r[1])).strip(),
                            ceo=str(r[2]).strip(), region=str(r[3]).strip(), reg=str(r[5]).strip(), value=num(r[6]),
                            perf=num(r[7]), mgmt=num(r[8]), tech=num(r[9]), trust=num(r[10]),
                            civil=civil, build=build, work=work, eng=num(r[eng])))
        assert count > 100, f"{year} {field}: {count}행뿐"
    assert {r["field"] for r in out} == set(FIELDS), f"{year}: 빠진 업종"
    return out


def row(year, field, rank, name, ceo, region, reg, value, work, eng, **more):
    """옛 양식 한 줄. 구성 항목은 공시에 있을 때만 채운다."""
    return dict(dict.fromkeys(("perf", "mgmt", "tech", "trust", "civil", "build")), year=year, field=field, rank=rank,
                name=re.sub(r"\s+", " ", name).strip(), ceo=re.sub(r"\s+", " ", ceo).strip(), region=region.strip(),
                reg=reg.strip(), value=value, work=work, eng=eng, **more)


def parse_old(year, blob):
    """2007~2015년 엑셀. 열 순서가 해마다 달라 머리글 이름으로 찾는다."""
    if blob[:2] == b"PK":
        wb = openpyxl.load_workbook(io.BytesIO(blob), read_only=True, data_only=True)
        sheets = [(ws.title, ws.iter_rows(values_only=True)) for ws in wb]
    else:
        wb = xlrd.open_workbook(file_contents=blob)
        sheets = [(ws.name, [ws.row_values(i) for i in range(ws.nrows)]) for ws in wb.sheets()]
    text = lambda v: str(int(v)) if isinstance(v, float) else str(v or "")
    out = []
    for title, body in sheets:
        field = next((f for f in FIELDS if f in title), None)
        assert field, f"{year}: 모르는 시트 {title}"
        col, count = None, 0
        for r in body:
            h = [re.sub(r"\s", "", str(v or "")) for v in r]
            if "상호" in h:
                find = lambda k: next(i for i, v in enumerate(h) if k in v)
                col = {k: find(v) for k, v in dict(rank="연번", name="상호", ceo="대표자", region="소재지", reg="등록번호",
                                                   value="시공능력평가액", work="건설공사실적", eng="기술자수").items()}
            elif col and r[col["name"]] and isinstance(r[col["value"]], (int, float)):
                g = {k: r[i] for k, i in col.items()}
                split = dict(civil=num(r[col["value"] + 1]), build=num(r[col["value"] + 2])) if field == "토건" else {}
                out.append({**row(year, field, num(g["rank"]), text(g["name"]), text(g["ceo"]), text(g["region"]), text(g["reg"]),
                                  num(g["value"]), num(g["work"]), num(g["eng"])), **split})
                count += 1
        assert count > 100, f"{year} {field}: {count}행뿐"
    assert {r["field"] for r in out} == set(FIELDS), f"{year}: 빠진 업종"
    return out


def parse_2016(field, blob):
    """2016년 PDF. 글자 위치로 줄과 칸을 나누고, 구성 항목 합계로 검산한다."""
    out = []
    phone = re.compile(r"^\(?0\d{1,3}\)?-?\d")
    for page in pymupdf.open(stream=blob, filetype="pdf"):
        lines = []
        for w in sorted(page.get_text("words"), key=lambda w: (w[1] + w[3]) / 2):
            y = (w[1] + w[3]) / 2
            if lines and abs(y - lines[-1][0]) < 4:
                lines[-1][1].append(w)
            else:
                lines.append([y, [w]])
        for _, ws in lines:
            t = [w[4] for w in sorted(ws)]
            if not re.fullmatch(r"[\d,]+", t[0]) or len(t) < 9:
                continue
            tail = 9 if field == "토건" else 7
            nums = t[-tail:]
            assert all(re.fullmatch(r"-?[\d,]+", x) for x in nums), f"2016 {field}: {t}"
            v = [int(x.replace(",", "")) for x in nums]
            assert abs(v[0] - sum(v[1:5])) <= 3, f"2016 {field}: 합계가 안 맞음 {t}"
            left = t[1:-tail]
            reg = left.pop()
            if left and phone.match(left[-1]):
                left.pop()
            at = next(i for i in range(len(left) - 1, 0, -1) if left[i] in REGIONS)
            region, who = left[at], [w for w in sorted(ws)][1:1 + at]
            # 이름 칸과 대표자 칸은 칸 경계(대표자 머리글 왼쪽)로 나눈다
            edge = CEO_X[field]
            name = " ".join(w[4] for w in who if (w[0] + w[2]) / 2 < edge)
            ceo = " ".join(w[4] for w in who if (w[0] + w[2]) / 2 >= edge)
            assert name, f"2016 {field}: 상호가 없음 {t}"
            out.append({**row(2016, field, int(t[0].replace(",", "")), name, ceo, region, reg, v[0], v[-2], v[-1]),
                        **dict(zip(("perf", "mgmt", "tech", "trust"), v[1:5])),
                        **(dict(civil=v[5], build=v[6]) if field == "토건" else {})})
    assert len(out) > 100, f"2016 {field}: {len(out)}행뿐"
    return out


REGIONS = set("서울 부산 대구 인천 광주 대전 울산 세종 경기 강원 충북 충남 전북 전남 경북 경남 제주".split())
CEO_X = {"토건": 172, "토목": 190, "건축": 190, "산설": 190, "조경": 190}


def load(year, f):
    fetch = lambda f: get(f"{BASE}/download.do?uuid={f['uuid']}")
    if year == 2016:
        return [r for field in FIELDS for r in parse_2016(field, fetch(f[field]))]
    return (parse if year > 2016 else parse_old)(year, fetch(f))


def link(rows, bridge=False):
    """면허(업종+등록번호)를 연도끼리 잇고, 마지막으로 공시된 해에 상호·대표자·소재지가 같은 면허를 한 회사로 묶는다.

    bridge: 등록관청이 바뀌면 등록번호가 새로 나오는 전문건설업용. 끊긴 면허와 새 면허의 상호와 대표자(또는 전화번호)가
    같고 그런 짝이 하나뿐이면 같은 면허로 잇는다.
    """
    dup = collections.Counter((r["year"], r["field"], r["reg"]) for r in rows)
    shared = {(f, g) for (_, f, g), n in dup.items() if n > 1}
    lic = collections.defaultdict(dict)
    for r in rows:
        key = (r["field"], r["reg"]) + ((norm(r["name"]),) if (r["field"], r["reg"]) in shared else ())
        lic[key].setdefault(r["year"], r)
    if bridge:
        years = sorted({r["year"] for r in rows})
        # 바로 다음 해로 이어지는 짝부터 찾고, 마지막에 몇 해 건너뛴 짝을 찾는다
        for y in years[1:] + [None]:
            for who in ("ceo", "phone"):
                tail, start = collections.defaultdict(list), collections.defaultdict(list)
                for k, ys in lic.items():
                    a, z = ys[min(ys)], ys[max(ys)]
                    if z[who] and (z["year"] == y - 1 if y else z["year"] < years[-1]):
                        tail[(k[0], norm(z["name"]), z[who])].append(k)
                    if a[who] and (a["year"] == y if y else True):
                        start[(k[0], norm(a["name"]), a[who])].append(k)
                for key, ks in tail.items():
                    new = [k for k in start.get(key, []) if k not in ks]
                    if len(ks) == len(new) == 1 and min(lic[new[0]]) > max(lic[ks[0]]):
                        lic[new[0]] = {**lic.pop(ks[0]), **lic[new[0]]}
    ident = collections.defaultdict(list)
    for k, ys in lic.items():
        for y, r in ys.items():
            ident[(y, norm(r["name"]), r["ceo"], r["region"])].append(k)
    parent = {k: k for k in lic}

    def root(k):
        while parent[k] != k:
            k = parent[k]
        return k

    fields_of = {k: {(k[0], y) for y in ys} for k, ys in lic.items()}
    for k, ys in lic.items():
        y = max(ys)
        r = ys[y]
        for o in ident[(y, norm(r["name"]), r["ceo"], r["region"])]:
            a, b = root(k), root(o)
            # 같은 해에 같은 업종 면허가 둘이면 다른 회사로 본다
            if a != b and not fields_of[a] & fields_of[b]:
                parent[b] = a
                fields_of[a] |= fields_of[b]
    groups = collections.defaultdict(list)
    for k in lic:
        groups[root(k)].append(lic[k])
    return list(groups.values())


def main():
    files = find_files()
    assert files, "공시 파일을 찾지 못함"
    meta_path = os.path.join(OUT, "meta.json")
    old = json.load(open(meta_path, encoding="utf-8")) if os.path.exists(meta_path) else {}
    if old.get("files") == {str(y): f for y, f in files.items()} and "--force" not in sys.argv:
        print("새 공시 없음:", max(files))
        return
    assert list(files) == list(range(FIRST_YEAR, max(files) + 1)), f"빠진 연도: {list(files)}"
    rows = []
    for y, f in files.items():
        got = load(y, f)
        print(y, len(got), f.get("name", "업종별 PDF 5개"))
        rows += got
    years, last = list(files), max(files)
    comps = link(rows)

    def latest(c):
        return max((r for ys in c for r in ys.values()), key=lambda r: (r["year"], r["value"]))

    comps.sort(key=lambda c: (-latest(c)["year"], -latest(c)["value"], latest(c)["name"]))
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "companies.csv"), "w", encoding="utf-8", newline="") as fp:
        w = csv.writer(fp, lineterminator="\n")
        w.writerow(["company_id", "company", "region", "field", "reg_no", "last_year", "names"]
                   + [f"{k}_{y}" for k in ("value", "rank", "work") for y in years]
                   + ["perf", "mgmt", "tech", "trust", "civil", "build", "engineers"])
        for i, c in enumerate(comps, 1):
            top = latest(c)
            for ys in sorted(c, key=lambda ys: FIELDS.index(next(iter(ys.values()))["field"])):
                z = ys[max(ys)]
                names, prev = [], None
                for y in sorted(ys):
                    if norm(ys[y]["name"]) != prev:
                        prev = norm(ys[y]["name"])
                        names.append(f"{y}:{ys[y]['name']}")
                w.writerow([i, top["name"], top["region"], z["field"], z["reg"], z["year"], "|".join(names) if len(names) > 1 else ""]
                           + [ys[y][k] if y in ys else "" for k in ("value", "rank", "work") for y in years]
                           + [z[k] for k in ("perf", "mgmt", "tech", "trust", "civil", "build", "eng")])
    json.dump({"years": years, "files": files, "companies": len(comps), "listed": sum(latest(c)["year"] == last for c in comps)},
              open(meta_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("회사", len(comps), "면허", sum(map(len, comps)))


if __name__ == "__main__":
    main()
