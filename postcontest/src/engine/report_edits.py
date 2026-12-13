"""只有证据明确的数值与单位才产生候选。独立重新提取复核，通过也仅保留在副本。"""
from decimal import Decimal as D

from core import YES,NO,sha,fmt
from engine.report_checks import Evidence,decimals,shown,adjudicate,FACTOR
from engine.report_claims import extract_claims


def suggest(inp,decision,index):
    d=decision
    if d.get('report_id')!=inp['report_id'] or d.get('page')!=inp['page']:return None
    if d['status']!=NO or d['category'] not in ('数值','单位'):return None
    if d.get('text_sha256')!=sha(inp['text']):return None
    if inp['text'][d['start']:d['end']]!=d['token']:return None
    e,why=index.lookup(d)
    if not e or e["eid"]!=d.get("eid") or why:return None
    if d.get("alternative") or d.get("hold") or 'unadjusted' in e and d['kind']=='yoy':
        return None
    if d['kind']=='yoy':
        # 已经存在方向词、只报整数增速或跨正负时，不自动产生数字改写。
        if d['direction'] or decimals(d["value"])==0 or D(d['value'])*D(e['value'])<=0:return None
        if abs(shown(e,d)-D(d['value']))<=D('0.1'):return None
        parent={**d,'kind':'amount'}
        a,_=index.lookup(parent)
        if not a or a['source']!=e['source']:return None
    if d['category']=='单位':
        a,b=d['unit_start'],d['unit_end']
        new=d['candidate_unit']
        if not new or not index.second_signal(d,e):return None
    else:
        if d['kind']=='amount':
            if not index.second_signal(d,e) or D(e['value'])*D(d['value'])<=0:return None
            if abs(shown(e,d)-D(d['value']))<D(2).scaleb(-decimals(d['value'])):return None
        a,b=d['start'],d['end']
        new=fmt(shown(e,d),decimals(d['value']))
        if d['token'].startswith('+') and not new.startswith('-'):new='+'+new
    if not new or a<0 or b<=a or b>len(inp['text']) or inp['text'][a:b]==new:return None
    if d["kind"]=="amount":
        unit=new if d["category"]=="单位" else d['unit']
        if D(FACTOR[e['unit']]).scaleb(-decimals(e["value"]))>D(FACTOR[unit]).scaleb(-decimals(d["value"])):
            return None
    return dict(report_id=inp['report_id'],page=inp['page'],claim_start=d['start'],start=a,end=b,
                old=inp['text'][a:b],new=new,sha=sha(inp['text']),eid=e['eid'],type=d['category'])


def review(inp,d,proposal,idx):
    """仅返回已核过的局部差异，不覆盖用户文件。文本、证据或提议有变动一律作废。"""
    if not proposal or proposal!=suggest(inp,d,idx):return None
    p=proposal;a=p['start'];b=p['end'];raw=inp['text']
    preview=raw[:a]+p['new']+raw[b:]
    restored=preview[:a]+p['old']+preview[a+len(p['new']):]
    if restored!=raw or sha(restored)!=p['sha']:return None
    revised={**inp,'text':preview,'text_sha256':sha(preview)}
    claims=extract_claims(revised,idx.subs)
    current=[c for c in claims if c["start"]==d['start'] and all(c.get(k)==d.get(k) for k in ('period','kind','scope','field'))]
    if len(current)!=1:return None
    check=adjudicate(current[0],idx)
    if check['status']!=YES or check['eid']!=p['eid']:return None
    if d['kind']=='yoy':
        parents=[c for c in claims if c["kind"]=='amount' and c['start']==check['amount_start']]
        if len(parents)!=1 or adjudicate(parents[0],idx)['status']!=YES:return None
    return {**p,'preview_sha':sha(preview),'checked':True,'reversible':True,'review_only':True}
