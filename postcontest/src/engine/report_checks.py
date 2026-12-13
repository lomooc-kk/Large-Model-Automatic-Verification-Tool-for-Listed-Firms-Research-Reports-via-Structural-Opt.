"""核查当时已披露的事实，区分数值、期间、指标、单位和可复算的基期差异。"""
from collections import defaultdict
from decimal import Decimal as D, ROUND_DOWN
from core import YES,NO,WAIT,SCALE,fmt,sha
from engine.report_claims import extract_claims

FACTOR={**SCALE,'百万':10**6,'万':10**4,'千万':10**7,'千万元':10**7,'万亿':10**12}
RELATED={'N':('D','P'),'D':('N','P'),'P':('N','D'),'A':('R',),'R':('A',)}
CASH=['元','千元','万元','百万元','千万元','亿元','万亿元']


def decimals(v):
    return max(0,-D(v).as_tuple().exponent)


def shown(e,c,unit=None):
    unit=unit or c["unit"]
    return D(e['value'])*FACTOR[e['unit']]/FACTOR[unit]


def equal(e,c,unit=None):
    return D(fmt(shown(e,c,unit),decimals(c['value'])))==D(c['value'])


def native(value):
    s=value.strip('%').replace(',','')
    if s.startswith('('):s='-'+s[1:-1]
    try:return D(s)
    except ArithmeticError:return None


class Evidence:
    """宁缺毋滥。同公司、同范围、当时可见、已验真的原件才能参与决定。"""
    def __init__(self,inp,facts,verify):
        self.keys=defaultdict(list)
        self.log=defaultdict(int)
        self.accepted={}
        for f in facts:
            if f['ticker']!=inp['ticker'] or f['source'] not in inp['sources']:
                self.log['外部主体或来源']+=1
                continue
            if f['issued']>inp['as_of']:
                self.log['尚未披露']+=1
                continue
            if not verify(f):
                self.log['证据回查失败']+=1
                continue
            k=(f['scope'],f['period'],f['field'],f['kind'])
            self.keys[k].append(f)
            self.accepted[f["eid"]]=f
        self.subs=sorted({k[0] for k in self.keys if k[0]!='合并'},key=len,reverse=True)

    def lookup(self,c,field=None,period=None,kind=None):
        items=self.keys.get((c['scope'],period or c['period'],field or c['field'],kind or c['kind']),[])
        if not items:return None,"未取得同范围的当期原表"
        if len({D(f["value"])*FACTOR[f["unit"]] for f in items})>1:return None,'原始披露不一致'
        return max(items,key=lambda a:a['issued']),""

    def second_signal(self,c,e):
        if c['kind']!='amount' or c.get('growth') is None:return False
        rate,_=self.lookup(c,e['field'],e['period'],'yoy')
        return rate is not None and equal(rate,dict(value=c['growth'],unit='%'))

    def other_period(self,c,primary):
        if not c['period'] or c['kind']!='amount' or not D(c['value']):return []
        year,p=c['period'][:4],c['period'][4:]
        alternatives=[]
        for s,q,f,k in self.keys:
            if (s,f,k)!=(c['scope'],c['field'],c['kind']) or q==c['period']:continue
            if not (q[:4]==year and {q[4:],p}<={'Q1','Q2','Q3','H1','YTD3'} or
                    q[4:]==p and abs(int(q[:4])-int(year))==1):continue
            item,_=self.lookup(c,period=q)
            if item is None or not equal(item,c):continue
            if not primary and not self.second_signal(c,item):continue
            if not self.second_signal(c,item) and (decimals(c['value'])<2 or abs(D(c['value']))<1):continue
            alternatives.append(item)
        return alternatives

    def basis(self,c,e):
        if c['kind']!='yoy' or not e.get('unadjusted') or not e.get('prior'):return None
        amount,_=self.lookup(c,kind='amount')
        old,new=native(e['unadjusted']),native(e['prior'])
        if not amount or not old or not new or old==new or amount['source']!=e['source']:return None
        implied=(D(amount['value'])-old)/abs(old)*100
        recalculated=(D(amount['value'])-new)/abs(new)*100
        if abs(recalculated-D(e['value']))>D('.51')*D(1).scaleb(-decimals(e['value'])):return None
        if D(fmt(implied,decimals(c['value'])))==D(c['value']):return fmt(implied,4)
        return None

    def derived_quarter(self,c):
        """仅在两份未重述的同范围报表可用时，辅助证实二季度和三季度错位。"""
        if c['kind']!='amount' or not c['period'] or not c['period'].endswith("Q2") or c["field"]=="E":return None
        year=c['period'][:4]
        first,_=self.lookup(c,period=year+'Q1')
        half,_=self.lookup(c,period=year+'H1')
        if not first or not half or 'unadjusted' in first or 'unadjusted' in half:return None
        v=shown(half,c)-shown(first,c)
        step=D(1).scaleb(-decimals(c['value']))
        if abs(v-D(c['value']))<2*step:return None
        return dict(component_eids=[half['eid'],first["eid"]],derived=fmt(v,decimals(c['value'])))


def adjudicate(c,idx,*,special=True):
    def result(status,category,reason,fact=None,alternative=None,**kw):
        return dict(c,status=status,category=category,reason=reason,
                    eid=fact["eid"] if fact else None,alternative=alternative['eid'] if alternative else None,**kw)
    if c['hold']:return result(WAIT,'边界',c['hold'])
    if c['kind']=='text':
        return result(NO,c['category'],'原文存在相邻重复或缺项，核对版面后处理')
    if c['kind']=='title':
        keys=[e for e in idx.accepted.values() if e["period"]==c["period"] and e['kind']=='amount' and e['field']=='R']
        if len(keys)!=1:return result(WAIT,'复核','缺少对应披露')
        return result(NO,'期间','披露名称与紧随其后的报告期、公告标题不一致',keys[0])
    if (c['kind']=='amount' and c['field']=='E') and c['unit'] not in ('元','元/股'):
        return result(WAIT,'复核','每股收益单位需复核')
    e,why=idx.lookup(c)
    if e and equal(e,c):
        return result(YES,'正确','同主体同期间且按原文精度吻合',e)
    if e:
        value=shown(e,c)
        step=D(1).scaleb(-decimals(c['value']))
        original_step=D(1).scaleb(-decimals(e['value']))*FACTOR[e['unit']]/FACTOR[c['unit']]
        if abs(value-D(c['value']))<=(original_step+step)/2:
            return result(WAIT,'复核','两边的显示精度区间相交',e)
        if c['kind']=='amount' and value.quantize(step,rounding=ROUND_DOWN)==D(c['value']):
            return result(WAIT,'复核','可能截尾，需确认展示规则',e)
    if why=='原始披露不一致':return result(WAIT,'复核',why)
    if not special:
        return result(NO,'数值','原表不符',e) if e else result(WAIT,'复核',why)
    changed=idx.basis(c,e) if e else None
    if changed is not None:return result(WAIT,'基期','按调整前基数可复算为'+changed+'%，请确认比较基数',e)
    alternate=idx.other_period(c,e)
    if not e:
        if len(alternate)==1:
            parts=idx.derived_quarter(c)
            if parts:
                return result(NO,'期间','上半年减一季度与原值不符，另一季度的金额同比均吻合',None,alternate[0],**parts)
            return result(WAIT,'期间','本期缺证，另一期间的金额和增速同时吻合，先核对期间',None,alternate[0])
        return result(WAIT,'复核',why)
    angles=[]
    if c['kind']=='amount' and c['field']!='E' and D(c['value'])!=0:
        for u in CASH:
            if FACTOR[c['unit']]!=FACTOR[u] and equal(e,c,u):
                angles.append(('单位','数值在换算为'+u+'后吻合',None,u))
    if D(c['value'])!=0:
        for field in RELATED.get(c['field'],()):
            x,_=idx.lookup(c,field=field)
            if not x or not equal(x,c):continue
            if field in ('A','R') and c['metric'] in ("收入","营收"):
                return result(WAIT,'复核','简称可能表示营业总收入，先确认范围',e,x)
            if c['kind']=='amount' and not idx.second_signal(c,x) and (decimals(c['value'])<2 or abs(D(c['value']))<1):continue
            if c['kind']=='yoy' and decimals(c['value'])<1:continue
            angles.append(('口径','原文数值与'+x['metric']+'相符，需核对指标名',x,None))
    angles.extend(('期间','与'+x['period']+'的金额相符，核对单季、累计及年份',x,None) for x in alternate)
    if len(angles)>1:
        return result(NO,'待分型','原值不符，有多个候选解释',e)
    if angles:
        k,reason,other,unit=angles[0]
        return result(NO,k,reason,e,other,candidate_unit=unit)
    return result(NO,'数值','同主体同期间的披露数值不符',e)


def examine(inp,facts,verify,*,special=True):
    idx=Evidence(inp,facts,verify)
    statements=extract_claims(inp,idx.subs)
    decisions=[adjudicate(c,idx,special=special) for c in statements]
    by_start={v["start"]:v for v in decisions}
    for d in decisions:
        parent=by_start.get(d.get('amount_start'))
        if parent and parent['category'] in ('期间','口径','待分型') and d["status"]==NO:
            d.update(status=WAIT,category='关联',reason='金额的期间或指标尚未确定，关联增速暂缓')
        d.update(report_id=inp['report_id'],page=inp['page'],text_sha256=sha(inp['text']))
    return decisions
