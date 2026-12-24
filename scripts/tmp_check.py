import json, sys
from fetch_kosis import fetch
out = {}
def g(k, *a, **o):
    try: out[k] = [{x: r.get(x) for x in ('TBL_NM','C1','C1_NM','C2','C2_NM','C3_NM','C4_NM','C5_NM','ITM_NM','UNIT_NM','PRD_DE','DT')} for r in fetch(*a, **o)]
    except Exception as e: out[k] = str(e)[:200]
g('orders','101','DT_1G1B002','M','202610','202610',objL1='ALL',objL2='ALL')
g('orders19','101','DT_1G1B002','Y','2019','2025',objL1='ALL',objL2='0')
g('output','101','DT_1G18011','M','202610','202610')
g('output2','101','DT_1G18008','M','202610','202610')
g('region','101','DT_1G1B035','M','202610','202610',objL1='ALL',objL2='ALL')
g('permit','116','DT_MLTM_2200','M','202610','202610',itm='13103792710T1',objL1='ALL',objL2='13102792710B.0001',objL3='13102792710C.0001',objL4='13102792710D.0002',objL5='13102792710E.0001')
g('start','116','DT_MLTM_2202','M','202610','202610',itm='13103792712T1',objL1='ALL',objL2='13102792712B.0001',objL3='13102792712C.0001',objL4='13102792712D.0002',objL5='13102792712E.0001')
g('cost','397','DT_39701_A003','M','202610','202610',objL1='ALL')
g('house','116','DT_MLTM_626','Y','2012','2014',objL1='ALL',objL2='ALL',objL3='13102871093C.0001')
g('house2','116','DT_MLTM_666','Y','2012','2014',objL1='ALL')
g('invest','301','DT_200Y130','Y','2023','2025',objL1='ALL')
g('city','110','DT_110001_A027','Y','2023','2024',objL1='ALL',objL2='ALL')
json.dump(out, sys.stdout, ensure_ascii=False)
# 2
