# KOSIS에서 새로 받은 월·연 자료를 저장된 CSV와 한 칸씩 대조한다 (변환 코드는 쓰지 않는다)
import csv, collections as C
from concurrent.futures import ThreadPoolExecutor
from fetch_kosis import fetch
R=lambda f:list(csv.DictReader(open('data/'+f,encoding='utf-8')))
v=lambda x:None if x['DT'] in ('','-',None) else float(x['DT'])
m=lambda p:p[:4]+'-'+p[4:]
def spans(a,step): return [(f'{y}01',f'{min(y+step-1,2026)}12') for y in range(a,2027,step)]
def many(org,t,a,step,**o):
    with ThreadPoolExecutor(4) as p: return [x for r in p.map(lambda s:fetch(org,t,'M',*s,**o),spans(a,step)) for x in r]
def cmp(name,raw,sto,tol):
    ks=set(raw)|set(sto); bad=[(k,raw.get(k),sto.get(k)) for k in sorted(ks) if raw.get(k) is None or sto.get(k) is None or abs(raw[k]-sto[k])>tol]
    print(name,'대조',len(ks),'칸, 다름',len(bad),bad[:6],flush=True)
def go(f):
    try: f()
    except Exception as e: print('실패',f.__name__,str(e)[:200],flush=True)
def orders():
    own={'0':'전체','1':'공공','2':'민간'}; raw={}; oth=C.Counter(); tot=C.Counter()
    for x in many('101','DT_1G1B002',1990,3,objL1='0+1+2+3+4+',objL2='ALL'):
        if v(x) is None: continue
        if x['C1'] in own: raw[m(x['PRD_DE']),own[x['C1']],x['C2']]=v(x)/100
        if x['C2']=='0': (tot if x['C1']=='0' else oth)[x['PRD_DE']]+=v(x)
    cmp('수주(월)',raw,{(r['month'],r['owner'],r['work_code']):float(r['value']) for r in R('orders_monthly.csv')},.51)
    print('공공+민간+외국기관+민자가 전체와 다른 달',[(k,round(tot[k]-oth[k])) for k in sorted(tot) if abs(tot[k]-oth[k])>100][:10])
    s=C.Counter()
    for (a,b,c),q in raw.items():
        if a<'2026': s[a[:4],b,c]+=q
    an={(x['PRD_DE'],own[x['C1']],x['C2']):v(x)/100 for x in fetch('101','DT_1G1B002','Y','1990','2025',objL1='0+1+2+',objL2='ALL') if v(x) is not None}
    print('수주: 월 합계와 KOSIS 연간 값이 다른 칸',[(k,round(s[k]),round(q)) for k,q in sorted(an.items()) if abs(s[k]-q)>2][:8],'중',len(an))
def output():
    raw={}
    for t,k in (('DT_1G18011',{'0':'total','1':'building','2':'civil'}),('DT_1G18008',{'1':'public_nominal','2':'private_nominal'})):
        for x in many('101',t,1997,10):
            if x['C1'] in k and v(x) is not None: raw[m(x['PRD_DE']),k[x['C1']]]=v(x)/100
    cmp('기성(월)',raw,{(r['month'],k):float(r[k]) for r in R('output_monthly.csv') for k in r if k!='month' and r[k]},.51)
N={'서울특별시':'서울','부산광역시':'부산','대구광역시':'대구','인천광역시':'인천','대전광역시':'대전','울산광역시':'울산','세종특별자치시':'세종','경기도':'경기','강원도':'강원','강원특별자치도':'강원','충청북도':'충북','충청남도':'충남','전라북도':'전북','전북특별자치도':'전북','경상북도':'경북','경상남도':'경남','제주특별자치도':'제주','총계':'전국','전국':'전국'}
def regs(xs,div):
    g=C.defaultdict(dict)
    for x in xs:
        if v(x) is not None: g[m(x['PRD_DE'])][x['C1_NM'].strip()]=v(x)/div
    out={}
    for p,d in g.items():
        for n,q in d.items():
            if n in N: out[p,N[n]]=q
        j=d.get('전남광주통합특별시'); a=[d[n] for n in ('광주광역시','전라남도') if n in d]
        if j is not None or a: out[p,'광주·전남']=j if j is not None else sum(a)
    return out
def region():
    cmp('시도별 수주(월)',regs(many('101','DT_1G1B035',2000,5,objL1='ALL',objL2='0'),100),{(r['period'],r['region']):float(r['value']) for r in R('region_orders.csv') if r['period_type']=='month'},1.01)
def area():
    S=R('permit_start_monthly.csv')
    for t,c,i,k in (('DT_MLTM_2200','131037927','10T1','permit_area'),('DT_MLTM_2202','131037927','12T1','start_area')):
        b='13102792710' if '10T1'==i else '13102792712'
        cmp(k,regs(many('116',t,2011,5,itm=c+i,objL1='ALL',objL2=b+'B.0001',objL3=b+'C.0001',objL4=b+'D.0002',objL5=b+'E.0001'),1000),{(r['month'],r['region']):float(r[k]) for r in S if r[k] and r['month']>='2011'},.051)
def cost():
    k={'건설':'all','주거용건물':'residential','비주거용건물':'nonresidential','토목건설':'civil'}; raw={}
    for x in many('397','DT_39701_A003',2000,10,objL1='ALL'):
        if x['C1_NM'] in k and v(x) is not None: raw[m(x['PRD_DE']),k[x['C1_NM']]]=v(x)
    cmp('공사비지수(월)',raw,{(r['month'],a):float(r[a]) for r in R('cost_index_monthly.csv') for a in r if a!='month' and r[a]},.005)
for f in (orders,output,region,area,cost): go(f)
