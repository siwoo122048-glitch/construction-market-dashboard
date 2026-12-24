# 건설수주(선행) → 건설기성(동행) 시차 분석과 단순 전망
# 사용: python scripts/lead_lag.py data data/lead_lag.json data/lag_corr.csv
# 입력: orders_monthly.csv (국가데이터처 건설경기동향조사, 경상), output_monthly.csv (불변)
# 방법: 12개월 누계의 전년 동기 대비 증감률(YoY)끼리 시차 상관을 구해 가장 높은 시차 k를 찾고,
#       기성 YoY(t) = a + b × 수주 YoY(t-k) 를 최소제곱으로 적합해 앞으로 k개월의 기성 YoY를 추정한다.
#       추정 범위는 과거의 매달로 돌아가 그때까지의 자료로만 추정했을 때의 오차(backtest)로 정한다.
#       관계는 2015년 이후 자료로 구한다. 화면의 증감률 선은 기성이 있는 1997년 7월부터 모두 싣는다.
import csv, json, sys, statistics as st
FIT_FROM = '2015-01'
TEST_FROM = '2020-12'  # 이 달부터 되짚어 추정한다. 더 이르면 관계를 구할 자료가 너무 적다
D = sys.argv[1]
orders = {}
for r in csv.DictReader(open(D + '/orders_monthly.csv', encoding='utf-8')):
    if r['owner'] == '전체' and r['work_code'] == '0': orders[r['month']] = float(r['value'])
output = {r['month']: float(r['total']) for r in csv.DictReader(open(D + '/output_monthly.csv', encoding='utf-8')) if r['total']}
every = sorted(set(orders) & set(output))
def roll(s, months):
    out = {}
    for i in range(11, len(months)):
        out[months[i]] = sum(s[m] for m in months[i-11:i+1])
    return out
def yoy(s):
    ks = sorted(s); return {ks[i]: (s[ks[i]] / s[ks[i-12]] - 1) * 100 for i in range(12, len(ks))}
full_oy, full_qy = yoy(roll(orders, every)), yoy(roll(output, every))
recent = [m for m in every if m >= FIT_FROM]
oy, qy = yoy(roll(orders, recent)), yoy(roll(output, recent))
ks = sorted(oy)
def corr(k, oy=oy, qy=qy):
    ks = sorted(oy)
    xs, ys = [], []
    for i in range(k, len(ks)):
        if ks[i] in qy: xs.append(oy[ks[i-k]]); ys.append(qy[ks[i]])
    return st.correlation(xs, ys), xs, ys
res = [(k, corr(k)[0]) for k in range(0, 37)]
best = max(res, key=lambda t: t[1])[0]
full = max(((k, corr(k, full_oy, full_qy)[0]) for k in range(0, 37)), key=lambda t: t[1])
_, xs, ys = corr(best)
b, a = st.linear_regression(xs, ys)
resid = [y - (a + b * x) for x, y in zip(xs, ys)]
se = st.pstdev(resid)
def backtest():
    """TEST_FROM부터 매달, 그때까지의 자료로만 시차와 식을 다시 구해 추정하고 (추정, 실제)를 모은다."""
    out = []
    for n in range(ks.index(TEST_FROM) + 1, len(ks)):
        past_o, past_q = {m: oy[m] for m in ks[:n]}, {m: qy[m] for m in ks[:n]}
        k = max(range(0, min(37, n - 12)), key=lambda k: corr(k, past_o, past_q)[0])
        _, px, py = corr(k, past_o, past_q)
        slope, base = st.linear_regression(px, py)
        out += [(base + slope * oy[ks[n - 1 + j - k]], qy[ks[n - 1 + j]]) for j in range(1, k + 1) if n - 1 + j < len(ks)]
    return out
tests = backtest()
errors = sorted(abs(p - q) for p, q in tests)
half = errors[min(len(errors) - 1, int(len(errors) * 0.95))]  # 과거 오차의 95%가 이 안에 든다
test = {'from': TEST_FROM, 'n': len(tests), 'mae': round(st.mean(errors), 1), 'direction': round(100 * st.mean((p > 0) == (q > 0) for p, q in tests)), 'half': round(half, 1)}
rows = []
for m in sorted(full_oy):
    rows.append({'month': m, 'orders_yoy': round(full_oy[m], 2), 'output_yoy': round(full_qy[m], 2), 'kind': 'actual'})
# projection: next `best` months use orders yoy from last `best` months
last = ks[-1]
y0, m0 = int(last[:4]), int(last[5:])
for j in range(1, best + 1):
    mm = m0 + j; yy = y0 + (mm - 1) // 12; mm = (mm - 1) % 12 + 1
    src = ks[len(ks) - 1 - best + j]
    p = a + b * oy[src]
    rows.append({'month': f'{yy}-{mm:02d}', 'orders_yoy': None, 'output_yoy': round(p, 2), 'low': round(p - half, 2), 'high': round(p + half, 2), 'kind': 'projection'})
meta = [
    {'label': 'lead_lag.py', 'value': open(__file__, encoding='utf-8').read(), 'type': 'code', 'lang': 'python'},
    {'label': '입력', 'value': 'orders_monthly.csv, output_monthly.csv'},
    {'label': '가장 높은 시차', 'value': f'{best}개월 (상관계수 {dict(res)[best]:.2f})'},
    {'label': '회귀식', 'value': f'기성 YoY = {a:.2f} + {b:.3f} × {best}개월 전 수주 YoY, 잔차 표준편차 {se:.2f}%p'},
]
json.dump({'rows': rows, 'meta': meta, 'full': {'from': sorted(full_oy)[0], 'lag': full[0], 'corr': round(full[1], 2)}, 'test': test}, open(sys.argv[2], 'w', encoding='utf-8'), ensure_ascii=False)
with open(sys.argv[3], 'w', encoding='utf-8') as f:
    f.write('lag,corr\n')
    for k, c in res: f.write(f'{k},{round(c, 3)}\n')
print('최적 시차', best, '상관', round(dict(res)[best], 3))
