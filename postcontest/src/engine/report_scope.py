"""公司、分部、报告期的局部语境约束。只使用报表陈述之前的文字。"""
import re

PART = re.compile(
    r"分地区|分[品区]域|分子公司|分业务|分产品|分板块|分行业|分品类|分市场|分部|事业部|"
    r"产品|板块|业务|品牌|渠道|领域|子公司|孙公司|分公司|控股企业|参股|分项|主营|"
    r"海外|境外|国内市场|国际市场|市场分布|销售量|销量|产量|发货量|出货|单价|产销|"
    r"项目|运营板块|本部|占比|合营|联营|投产|并表后|贡献|每股|吨煤|单车|单位成本|"
    r"单独核算|剥离|除去|剔除|调整后|可比口径|模拟口径|还原后"
)
ALT_STANDARD = re.compile(r"国际(?:企业|财务报告|会计)|香港(?:会计|财务报告)|IFRS|非公认会计|美股准则|非GAAP|H股口径",re.I)
OTHERS = re.compile(r"(?:[一二三四五六七八九几多各两\d]+家|[两三几各]|上述|其中的|下属|该子|子|分|集团下属|控股|参股)公司$")
SCOPE_END = re.compile(r"(?:公司|集团|上市主体|本集团|合并报表|合并口径|合计|整体|报告期内|报告期|期间|累计|同期|季度|[1234]Q|Q[1234]|H[12]|上半年|前[三3]季|半年度|年度|年|月|中期|期内|全年|总计|单季|本期|当期|其中|此外|最终|财报|季报|中报|年报|[,:;。!?•▪➢◼])$",re.I)
VERB=re.compile(r"(?:实现|录得|完成|达成|贡献|实现了|共计|合计|累计|仅实现|共实现|约为|总计)$")
MULTIPLE=re.compile(r"(?:20\d{2}|\d\d)年?[、与和/~-](?:20)?\d\d年?(?:第?[一三]季度|[13]Q|Q[13]|H1|上半年|前三季度)?(?:公司)?(?:实现)?$",re.I)
OTHER_YR=re.compile(r"(?:20\d\d)年(?:度)?[,，]")
ADJUSTED=re.compile(r"(?:扣除|剔除)(?:了)?非经常(?:性)?损益(?:影响)?后[,，]?(?:公司)?$")


def scope_risk(inp,c):
    """返回待核原因。遇到明确的其他会计准则、报告主体或多个期间时保留原值。"""
    t=inp['text'];pos=c['metric_start'];mark=c.get('mark') or {}
    after=t[pos+len(c['metric']):c['start']]
    prefix=t[max(0,pos-195):pos]
    window=re.split(r'[。!?❖➢◼■◆]|(?:事件|公告|要点)[:：]|业绩简评|(?:发布|披露)(?:了)?(?:20\d{2}|\d\d)?年?(?:半年度报告|[一三13]季报|第[一三]季度报告|中报|半年报|年报)[,:]',prefix)[-1]
    first=max(0,pos-len(window))
    start=mark.get("start",pos)
    before=t[max(first,start-36):start] if start>=first else ''
    clause=re.split('[,;。!?:]',window)[-1]
    own=inp.get('company') or ''
    if own:
        window=window.replace(own,'本公司')
        clause=clause.replace(own,'本公司')
        before=before.replace(own,'本公司')
    if re.search('(?:扣费|扣飞|扣菲|规母|贵母)(?:后)?$',clause):
        return '指标文字异常，暂缓数值判定'
    if ALT_STANDARD.search(before+window[-40:]):return '其他会计准则'
    if OTHERS.search(VERB.sub('',clause)):return '非单一报告主体'
    if '分别' in after and (MULTIPLE.search(window) or re.match(r'(?:亿元?|万元?|百万元|元)[、和与及/]',t[c['end']:])):
        return '多期间或多主体并列'
    if re.search('(?:单位(?:座公里|RPK)?|单车|吨|每[台股]|分部|投资收益|子公司|产品|板块|出口|区域|业务|本部|渠道)(?:实现)?$',clause):
        return '单项或子公司口径'
    if re.search(r"(?:[a-zA-Z0-9][)、]|[①-⑳])(?:在)?[\u4e00-\u9fff]{2,17}[:,](?:实现|录得|完成)?$",window) and not re.search('公司(?:整体)?(?:实现)?$',clause):
        return '列举业务或公司'
    if (ADJUSTED.search(before) or ADJUSTED.search(clause)) and c['field']=='N':
        return '非经常损益已单独扣除'
    if re.search(r"[^。?!,;: ]{1,18}方面[,，]|分项来看|分品种看|分业务|分产品|分板块|分部来看",window[-78:]):
        return '分项叙述'
    # 新的一段以报告期和“公司实现”起笔，不能继承页眉或上一段的限制。
    header=bool(mark and start>=first and re.match(r"[,，]?(?:公司|集团)(?:累计|年内)?(?:实现|录得|完成)?(?:营业收入|营收|收入|营业总收入|总营收|归母净利)",t[mark['end']:]))
    if header and (not re.search(r"(?:[司部块域]|业务|产品|渠道|口径|品类|其中|剔除.{0,10}后|影响|除外|联营|子公司|业务分项)[,:]?$",before)):
        window=t[start:pos]
        clause=re.split('[,;。!?:]',window)[-1]
    if PART.search(clause) and not re.search(r"报告期内(?:公司)?实现$",clause):
        return '局部主体或调整口径'
    span=window[-74:]
    if (PART.search(span) or re.search(r"材料.{0,6}放量|产销量|产销业务|同比增长至.*吨|万吨|万千瓦时|GW[,;]",span)) and (re.search('实现$|录得$|完成$|^$',clause) or c['field']=='P' or '亏损' in after):
        return '同句已限定范围'
    if re.search(r"国际市场|海外|板块|业务|境内|境外|净投资|产品|分部|领域|渠道|子公司|分公司|并表后|分品类|分地区|单项|子品牌",before[-12:]) and not header:
        return '日期前已限定范围'
    if VERB.search(clause):
        subj=VERB.sub('',clause)
        if subj and not SCOPE_END.search(subj) and not re.search(r"(?:[1-4][QH]\d\d|受益|带动|影响|表现|合并后|公司共|公司累计|公司年内|公司总计|最终|成功|继续|分别|实际|共)$",subj):
            return '陈述主体未能匹配公司'
    if re.search(r"[)①-⑳][\u4e00-\u9fff]{2,12}:$",window):return '分项标题'
    if (before and re.search(r"(?:[①-⑳]|\d[)])[一-龥]{2,20}[:，,]?$",before)
            and not re.search('业绩|整体|公告|点评|事件',before)):return '分项标题'
    if re.search(r"入表\)$",before) or re.search(r"合并范围|境外游|境内游|入境游|出境游|国内游",window[-100:]):return '业务分项'
    if mark and start<first and re.search(r'其中(?:公司)?(?:第?三季度|Q3)',t[max(start-9,0):first]) and not re.search('本季|单季|该季',window):
        return '上句含单季和累计，需重新确定期间'
    if mark and start>=first and OTHER_YR.search(t[mark['end']:pos]):return '中途切换年份'
    if mark and start>0 and re.search(r"[\u4e00-\u9fff]{2,10}$",before) and not header:
        pre=re.split('[,;:。]',before)[-1]
        if len(pre)<=10 and not SCOPE_END.search(pre) and not re.search(r"(?:来看|评级|进入|年内|报告|上文|对比|财务数据|披露|关注|发布|业绩|截至|截止|根据|公司于|事件|其中|点评|实现|具体|上年|看|结果|增长|情况|分析|业绩公告)$",pre):
            return '日期前存在其他主体'
    return ''


def discarded_duplicate(text,c):
    if c['kind']!='text' or c['category']!='冗余':return False
    a,b=c['start'],c['end']
    prior=text[max(0,a-10):a];tail=text[b:b+12]
    if c['token']=='公司公司' and (prior.endswith(('有限','股份','证券','研究')) or tail.startswith(('网址','地址','电话','简介','概况','代码','名称'))):
        return True
    if c['token']=='投资投资' and tail.startswith(('收益','回报','性房地产','者')):return True
    if c['token']=='市场市场' and tail.startswith(('规模','份额','占有率','空间')):return True
    return False
