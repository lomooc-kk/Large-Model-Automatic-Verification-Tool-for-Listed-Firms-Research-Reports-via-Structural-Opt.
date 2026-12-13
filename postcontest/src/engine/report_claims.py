"""从已有研报页的原文识别实绩声明。只接收原文和主体，不接触标签或答案。"""
from decimal import Decimal
import re

from core import sha

AMOUNTS = {
    "营业总收入": "A", "总营业收入": "A", "总营收": "A", "营业收入": "R", "营收": "R",
    "收入": "R", "利润总额": "P", "基本每股收益": "E",
    "经营活动产生的现金流量净额": "C", "经营性现金流净额": "C", "经营现金流净额": "C",
    "归属于上市公司股东的净利润": "N", "归属于母公司所有者净利润": "N",
    "归属于母公司股东的净利润": "N", "归属上市公司股东的净利润": "N",
    "归母净利润": "N", "归母利润": "N", "归母净利": "N", "归母净亏损": "N",
    "归属于上市公司股东的扣除非经常性损益的净利润": "D",
    "归属于上市公司股东的扣除非经常性损益后的净利润": "D",
    "归母扣非净利润": "D", "扣非归母净利润": "D", "扣非后归母净利润": "D",
    "扣非后净利润": "D", "扣非净利润": "D", "扣非净利": "D", "扣非归母净利": "D",
    "扣非归母": "D", "扣非后归母净利": "D"
}
NUM = r"[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
UNIT = r"(?:万亿元?|千万元?|百万元?|亿元?|千元|万元?|元/股|元)"
AMOUNT = re.compile(
    r"(?P<metric>"+"|".join(sorted(AMOUNTS,key=len,reverse=True))+r")"
    r"(?P<gap>(?:约为|为|达|合计|共计|共|分别为|约|录得|实现|达到|至|亏损|负|人民币|:|了){0,4})"
    r"(?P<n>"+NUM+r")(?P<u>"+UNIT+r")(?!美|港|新台|欧|越南|日元|美元|英镑|/股|/吨|/件|/台)"
)
NEGATIVE=("下降","降低","减少","下滑","下跌","回落","下行","降","减")
DIRECTION=r"(?:下滑|下降|减少|降低|降|下跌|回落|下行|减|增长|增加|上升|提升|上涨|提高|增)"
RATE = re.compile(
    r"^[、,;/(:]?(?P<label>较上年同期|较去年同期|同比(?:上年同期)?|yoy|同环比|同增|同降|同减|同(?=[+-])|(?=[+\-]))"
    r"(?P<misc>(?:增长率|增速|增幅|变动|变化|增减|大幅|小幅|分别|为|约|:|达到|实现){0,3})"
    r"(?P<direction>"+DIRECTION+r")?(?:为|至|达|约|了|:)?(?P<n>"+NUM+r")%", re.I
)
PARALLEL=re.compile(
    r"^[,;、(]?同比(?:分别|增速分别|增长分别)(?:为)?(?P<d1>"+DIRECTION+r")?"
    r"(?P<n1>"+NUM+r")%[、/,](?P<d2>"+DIRECTION+r")?(?P<n2>"+NUM+r")%"
)
CALENDAR=re.compile(
    r"(?<!\d)(?:(?P<y>20\d{2}|\d{2})年?(?:度)?[-./]?)?(?:单)?"
    r"(?P<p>前[三3]季度|前[三3]季|前9个月|1[-—~至]9月|1[-—~至]6月|Q1[-—~至]Q?[23]|1[-—~至]3Q|"
    r"第三季度报告|三季报|三季度报告|第一季度报告|一季报|上半年|半年度报告|半年度|半年报|中报|中期|"
    r"第?[一二三四]季度|[1234]Q|Q[1234]|H[12]|1H|年度报告|年报|全年)"
    r"(?P<post>(?:20)?2\d(?!\d))?|(?<!\d)(?P<fy>20\d{2}|\d{2})年(?:度)?(?=(?:公司|实现|全年|录得|收入|营收|归母净利|营业收入))",
    re.I
)
PERIOD_MAP={
    "一季报":"Q1","一季度":"Q1","第一季度":"Q1","第一季度报告":"Q1","1Q":"Q1",
    "二季度":"Q2","第二季度":"Q2","2Q":"Q2","3Q":"Q3","第三季度":"Q3","三季度":"Q3",
    "第四季度":"Q4","四季度":"Q4","4Q":"Q4","1H":"H1","中报":"H1","半年报":"H1","上半年":"H1",
    "半年度":"H1","半年度报告":"H1","中期":"H1","三季报":"YTD3","三季度报告":"YTD3",
    "第三季度报告":"YTD3","全年":"FY","年报":"FY","年度报告":"FY"
}
LOCAL = re.compile(r"子公司|分公司|子集团|事业部|分部|分地区|板块|境外|国内|海外|业务|某地区|产品|渠道|单体|本部|分市场|分行业|剔除|剥离|分品类|考虑到|经调整|若不|母公司单体|不含|还原后")
FORECAST = re.compile(r"预计|预期|预测|有望|估计|展望|业绩预告|预增|假设|快报|目标|指引|有可能|我们推算|我们测算")
TEXT_DUP = re.compile(
    r"(?P<w>[\u4e00-\u9fff]{4,17}?|同比增长|进一步|净利润|毛利率|报告期|实现|营收|收入|利润|增长|"
    r"公司|同比|环比|下降|减少|提升|提高|持续|技术|影响|推动|下滑|盈利|表现|投入|成本|销售|市场|产品|"
    r"主要|发布|保持|预计|季度|业绩|增速|万元|亿元|产能|带动|推进|分别|改善|我们|有望|受益|管理|研发|投资)"
    r"(?P=w)"
)
SIGNS=re.compile(r"(?<=\d)(?:%%+|%pcts?|%ppt?s?|pcts?%|%个百分点|%亿元|亿元%|%万元|万元%)",re.I)
EMPTY=re.compile(r"(?:实现|录得|达到)(?:营业收入|归母净利润|扣非归母净利润|营收)(?:约为|为|达)?(?P<slot>亿元|万元)(?=[,;。])")


def normalize_input(source):
    """规范标点和空格，返回到原文字符偏移的映射，原件不变。"""
    normalized=[]; positions=[]
    import unicodedata
    for i,ch in enumerate(source):
        if ch.isspace() or ch in "\ufeff\u200b":continue
        s=unicodedata.normalize("NFKC",ch).replace("−","-").replace("–","-")
        normalized.append(s)
        positions.extend([i]*len(s))
    return "".join(normalized),positions


def dates(text):
    for m in CALENDAR.finditer(text):
        if re.search(r"较|对比|相比|较之|相较|比",text[max(0,m.start()-1):m.start()]):continue
        original=(m["p"] or "全年").upper()
        period=PERIOD_MAP.get(original,original)
        if original.startswith("前") or "9月" in original or ("1" in original and "3" in original):
            period="YTD3"
        if "6月" in original or (original.startswith("Q1") and original.endswith('2')):period="H1"
        if original in ("Q3","3Q","第三季度","三季度") and re.match("财报|季报|报告|报",text[m.end():]):period="YTD3"
        if period=="Q3" and (re.search(r"截[至止](?:到)?$",text[max(0,m.start()-4):m.start()]) or
                             re.match(r"[,;]?(?:公司)?(?:年内|累计|年初至今)",text[m.end():])):
            period="YTD3"
        year=m["y"] or m["post"] or m['fy']
        if not year and period in ("Q1","H1","YTD3"):
            dated=re.search(r"(20\d\d)年(\d{1,2})月\d{1,2}日,?[^。;]{0,10}(?:发布|披露)(?:了)?$",text[max(0,m.start()-35):m.start()])
            if dated and 0<=int(dated[2])-{'Q1':4,'H1':7,'YTD3':10}[period]<=2:year=dated[1]
        yield dict(start=m.start(),end=m.end(),marker=m[0],period=period,year="20"+year[-2:] if year else "")


def binding(text,m,markers,identity,subsidiaries):
    """判断实绩、期间及主体。缺少年份且有明确季别时才继承上一期标题的年份。"""
    i=m.start()
    marks=[s for s in markers if 0<=i-s['end']<=215]
    current=marks[-1] if marks else None
    prefix=text[max(0,i-96):i]
    clause=re.split("[。!?,;]",prefix)[-1]
    boundary=max(text.rfind(x,0,i) for x in '。!?')+1
    period=None;scope='合并';why=''
    if current:
        year=current["year"] or next((s['year'] for s in reversed(marks) if s['year'] and '》' not in text[s['end']:i]),None)
        if not year and current['period'] in ('YTD3','H1'):
            expected={"YTD3":"Q3","H1":"Q2"}[current["period"]]
            next_quarter=next((v for v in markers if 0<v['start']-i<=115 and v['year'] and v['period']==expected),None)
            if next_quarter:year=next_quarter['year']
        if year:period=year+current['period']
        left=text[current['end']:i]
        if len(re.findall('[。!?]',left))>1:why="跨句缺少明确期间"
        if current['period']=='YTD3' and re.search(r'单季度|单季看',left):period=(year+'Q3' if year else None)
        if re.search(r"(?:\+|及|与|和|、)$",text[max(0,current['start']-1):current['start']]) and len(marks)>1 and re.search(r'合计|累计|一起|加总',left):
            why="多期间合计"
    else:left=clause
    sub=next((s for s in subsidiaries if clause.endswith((s+':',s+'实现',s,s+'录得'))),None)
    if sub:
        scope=sub
        if not period:
            years=[v for v in markers if v['year'] and 0<=i-v['end']<=350]
            if years and len({(v['year'],v['period']) for v in years})==1:
                period=years[-1]['year']+years[-1]['period']
    recent=text[max(boundary,current['end'] if current else i-52):i]
    if FORECAST.search(recent) or FORECAST.search(clause) or (current and re.search(r"预计|预测|有望",text[max(0,current['start']-5):current['start']])):
        why="预测或非定期报告实绩"
    if not sub and (LOCAL.search(clause) or re.search("分业务|分区域|分产品|分子公司|剔除|控股公司",recent)):
        why="分项或调整口径"
    if not sub and current:
        lead=text[max(boundary,current['start']-110):current['start']]
        if (re.search(r"剔除|若不考虑|不含|扣除上述|按可比口径|还原后",lead[-38:]) or
            re.search(r"(?:[1-9][).、]|分业务看,)[\u4e00-\u9fff]{2,18}:$",lead) or
            (lead.endswith("其中") and re.search("业务|板块|渠道|分部|品类|分产品|地区",lead))):
            why="上文已限定分部或调整口径"
    if not sub and re.search('业务|服务|保险|销售|出口|利息|材料|管理|分销|消费|半导体|变频器|配件|汽车|医药|手续费|国内|海外|合计|主营|其他|设备|贷款|单车|吨|航空|电商|单位|广告|交易|单票|单价|单颗|单箱|单位产品',clause[-7:]):
        why="局部业务"
    if not sub and m["metric"] in ("收入","营收") and clause and not re.search(
        r"(?:公司|集团|实现|录得|达到|合并|共计|完成|整体|累计|实现总|季度|单季|半年|年度|年|Q[1-4]|H1|H2|前[三3]季|[1-4]Q|月|中期|:|[1-4]\)|[1-4]Q\d\d)$",clause,re.I
    ):why="收入范围未明确"
    if re.search(r"(?:扣非|扣除|非经常性|扣非后|扣非的)$",clause) and AMOUNTS[m["metric"]]=='N':
        why="扣非指标被截断"
    if not period and not why:why="期间不足"
    return period,scope,current or {},why


def extract_claims(passage,subsidiaries=()):
    """只做抽取。并列同比按指标顺序绑定，环比不复用同比列。"""
    original=passage["text"]
    if sha(original)!=passage["text_sha256"]:raise ValueError("研报页内容已变化")
    text,pos=normalize_input(original)
    markers=list(dates(text))
    matches=list(AMOUNT.finditer(text))
    result=[];amounts=[]
    def emit(a,b,name,unit="",direction="",**fields):
        raw_start=pos[a];raw_end=pos[b-1]+1
        item=dict(start=raw_start,end=raw_end,token=original[raw_start:raw_end],kind=name,
                  unit=unit,direction=direction,**fields)
        result.append(item)
        return item
    for idx,m in enumerate(matches):
        period,scope,mark,hold=binding(text,m,markers,passage,subsidiaries)
        if mark:
            mark={**mark,'start':pos[mark['start']],'end':pos[mark['end']-1]+1}
        meta=dict(field=AMOUNTS[m['metric']],metric=m['metric'],metric_start=pos[m.start('metric')],
                  period=period,scope=scope,mark=mark,hold=hold)
        negative=bool(re.search("负|亏损",m['gap']+m['metric']))
        size=Decimal(m["n"].replace(',',''))
        claim=emit(*m.span('n'),'amount',m['u'],value=str(-abs(size) if negative else size),
                   unit_start=pos[m.start('u')],unit_end=pos[m.end('u')-1]+1,**meta)
        amounts.append(claim)
        # 两个明确期间与两个金额一一对应。遇到含混的“同环比”不能借用本逻辑。
        paired=re.match(r"/(?P<n>"+NUM+r")(?P<u>"+UNIT+r")(?=[,;。)])",text[m.end():])
        if paired:
            lead=text[max(0,m.start()-114):m.start()]
            years=re.search(r"(20\d\d)年(?:度)?/(20\d\d)年(一季度|第一季度|上半年|前三季度)[^。;]{0,105}$",lead)
            if years:
                when=years[2]+{"一季度":"Q1","第一季度":"Q1","上半年":"H1","前三季度":"YTD3"}[years[3]]
                claim['period']=years[1]+'FY'
                target={**meta,'period':when}
                a,b=paired.span('n')
                emit(m.end()+a,m.end()+b,'amount',paired['u'],value=paired['n'].replace(',',''),
                     unit_start=pos[m.end()+paired.start('u')],unit_end=pos[m.end()+paired.end('u')-1]+1,**target)
            else:claim['hold']="多项金额并列"
            continue
        def rate(owner,span,s,word):
            number=Decimal(s.replace(',',''))
            why=owner["hold"]
            if word in NEGATIVE:
                if s.startswith(("+","-")):why="变化方向与符号需复核"
                number=-abs(number)
            elif word in ("上升","增长","提升","增加","增") and number<0:why="变化方向与符号需复核"
            child={k:owner[k] for k in meta}
            child.update(hold=why,value=str(number),amount_start=owner['start'])
            item=emit(*span,"yoy","%",direction=word,**child)
            owner['growth']=item["value"]
            owner['growth_start']=item["start"]
        remaining=text[m.end():m.end()+75]
        pair=PARALLEL.match(remaining)
        if pair and idx:
            prev=matches[idx-1]
            if re.fullmatch(r"[,、;和及与](?:实现|录得)?",text[prev.end():m.start()]) and not amounts[-2].get('growth'):
                for j in [1,2]:
                    key='n'+str(j)
                    rate(amounts[-3+j],tuple(m.end()+t for t in pair.span(key)),pair[key],pair['d'+str(j)] or pair['d1'] or '')
            continue
        r=RATE.match(remaining)
        if r and not re.search("分别",r["misc"]) and not remaining[:r.end()].startswith(("环比","QoQ")):
            word=r['direction'] or ("下降" if r['label'] in ("同减","同降") else "")
            rate(claim,tuple(m.end()+t for t in r.span("n")),r["n"],word)
    for rx,kind in ((TEXT_DUP,"冗余"),(SIGNS,"符号"),(EMPTY,"缺失")):
        for m in rx.finditer(text):
            if kind=="冗余" and (text[max(0,m.start()-1):m.start()] in ("子","母","本","分","司","总") and m["w"]=="公司"):continue
            if kind=="冗余" and ("证券研究" in m[0] or re.match(r"股份|有限|202\d年|公司点评",text[m.end():])):continue
            emit(*(m.span("slot") if kind=="缺失" else m.span()),'text',field=None,category=kind,hold='')
    for m in re.finditer(r"(?:发布|披露)(?:20\d\d年?)?(年报|半年报|一季报|三季报)(?=[,。])",text):
        tail=text[m.end():m.end()+80]
        marker=re.match(r"[,。](?:公司)?(20\d{2})年?(前三季(?:度)?|上半年|第一季度|一季度)(?=公司|实现|营业|营收)",tail)
        if marker and m[1]=="年报" and marker[1]==passage['as_of'][:4] and int(passage['as_of'][5:7])>=7:
            emit(*m.span(1),'title',field=None,category="期间",period=marker[1]+("YTD3" if "前三" in marker[2] else "H1" if "半年" in marker[2] else "Q1"),hold='')
    return sorted(result,key=lambda c:c['start'])
