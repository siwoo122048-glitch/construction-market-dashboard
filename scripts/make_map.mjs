// 시도 경계 → data/korea_map.json, 시도 안의 시군구 경계 → data/sigungu_map.json (지도용 SVG 경로). 행정구역이 바뀔 때만 한 번 실행한다.
//   npm i --no-save korea-drilldown-svg-map@0.1.0 topojson-client topojson-server topojson-simplify d3-geo polylabel@1
//   node scripts/make_map.mjs [boundaries 폴더 위치]
// 원본: 통계청·행정안전부 경계를 정리한 vuski/admdongkor 2026-02-01판 (MIT)
import fs from 'node:fs';
import { feature, merge } from 'topojson-client';
import { topology } from 'topojson-server';
import { presimplify, simplify } from 'topojson-simplify';
import { geoTransverseMercator, geoPath } from 'd3-geo';
import polylabel from 'polylabel';

const src = process.argv[2] || 'node_modules/korea-drilldown-svg-map/data/boundaries';
const NAME = { 11: '서울', 26: '부산', 27: '대구', 28: '인천', 29: '광주·전남', 30: '대전', 31: '울산', 36: '세종', 41: '경기', 43: '충북', 44: '충남', 46: '광주·전남', 47: '경북', 48: '경남', 50: '제주', 51: '강원', 52: '전북' };
const W = 1000, TOL = 6, MIN_RING = 14; // 폭 1000 기준. MIN_RING보다 작은 섬은 화면에서 점보다 작아 뺀다
const raw = JSON.parse(fs.readFileSync(src + '/sido/all.topo.json', 'utf8')), geoms = raw.objects.regions.geometries;
const far = (ring) => ring[0][0] > 130.5; // 울릉도와 독도는 오른쪽 위 작은 상자에 따로 그린다
const area = (r) => Math.abs(r.reduce((s, p, i) => { const q = r[(i + 1) % r.length]; return s + p[0] * q[1] - q[0] * p[1]; }, 0)) / 2;
const regions = [...new Set(Object.values(NAME))].map((name) => {
  const g = merge(raw, geoms.filter((x) => NAME[x.properties.code] === name));
  return { name, main: g.coordinates.filter((p) => !far(p[0])), isles: g.coordinates.filter((p) => far(p[0])) };
});
const geo = (coordinates) => ({ type: 'MultiPolygon', coordinates });
const base = geoTransverseMercator().rotate([-127.8, -36]);
const fit = base.fitWidth(W, { type: 'GeometryCollection', geometries: regions.map((r) => geo(r.main)) });
const project = (polys, pr) => polys.map((p) => p.map((r) => r.map((c) => pr(c))));
const flat = regions.map((r) => ({ ...r, main: project(r.main, fit).filter((p) => area(p[0]) >= MIN_RING) }));
// 이웃한 시도의 경계가 어긋나지 않도록 공유 경계를 유지한 채 단순화한다
const topo = simplify(presimplify(topology(Object.fromEntries(flat.map((r) => [r.name, geo(r.main)])), 1e5)), TOL);
const draw = geoPath(null).digits(1);
const out = { source: '통계청·행정안전부 행정구역 경계(vuski/admdongkor 2026-02-01판, MIT)', width: W, height: 0, regions: {}, isles: {} };
flat.forEach((r) => { out.regions[r.name] = draw(feature(topo, topo.objects[r.name])); out.height = Math.max(out.height, Math.ceil(draw.bounds(feature(topo, topo.objects[r.name]))[1][1])); });
// 울릉도와 독도: 사이 거리는 줄이고 모양만 보여 준다
const isles = regions.find((r) => r.isles.length).isles, ull = isles.filter((p) => p[0][0][0] < 131.3), dok = isles.filter((p) => p[0][0][0] >= 131.3);
console.log('울릉도', ull.length, '독도', dok.length);
const box = (polys, s) => draw({ type: 'MultiPolygon', coordinates: project(polys, geoTransverseMercator().rotate([-131, -37.4]).fitSize([s, s], geo(polys))) });
out.isles = { ulleung: box(ull, 44), dokdo: dok.length ? box(dok, 14) : '' };
fs.writeFileSync(new URL('../data/korea_map.json', import.meta.url), JSON.stringify(out));
console.log(out.height, JSON.stringify(out).length, Object.entries(out.regions).map(([k, v]) => k + ':' + v.length + ' ' + draw.bounds(feature(topo, topo.objects[k])).flat().map(Math.round)).join('\n'));

// ---------- 시도 안의 시군구. 수원시장안구처럼 시 안의 구는 시로 합친다 ----------
const S = 600, sgg = JSON.parse(fs.readFileSync(src + '/sgg/all.topo.json', 'utf8')), units = Object.values(sgg.objects)[0].geometries;
// 본토에서 먼 섬까지 넣으면 나머지가 너무 작아져, 먼 섬은 왼쪽 위(경북은 오른쪽 위) 작은 상자에 옮겨 그린다. 점처럼 작은 충남·전북의 먼 섬은 뺀다
const FAR_NAME = { 인천: '백령·대청·연평', '광주·전남': '신안 먼 섬', 경북: '울릉군', 제주: '추자도' };
const FAR = { 인천: (c) => c[0] < 125.95, '광주·전남': (c) => c[0] < 125.75, 충남: (c) => c[0] < 126, 전북: (c) => c[0] < 126.1, 경북: (c) => c[0] > 130.5, 제주: (c) => c[1] > 33.7 };
const drill = {};
for (const name of regions.map((r) => r.name).filter((n) => n !== '세종')) {
  const here = units.filter((g) => NAME[g.properties.sidoCode] === name), city = (g) => g.properties.name.replace(/^(.+시).+구$/, '$1'), isFar = FAR[name] || (() => false);
  const parts = [...new Set(here.map(city))].map((n) => { const m = merge(sgg, here.filter((g) => city(g) === n)).coordinates; return { n, near: m.filter((p) => !isFar(p[0][0])), far: m.filter((p) => isFar(p[0][0])) }; });
  const all = geo(parts.flatMap((p) => p.near)), lon = here[0] && geoPath().centroid(all)[0], pr = geoTransverseMercator().rotate([-lon, -36]).fitSize([S, S], all);
  const b = geoPath(pr).bounds(all), k0 = pr.translate(); pr.translate([k0[0] - b[0][0], k0[1] - b[0][1]]);
  const [w, h] = [b[1][0] - b[0][0], b[1][1] - b[0][1]].map(Math.ceil);
  const fl = parts.map((p) => ({ n: p.n, c: project(p.near, pr) })).map((p) => { const big = Math.max(0, ...p.c.map((q) => area(q[0]))); return { n: p.n, c: p.c.filter((q) => area(q[0]) >= Math.min(20, big)) }; });
  const tp = simplify(presimplify(topology(Object.fromEntries(fl.filter((p) => p.c.length).map((p) => [p.n, geo(p.c)])), 1e5)), 6);
  drill[name] = { w, h, units: fl.map((p) => {
    if (!p.c.length) return { n: p.n };
    const f = feature(tp, tp.objects[p.n]), g = f.type === 'Feature' ? f.geometry : f, polys = (g.type === 'Polygon' ? [g.coordinates] : g.coordinates).filter((q) => q[0] && q[0].length > 3);
    const top = polys.reduce((a, q) => (area(q[0]) > area(a[0]) ? q : a)), at = polylabel(top, 1); // 글자 자리: 가장 넓은 덩어리의 한가운데와 그 여유 반지름
    return { n: p.n, d: draw({ type: 'MultiPolygon', coordinates: polys }), x: Math.round(at[0]), y: Math.round(at[1]), r: Math.round(at.distance) };
  }) };
  const farParts = parts.filter((p) => p.far.length);
  if (farParts.length && FAR_NAME[name]) {
    const one = geo(farParts.flatMap((p) => p.far)), q = geoTransverseMercator().rotate([-lon, -36]).fitSize([90, 90], one);
    drill[name].far = farParts.map((p) => ({ n: p.n, d: draw({ type: 'MultiPolygon', coordinates: project(p.far, q).filter((x) => area(x[0]) >= 0.6) }) })).filter((p) => p.d);
    drill[name].farName = FAR_NAME[name];
    drill[name].right = name === '경북';
  }
}
fs.writeFileSync(new URL('../data/sigungu_map.json', import.meta.url), JSON.stringify(drill));
for (const [k, v] of Object.entries(drill)) console.log(k, v.w, v.h, v.units.length, 'bytes', JSON.stringify(v).length, 'far', (v.far || []).map((f) => f.n + f.d.length).join());
