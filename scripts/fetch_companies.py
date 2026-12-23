"""대한건설협회(국토교통부 위탁) 「종합건설사업자 시공능력평가액 공시」 엑셀을 받아 data/companies/ 에 저장한다.

2017년 이후 5개 업종(토목건축·토목·건축·산업환경설비·조경)의 모든 종합건설사가 대상이다.
공시 파일이 지난번과 같으면 아무것도 하지 않는다. 정정 공시는 파일 주소가 바뀌므로 다시 받는다.
대표자와 전화번호는 회사 구분에만 쓰고 저장하지 않는다.
사용: pip install openpyxl && python scripts/fetch_companies.py [--force]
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

BASE = "https://info.cak.or.kr"
BOARD = BASE + "/lay1/bbs/S1T10C14/A/4/list.do?rows=10&cpage=%d"
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "companies")
FIRST_YEAR = 2017  # 이전 연도는 PDF·다른 양식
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
    """게시판에서 연도별 첨부 엑셀 주소를 찾는다. 같은 해가 여럿이면 위(최신) 글을 쓴다."""
    files = {}
    for page in (1, 2):
        s = get(BOARD % page).decode("utf-8", "replace")
        for uuid, name in re.findall(r"fnFileView\('attach',\s*'([0-9a-f-]+\.xlsx)'\)\"[^>]*>(.*?)</a>", s, re.S):
            name = html.unescape(re.sub(r"<[^>]+>", "", name)).strip()
            m = re.match(r"(20\d\d|\d\d)년도?", name)
            if not m or "시공능력평가" not in name:
                continue
            year = int(m[1]) if len(m[1]) == 4 else 2000 + int(m[1])
            if year >= FIRST_YEAR:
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
        got = parse(y, get(f"{BASE}/download.do?uuid={f['uuid']}"))
        print(y, len(got), f["name"])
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
