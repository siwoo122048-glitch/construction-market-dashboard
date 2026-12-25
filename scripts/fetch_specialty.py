"""대한전문건설협회 「전문건설업 시공능력평가 공시」를 받아 data/companies/specialty.csv 로 저장한다.

12개 대업종 체계가 시작된 2021년부터 모든 전문건설업체가 대상이다(기계설비·가스 업종은 다른 협회가 공시).
2021~2023년은 PDF, 2024년부터는 엑셀이다. 공시에는 순위가 없어 업종 안에서 평가액 순으로 매긴다.
공시 파일이 지난번과 같으면 아무것도 하지 않는다. 대표자와 전화번호는 회사 구분에만 쓰고 저장하지 않는다.
사용: pip install openpyxl pymupdf && python scripts/fetch_specialty.py [--force]
"""
import bisect
import collections
import concurrent.futures
import csv
import html
import io
import json
import os
import re
import sys
import urllib.parse
import zipfile

import openpyxl
import pymupdf

from fetch_companies import OUT, get, link, norm, num

BASE = "https://www.kosca.or.kr/bbs/"
BOARD = "bbsId=BBS000340&menuId=MENU001123"
FIRST_YEAR = 2021
# 업종 이름과, 시트·파일 이름에서 그 업종을 알아보는 글자
FIELDS = {"지반조성·포장": "지반", "실내건축": "실내", "금속·창호·지붕": "금속", "도장·습식·방수·석공": "도장",
          "조경식재·시설물": "조경", "철근·콘크리트": "철근|철콘", "구조물해체·비계": "해체", "상·하수도": "하수도",
          "철도·궤도": "궤도", "철강구조물": "철강", "수중·준설": "수중", "승강기·삭도": "승강기"}
# 한 업종이 여러 주력분야로 나뉘는 경우: 주력분야 시트 이름 → (업종, 표시 이름)
PARTS = {"토공": ("지반조성·포장", "토공"), "포장": ("지반조성·포장", "포장"), "보링": ("지반조성·포장", "보링·그라우팅·파일"),
         "금속": ("금속·창호·지붕", "금속구조물·창호·온실"), "지붕": ("금속·창호·지붕", "지붕판금·건축물조립"),
         "도장": ("도장·습식·방수·석공", "도장"), "습식": ("도장·습식·방수·석공", "습식·방수"), "석공": ("도장·습식·방수·석공", "석공"),
         "식재": ("조경식재·시설물", "조경식재"), "시설물": ("조경식재·시설물", "조경시설물"), "수중": ("수중·준설", "수중"),
         "준설": ("수중·준설", "준설"), "승강기": ("승강기·삭도", "승강기설치"), "삭도": ("승강기·삭도", "삭도설치")}
REGIONS = set("서울 부산 대구 인천 광주 대전 울산 세종 경기 강원 충북 충남 전북 전남 경북 경남 제주".split())


def find_files():
    """게시판에서 연도별 공시 글을 찾고 업종 파일과 (엑셀이면) 주력분야 파일 주소를 모은다."""
    s = get(f"{BASE}list.do?{BOARD}&page=1&searchWrd=" + urllib.parse.quote("시공능력")).decode("utf-8")
    files = {}
    for ntt, title in re.findall(r"boView\('(\d+)'\)\"[^>]*>(.*?)</a>", s, re.S):
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", title)).strip()
        m = re.match(r"(20\d\d)년 (전문건설업 시공능력 ?평가 공시|대업종 시공능력)", title)
        if not m or int(m[1]) < FIRST_YEAR or (m[1] == "2021" and "대업종" not in title):
            continue
        page = get(f"{BASE}view.do?{BOARD}&nttNo={ntt}").decode("utf-8")
        f = {}
        for url in re.findall(r'href="(https://filecdn[^"]+)"', page):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(html.unescape(url)).query)
            name, path = q["filename"][0], q["filepath"][0]
            if "주력분야" in name:
                f["parts"] = path
            elif "업종" in name:
                f["main"], f["name"] = path, name
        assert "main" in f, f"{title}: 업종 파일이 없음"
        files.setdefault(int(m[1]), f)
    return dict(sorted(files.items()))


def download(path):
    return get("https://filecdn.kosca.or.kr/common/ftpDownload?filename=f&filepath=" + urllib.parse.quote(path, safe=""))


def field_of(title):
    hit = [f for f, pat in FIELDS.items() if re.search(pat, title)]
    assert len(hit) == 1, f"업종을 알 수 없음: {title}"
    return hit[0]


def clean_reg(year, reg):
    """원본 엑셀이 82-10-21 같은 등록번호를 날짜로 바꿔 놓은 것을 되돌린다. 08-15처럼 두 칸이면 작성한 해가 붙어 있다."""
    reg = re.sub(r"\s", "", str(reg or ""))
    m = re.fullmatch(r"(\d{4})-(\d\d)-(\d\d)(00:00:00)?", reg)
    if m and m[1] < "2000":
        return f"{m[1][2:]}-{m[2]}-{m[3]}"
    if m and int(m[1]) >= year - 1:
        return f"{m[2]}-{m[3]}"
    return reg


def row(year, field, name, ceo, region, phone, reg, nums):
    keys = ("value", "perf", "mgmt", "tech", "trust", "work", "eng")
    clean = lambda v: re.sub(r"\s+", " ", str(v or "")).strip()
    return dict(year=year, field=field, name=clean(name), ceo=clean(ceo), region=clean(region), phone=clean(phone),
                reg=clean_reg(year, reg), **dict(zip(keys, nums)))


def parse_xlsx(year, blob):
    wb = openpyxl.load_workbook(io.BytesIO(blob), read_only=True, data_only=True)
    out = []
    for ws in wb:
        field, head = field_of(ws.title), ""
        for r in ws.iter_rows(values_only=True, max_col=13):
            if isinstance(r[0], (int, float)) and r[1]:
                out.append(row(year, field, *r[1:6], [num(v) for v in r[6:13]]))
            elif len(head) < 2000:
                head += "|".join(str(v or "") for v in r)
        assert re.search("등록번호.*총액.*실적.*경영.*기술.*신인도", head, re.S), f"{year} {field}: 머리글이 바뀜"
    return out


def parse_pdf(year, field, blob):
    """글자 위치로 열을 나눈다. 글자 열은 왼쪽, 숫자 열은 오른쪽이 맞춰져 있다."""
    doc = pymupdf.open(stream=blob, filetype="pdf")
    pages = [[w[:5] for w in p.get_text("words")] for p in doc]
    words = [w for p in pages for w in p]

    def mode(vals):
        return collections.Counter(round(v) for v in vals).most_common(1)[0][0]

    total = next(w for w in words if w[4] == "총액")
    name_x = mode(w[0] for w in words if 50 < w[0] < 100)
    region_x = mode(w[0] for w in words if w[4] in REGIONS)
    ceo_x = mode(w[0] for w in words if name_x + 60 < w[0] < region_x - 25)
    phone_x = mode(w[0] for w in words if region_x + 20 < w[0] < region_x + 60)
    reg_x = mode(w[0] for w in words if phone_x + 60 < w[0] < total[0] - 20)
    lefts = [name_x, ceo_x, region_x, phone_x, reg_x]
    edges = []  # 숫자 열 7개의 오른쪽 끝
    for x, _ in collections.Counter(round(w[2]) for w in words if w[0] > total[0] - 25 and re.fullmatch(r"-?[\d,]+", w[4])).most_common():
        if all(abs(x - e) > 12 for e in edges):
            edges.append(x)
        if len(edges) == 7:
            break
    edges.sort()
    out, seq = [], []
    for no, p in enumerate(pages):
        anchors = sorted(((w[1] + w[3]) / 2, int(w[4])) for w in p if w[2] < name_x - 1 and w[4].isdigit())
        ys = [a[0] for a in anchors]
        if not ys:
            continue
        cells = [[[] for _ in range(5)] + [None] * 7 for _ in ys]
        for w in p:
            y = (w[1] + w[3]) / 2
            if w[2] < name_x - 1 or y < ys[0] - 8:
                continue
            i = bisect.bisect(ys, y)
            i = min((j for j in (i - 1, i) if 0 <= j < len(ys)), key=lambda j: abs(ys[j] - y))
            if w[0] > total[0] - 25 and re.fullmatch(r"-?[\d,]+", w[4]):
                k = min(range(7), key=lambda j: abs(edges[j] - w[2]))
                if abs(edges[k] - w[2]) < 5:
                    cells[i][5 + k] = int(w[4].replace(",", ""))
            elif w[0] < total[0] - 5:
                cells[i][max(0, bisect.bisect(lefts, w[0] + 2) - 1)].append(w)
        for a, c in zip(anchors, cells):
            text = [" ".join(w[4] for w in sorted(ws, key=lambda w: (round((w[1] + w[3]) / 2 - a[0]) // 5, w[0]))) for ws in c[:5]]
            # 긴 상호는 대표자 칸에 붙어 한 낱말로 읽히므로 글자 위치로 나눈다
            if not text[1] and any(w[2] > ceo_x + 8 for w in c[0]):
                chars = [ch for b in doc[no].get_text("rawdict")["blocks"] for ln in b.get("lines", []) for sp in ln["spans"] for ch in sp["chars"]
                         if abs((ch["bbox"][1] + ch["bbox"][3]) / 2 - a[0]) < 5 and name_x - 2 < ch["bbox"][0] < region_x - 2]
                chars.sort(key=lambda ch: ch["bbox"][0])
                text[0] = "".join(ch["c"] for ch in chars if ch["bbox"][0] < ceo_x - 1)
                text[1] = "".join(ch["c"] for ch in chars if ch["bbox"][0] >= ceo_x - 1)
            # 대표자가 여럿이면 이름이 소재지 칸까지 이어져 "이경수전남"처럼 붙는다
            if not text[2] and text[1][-2:] in REGIONS:
                text[1], text[2] = text[1][:-2], text[1][-2:]
            # 숫자가 통째로 한 칸씩 오른쪽으로 밀려 찍힌 행은 되돌린다 (보유 기술인은 표 밖으로 나가 있다)
            if c[5] is None and c[11] is None and None not in c[6:11] and c[6] and c[6] == sum(c[7:11]):
                right = [w for w in p if w[0] > edges[6] and re.fullmatch(r"[\d,]+", w[4]) and abs((w[1] + w[3]) / 2 - a[0]) < 5]
                c[5:] = c[6:11] + [None] + [int(right[0][4].replace(",", "")) if right else None]
            # 긴 등록번호가 총액 칸을 덮은 행은 항목 합계로 채운다
            if c[5] is None and None not in c[6:10]:
                c[5] = max(0, sum(c[6:10]))
            seq.append(a[1])
            out.append(row(year, field, *text, c[5:]))
    assert seq == list(range(1, len(seq) + 1)), f"{year} {field}: 연번이 이어지지 않음"
    return out


def zip_items(blob):
    for i in zipfile.ZipFile(io.BytesIO(blob)).infolist():
        name = i.filename
        if not i.flag_bits & 0x800:
            name = name.encode("cp437").decode("cp949")
        yield name, i


def load_year(year, f):
    blob = download(f["main"])
    if f["main"].endswith(".xlsx"):
        rows = parse_xlsx(year, blob)
    else:
        z = zipfile.ZipFile(io.BytesIO(blob))
        rows = [r for name, i in zip_items(blob) for r in parse_pdf(year, field_of(name), z.read(i))]
    assert {r["field"] for r in rows} == set(FIELDS), f"{year}: 빠진 업종"
    # 총액 = 네 항목의 합(신인도 감점 포함)인지로 열이 어긋나지 않았는지 확인한다
    bad = [r for r in rows if r["value"] is None or r["region"] not in REGIONS or not r["name"] or not r["reg"]
           or abs(r["value"] - max(0, sum(r[k] or 0 for k in ("perf", "mgmt", "tech", "trust")))) > 3]
    print(year, len(rows), "합계가 안 맞는 행", len(bad), f["name"], flush=True)
    assert len(bad) < len(rows) * 0.002, bad[:5]
    for field in FIELDS:
        rs = sorted((r for r in rows if r["field"] == field), key=lambda r: -(r["value"] or 0))
        for i, r in enumerate(rs):
            r["rank"] = rs[i - 1]["rank"] if i and rs[i - 1]["value"] == r["value"] else i + 1
    return rows


def load_parts(path):
    """가장 최근 공시의 주력분야: (업종, 상호, 대표자, 소재지) → 주력분야 이름들"""
    out = collections.defaultdict(list)
    for ws in openpyxl.load_workbook(io.BytesIO(download(path)), read_only=True, data_only=True):
        hit = [v for k, v in PARTS.items() if ws.title.startswith(k) or (k in ("식재", "시설물") and "조경" + k in ws.title)]
        for field, part in hit[:1]:
            for r in ws.iter_rows(values_only=True, max_col=4):
                if isinstance(r[0], (int, float)) and r[1]:
                    out[(field, norm(str(r[1])), str(r[2]).strip(), str(r[3]).strip())].append(part)
    return out


def main():
    files = find_files()
    assert files and list(files) == list(range(FIRST_YEAR, max(files) + 1)), f"빠진 연도: {list(files)}"
    meta_path = os.path.join(OUT, "specialty_meta.json")
    old = json.load(open(meta_path, encoding="utf-8")) if os.path.exists(meta_path) else {}
    if old.get("files") == {str(y): f for y, f in files.items()} and "--force" not in sys.argv:
        print("새 공시 없음:", max(files))
        return
    with concurrent.futures.ProcessPoolExecutor() as ex:
        rows = [r for rs in ex.map(load_year, files, files.values()) for r in rs]
    years, last = list(files), max(files)
    parts = load_parts(files[last]["parts"]) if files[last].get("parts", "").endswith(".xlsx") else {}
    comps = link(rows, bridge=True)

    def latest(c):
        return max((r for ys in c for r in ys.values()), key=lambda r: (r["year"], r["value"] or 0))

    comps.sort(key=lambda c: (-latest(c)["year"], -(latest(c)["value"] or 0), latest(c)["name"]))
    order = list(FIELDS)
    with open(os.path.join(OUT, "specialty.csv"), "w", encoding="utf-8", newline="") as fp:
        w = csv.writer(fp, lineterminator="\n")
        w.writerow(["company_id", "company", "region", "field", "reg_no", "last_year", "names", "parts"]
                   + [f"{k}_{y}" for k in ("value", "rank", "work") for y in years] + ["perf", "mgmt", "tech", "trust", "engineers"])
        for i, c in enumerate(comps, 1):
            top = latest(c)
            for ys in sorted(c, key=lambda ys: order.index(next(iter(ys.values()))["field"])):
                z = ys[max(ys)]
                names, prev = [], None
                for y in sorted(ys):
                    if norm(ys[y]["name"]) != prev:
                        prev = norm(ys[y]["name"])
                        names.append(f"{y}:{ys[y]['name']}")
                tag = parts.get((z["field"], norm(z["name"]), z["ceo"], z["region"]), []) if z["year"] == last else []
                w.writerow([i, top["name"], top["region"], z["field"], z["reg"], z["year"], "|".join(names) if len(names) > 1 else "", "|".join(dict.fromkeys(tag))]
                           + [ys[y][k] if y in ys else "" for k in ("value", "rank", "work") for y in years]
                           + [z[k] for k in ("perf", "mgmt", "tech", "trust", "eng")])
    json.dump({"years": years, "files": files, "companies": len(comps), "listed": sum(latest(c)["year"] == last for c in comps)},
              open(meta_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("회사", len(comps), "면허", sum(map(len, comps)))


if __name__ == "__main__":
    main()
