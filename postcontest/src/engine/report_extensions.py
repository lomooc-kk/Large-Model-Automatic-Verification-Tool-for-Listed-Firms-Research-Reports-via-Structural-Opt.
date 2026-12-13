"""在首轮冻结版外独立运行的补充核查。输入仅含页面和证据，不读取题号或标签。"""
import re
from decimal import Decimal as D

from core import YES,NO,WAIT,sha,fmt
from engine.report_checks import Evidence,adjudicate,equal,shown,decimals,native,FACTOR
from engine.report_claims import AMOUNT,AMOUNTS,NUM,NEGATIVE,FORECAST,dates,extract_claims
from engine.report_edits import review,suggest
from engine.report_scope import scope_risk,discarded_duplicate


DIRECT = re.compile(r"(?:^|(?:公司|集团|年度|半年|季度|年|[1-4]Q\d\d|Q[1-4]|H1|Q1-3|[1-4]Q|[,。;:]))(?:实现|录得|完成|累计|为|共)?$")
ALL = re.compile(r"(?:归母、扣非归母净利润|(?:营业收入|营收)/归母净利润(?:/扣非归母净利润)?)")
MISS_RATE = re.compile(r"(?P<label>同比|环比|yoy|qoq)(?:增长|增加|上升|下滑|下降|减少|降低|变动|为|约|大幅)?(?P<n>[+-]?\d+\.\d{1,4})(?=[,;。)])",re.I)
MISS_AMOUNT = re.compile(r"(?:营业总收入|营业收入|总营收|营收|归母净利润|扣非归母净利润|扣非净利润|归母净利|实现收入)(?:为|约|达)?(?P<n>[+-]?\d+\.\d{1,4})(?=[(,](?:同环比|同比|环比|yoy|qoq))",re.I)
WEIRD_TERM=re.compile(r"(?:扣费|扣飞|扣菲)(?=(?:后)?(?:归母)?净利)|(?:规母|贵母)(?=净利)")
BROKEN_DATE=re.compile(r"(?<!\d)(?P<year>(?:20\d{3}|2202\d|20\d))(?=(?:年第?[一二三四]季度|年前三季度|前三季度|Q[1-4]|H[12])(?!\d))")
MORE_DUP=re.compile(r"(?P<w>分别|投入|预计|资产|营收|国内|研发|投入|经营|推进|订单|业务|主要|产品|稳步|明显|提高|带动|提升|保持|季度|增速)(?P=w)|(?<=[亿万千])元元")
MEASURE = re.compile(r"收入|营收|成本|同比|环比|净利|净额|费用|率|YoY",re.I)
FWD = re.compile("预计|预测|预告|目标|有望|预期|暂估|预估|指引")
SEGMENT = re.compile("上游|下游|业务|分部|产品|子公司|营销|渠道|地区|主营|剔除|扣除影响|考虑到|调整后|还原后|除去|终端|销售|占比|本部|控股子|单车|每股|吨煤|吨净利")
NO_CONTEXT = "金额缺失或依据不足"


def clear_period(text,pos):
    """识别补充季度写法，不从证据值反推报告期。"""
    prefix=text[max(0,pos-164):pos]
    terms=list(dates(prefix))
    fragments=list(re.finditer(r"(?<!\d)((?:20)?\d\d)年?(?:前(?:三个|3个)季度|([13])季报|第?([13])季度|半年报|中报|前[三3]季|1[-~—]3Q)",prefix))
    candidates=[(m['start'],m['year']+m['period']) for m in terms if m['year']]
    for m in fragments:
        p="H1" if "半年" in m[0] or '中报' in m[0] else "Q1" if m[2]=='1' or m[3]=='1' else "Q3" if m[3]=='3' else "YTD3"
        candidates.append((m.start(),"20"+m[1][-2:]+p))
    m=re.search(r"(?<!\d)((?:20)?\d\d)年?\d{1,2}月\d{1,2}日[,。]?[^。]{0,15}发布(?:了)?(?:本年)?第?([一1三3])季",prefix)
    if m:
        candidates.append((m.start(),"20"+m[1][-2:]+("Q1" if m[2] in '1一' else "YTD3")))
    if not candidates:return None
    a,p=max(candidates,key=lambda v:v[0])
    if '》' in prefix[a:] or prefix[a:].count('。')>1:return None
    return p


def gate(inp,claim):
    c=claim.copy()
    if c["kind"] not in ("amount","yoy"):return c
    t=inp['text']
    pos=c['metric_start']
    mark=c.get('mark') or {}
    prefix=t[max(pos-150,0):pos]
    if not c["period"] or (mark and not mark.get('year')):
        v=clear_period(t,pos)
        if v and (not c["period"] or (not mark.get('year') and c["period"][:4]!=v[:4] and "》" in prefix)):
            c['period']=v
    if c['hold'] in ('多期间合计','多项金额并列','变化方向与符号需复核','扣非指标被截断'):return c
    if c['scope']!='合并':return c
    if mark and c['period']:
        # 分隔符被清除后，“2024-08-31上半年”可能把日号错认成年份。
        if int(c['period'][:4])>int(inp['as_of'][:4]) and not mark.get('year'):
            evidenced=next((v for v in dates(t[pos:pos+132]) if v['year'] and v['period']=={'H1':'Q2','YTD3':'Q3'}.get(mark['period'])),None)
            if evidenced and int(evidenced['year'])<=int(inp['as_of'][:4]):
                c['period']=evidenced['year']+mark['period']
            else:
                c['hold']='年份无法从页眉继承';return c
        if mark['period']=='Q3' and t[max(0,mark['start']-1):mark['start']]=='前':
            c['period']=c['period'][:4]+'YTD3'
        if re.search(r'(?:20\d{3}|2202\d|20\d)(?:年)?前?$',t[max(0,mark['start']-6):mark['start']]):
            c['hold']='期间的年号异常';return c
    block=scope_risk(inp,c)
    if block:
        c['hold']=block
        return c
    if re.search(r"单位(?:座公里|RPK)?$|单车$|吨$|每[台股]$|分部$|(?:分公司|子公司)(?:实现)?$",prefix):
        c['hold']='单项或子公司口径'
        return c
    a=mark.get("start")
    if a is not None and pos>=a:
        local=t[a:pos]
        left=t[max(0,a-26):a]
        if re.search(r"剔除.{0,14}(?:后|影响|因素|补贴)[,，]?(?:公司)?$",left):
            c['hold']='局部或剔除口径';return c
        if re.search(r"(?:[1-9][)．.、])[\u4e00-\u9fff]{2,17}:$",left):
            c['hold']='业务分项';return c
        if re.search(r"(?:预计|预测|有望|预估|指引|目标|预告)(?:公司)?$",left):
            c['hold']='非实绩';return c
        if mark['period']=='Q3' and re.search(r"截至|截止|累计|年内",left[-4:]+local[:10]) and c["period"]:
            c['period']=c['period'][:4]+'YTD3'
    else:
        local=re.split('[。;]',prefix)[-1]
    if (c['hold'] and c['period'] and DIRECT.search(local) and not FWD.search(local)
            and not SEGMENT.search(local) and len(local)<155
            and not re.search('上文已限定分部',c['hold']) and c['hold']!='收入范围未明确'):
        c['hold']=''
    if c['hold']=='上文已限定分部或调整口径' and re.search(r"(?:事件|业绩|公司公告):.{0,18}(?:Q[1-4]|H1),?",prefix,re.I) and not SEGMENT.search(local):
        c['hold']=''
    if c['hold']=='上文已限定分部或调整口径' and mark and re.match(r"(?:\d{2,4}年?)?(?:上半年|前三季度|H1|Q1)(?:公司)(?:实现)?",local) and not re.search("其中$|剔除.{0,8}(影响|因素|后),?$",left):
        c['hold']=''
    if c['hold']=='期间不足' and c['period'] and not SEGMENT.search(local) and not FWD.search(local):c['hold']=''
    if c['kind']=='yoy' and re.search(r"同比[+-]?\d+(?:\.\d+)?亿元",t[c['start']-2:c['end']+3]):c['hold']='增减额不是增幅'
    return c


def local_checks(inp):
    text=inp['text']
    guarded=set(inp.get('converted_enumeration',()))
    for regex,cat,group,reason in [
            (MORE_DUP,'冗余',0,'相邻文字重复'),
            (MISS_RATE,'缺失','n','同比或环比数字后未注明百分比单位'),
            (MISS_AMOUNT,'缺失','n','金额紧接增长率，货币单位缺失'),
            (WEIRD_TERM,'术语',0,'指标名称与归母、扣非的规范写法不一致'),
            (BROKEN_DATE,'年份书写','year','年份位数异常，需看原版与报告期')]:
        for m in regex.finditer(text):
            a,b=m.span(group)
            if a in guarded:continue
            if cat=='冗余':
                if m[0]=='资产资产' and text[max(0,a-4):a].endswith('固定'):continue
                if m[0]=='分别分别' and not re.search("为|[:+-]|\\d",text[b:b+5]):continue
            if cat=='缺失':
                if re.search(r"EPS|PE|估值|倍数|市盈率|每股|为期|百分点|单位[:：]|按每",text[max(0,m.start()-16):m.start()],re.I):continue
                if regex==MISS_RATE and not (re.search("[+-]",m[group]) or len(m[0])-len(m[group])>=4):continue
            if cat=='年份书写' and a and text[a-1] in '/.#-':continue
            yield dict(start=a,end=b,token=text[a:b],kind='text',field=None,hold='',category=cat,
                       status=NO,eid=None,alternative=None,reason=reason)


def more_formats(inp):
    """括号内的实绩和明确标注人民币的英文营收，不将净利默认为归母净利。"""
    regex=re.compile(r'(?:营业收入|营业总收入|总营收|营收|归母净利润|扣非归母净利润|扣非净利润)\((?=[+-]?\d[\d,]*(?:\.\d+)?(?:亿|万)元)')
    t=inp['text']
    if regex.search(t):
        alt=regex.sub(lambda m:m[0][:-1]+':',t)
        for claim in extract_claims(dict(inp,text=alt,text_sha256=sha(alt))):
            if claim['kind'] in ('amount','yoy'):
                at=claim['metric_start']+len(claim['metric'])
                if t[at:at+1]=='(':yield gate(inp,dict(claim,no_edit=True))
    rx=re.compile(r'(?P<p>[13]Q|1H)(?P<y>\d\d)(?:earnings|results)[.:](?:Thecompany.s)?Revenue(?:declined|fell|rose|increased|grew)?(?:by)?(?:[+-]?\d+(?:\.\d+)?%YoY)?(?:to|was|reached|of)?RMB(?P<n>\d+(?:\.\d+)?)(?P<u>bn|mn)',re.I)
    for m in rx.finditer(t):
        if re.search(r'projected|forecast|expect(?:ed)?',t[max(0,m.start()-25):m.start()],re.I):continue
        a,b=m.span('n')
        per={'1Q':'Q1','3Q':'Q3','1H':'H1'}[m['p'].upper()]
        yield dict(start=a,end=b,token=m['n'],kind='amount',field='R',hold='',unit=m['u'].lower(),
                   direction='',value=m['n'],metric='Revenue',metric_start=m.start(),period='20'+m['y']+per,
                   scope='合并',mark={},no_edit=True)


def parallel_amounts(inp):
    t=inp["text"]
    sections=[
        (re.compile(r"(?:营收|营业收入)/归母净利润(?:/扣非归母净利润)?(?:分别为|为)?("+NUM+r")/("+NUM+r")(?:/("+NUM+r"))?(亿元|万元)"),("R","N","D")),
        (re.compile(r"归母、扣非归母净利润分别为("+NUM+r")(亿元|万元)(?:\([^)]{1,24}\))?、("+NUM+r")(?:亿元|万元)"),("N","D"))
    ]
    for rx,fs in sections:
        for m in rx.finditer(t):
            period=clear_period(t,m.start())
            prefix=t[max(0,m.start()-25):m.start()]
            if not period or FWD.search(prefix) or SEGMENT.search(prefix):continue
            last=m.lastindex
            indices=[1,3] if len(fs)==2 else [1,2,3]
            for j,field in zip(indices,fs):
                if m[j] is None:continue
                a,b=m.span(j)
                claim=dict(start=a,end=b,token=m[j],kind='amount',field=field,hold='',unit=m[2] if len(fs)==2 else m[4],
                           direction='',value=m[j].replace(',',''),metric='并列指标',metric_start=m.start(),
                           period=period,scope='合并',mark={},no_edit=True)
                yield gate(inp,claim)


def check(c,idx):
    if c.get('unit') in ('bn','mn'):
        e,why=idx.lookup(c)
        d=dict(c,status=WAIT,category='复核',reason=why,eid=e['eid'] if e else None,alternative=None)
        if not e:return d
        expected=D(e['value'])*FACTOR[e['unit']]/(10**9 if c['unit']=='bn' else 10**6)
        if D(fmt(expected,decimals(c['value'])))==D(c['value']):
            return dict(d,status=YES,category='正确',reason='人民币英文单位换算及精度吻合')
        return dict(d,reason='英文报表需先复核单位及合并范围')
    d=adjudicate(c,idx)
    if c['kind'] not in ('amount','yoy') or c['hold']:return d
    e,_=idx.lookup(c)
    if not e:
        if c['field']=='A' and c['kind']=='amount':
            alt,_=idx.lookup(c,field='R')
            if alt and equal(alt,c) and c['metric'] in ('总营收','总营业收入'):
                return dict(d,status=WAIT,category='复核',reason='总收入简称与营业收入金额吻合，但未取得总额行',alternative=alt['eid'])
        return d
    if d['status']==YES:return d
    if c['kind']=='amount' and e.get('prior') and native(e['prior']) is not None:
        old={**e,'value':str(native(e['prior']))}
        if equal(old,c) and idx.second_signal(c,e) and abs(D(c["value"]))>D('0.05') and decimals(c["value"])>=2:
            return dict(d,status=NO,category='期间',reason='金额对应上年同期，而同句增幅对应本期，需核对取数列')
    if c['kind']=='yoy' and e.get('prior') and native(e['prior']) is not None and native(e['prior'])<0:
        if D(c['value'])==-D(e['value']):
            return dict(d,status=WAIT,category='复核',reason='上年为负，带符号基数和绝对值基数方向相反')
    if c["kind"]=='yoy' and d['status']==NO and d['category']=='数值' and decimals(c['value'])>=1:
        for alternate in (('R','A') if c['field'] in ('D','N','P') else ('N','D')):
            alt,_=idx.lookup(c,field=alternate)
            a,_=idx.lookup(c,kind='amount')
            if alt and a and equal(alt,c) and abs(D(alt['value'])-D(e['value']))>D(1):
                return dict(d,category="口径",reason="增幅与同表"+alt["metric"]+"的同比相符",alternative=alt['eid'])
    if d['category']=='单位' and d.get('candidate_unit')=='千万元':
        return dict(d,category='数值',reason='约十倍差异，也可能是小数点错位，勿自动换单位',no_edit=True)
    if d['category']=='口径' and c['metric'] in ('收入','营收') and c['field']=='R':
        return dict(d,status=WAIT,category='复核',reason="营收简称可能指总收入")
    return d


def verify_page(inp,facts,verify):
    """返回最终结论和只读建议。OCR 或并列数字禁止自动产出替换副本。"""
    idx=Evidence(inp,facts,verify)
    raw=list(extract_claims(inp,idx.subs))
    entries={(x['start'],x['end']):gate(inp,x) for x in raw if not discarded_duplicate(inp['text'],x)}
    for x in more_formats(inp):entries[(x['start'],x['end'])]=x
    for x in parallel_amounts(inp):
        pos=(x["start"],x['end'])
        owner=entries.get(pos)
        if owner and owner.get('field')!=x['field']:
            for y in entries.values():
                if y.get('amount_start')==x['start']:
                    y.update(field=x['field'],period=x['period'],metric=x['metric'],no_edit=True,hold=x['hold'])
        entries[pos]=x
    active={k:check(v,idx) for k,v in entries.items()}
    for text_check in local_checks(inp):
        key=(text_check['start'],text_check['end'])
        if key not in active:active[key]=text_check
    by_start={d["start"]:d for d in active.values()}
    for d in active.values():
        linked=by_start.get(d.get("amount_start"))
        if linked and linked['category'] in ('口径','期间','待分型','边界','复核') and d['status']==NO:
            d.update(status=WAIT,category='关联',reason='金额口径未确定，先不判定关联增幅')
        d.update(report_id=inp['report_id'],page=inp['page'],text_sha256=sha(inp['text']),preview=None)
        if d.get('no_edit') or inp.get('ocr') or d['status']!=NO or d['category'] not in ('单位','数值'):continue
        if d['field'] in ('R','A') and d['metric'] in ('收入','营收') and not idx.lookup(d,field='A')[0]:
            continue
        hint=suggest(inp,d,idx)
        if hint:d['preview']=review(inp,d,hint,idx)
    return sorted(active.values(),key=lambda d:d['start'])
