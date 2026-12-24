// 시도 경계 → data/korea_map.json (지도용 SVG 경로). 행정구역이 바뀔 때만 한 번 실행한다.
//   npm i --no-save korea-drilldown-svg-map@0.1.0 topojson-client topojson-server topojson-simplify d3-geo
//   node scripts/make_map.mjs [all.topo.json 위치]
// 원본: 통계청·행정안전부 경계를 정리한 vuski/admdongkor 2026-02-01판 (MIT)
import fs from 'node:fs';
import { feature, merge } from 'topojson-client';
import { topology } from 'topojson-server';
import { presimplify, simplify } from 'topojson-simplify';
import { geoTransverseMercator, geoPath } from 'd3-geo';

const src = process.argv[2] || 'node_modules/korea-drilldown-svg-map/data/boundaries/sido/all.topo.json';
const NAME = { 11: '서울', 26: '부산', 27: '대구', 28: '인천', 29: '광주·전남', 30: '대전', 31: '울산', 36: '세종', 41: '경기', 43: '충북', 44: '충남', 46: '광주·전남', 47: '경북', 48: '경남', 50: '제주', 51: '강원', 52: '전북' };
const W = 1000, TOL = 6, MIN_RING = 14; // 폭 1000 기준. MIN_RING보다 작은 섬은 화면에서 점보다 작아 뺀다
const raw = JSON.parse(fs.readFileSync(src, 'utf8')), geoms = raw.objects.regions.geometries;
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
