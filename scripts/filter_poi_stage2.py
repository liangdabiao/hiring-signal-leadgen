#!/usr/bin/env python3
"""POI 门店线索粗筛：从地图采集结果里挑出「可能代理多品牌」的经销商，剔掉品牌专卖/直营/维修点/卖场。

用法: python filter_poi_stage2.py <工作目录>
输入: <wd>/raw/amap_*.json   （每份为 {s:200, txt:"<接口JSON>"}）
输出: <wd>/stage2_poi.csv, <wd>/stage2_poi_dropped.csv, <wd>/poi_stats.json, <wd>/targets.tsv
"""
import csv
import glob
import json
import os
import re
import sys
from collections import defaultdict

# —— 品牌清单：用于识别「单一品牌专卖/直营」——
BRANDS = [
    '美的', 'Midea', '格力', 'Gree', '海尔', 'Haier', '史密斯', 'A.O.', 'AO史密斯',
    '沁园', '安吉尔', 'Angel', '3M', '霍尼韦尔', '怡口', 'ECOWATER', '开能', '立升',
    '滨特尔', 'PENTAIR', '蓝飘尔', '康丽根', '汉斯希尔', '日立', '大金', 'DAIKIN',
    '三菱', '松下', 'Panasonic', '林内', '能率', '万和', '华帝', '方太', '老板电器',
    '西门子', 'SIEMENS', '博世', 'BOSCH', '阿里斯顿', '威能', 'Vaillant', '菲斯曼',
    'Viessmann', '八喜', '丹佛斯', '曼瑞德', '滨赫', '水丽', '水美乐', '法兰尼',
    'AO', '小米', '米家', 'COLMO', '卡萨帝', '云米', '四季沐歌', '太阳雨', '前锋',
    '开利', 'Carrier', '约克', 'York', '特灵', 'Trane', '麦克维尔', '顿汉布什', '日立', '东芝',
    '伟星', '申花', '立昇', 'Litree', '咖乐', '公元', '联塑', '金牛',
]
# 单品牌业态：专卖/专营/旗舰/体验/直营/工厂店
EXCLUSIVE = re.compile(r'专卖|专营|旗舰|体验店|体验馆|体验基地|实景体验|直营|工厂店|品牌店|官方店|授权专卖')
# 连锁卖场 / 平台自营（不是经销商，是渠道对手）
MARKET = re.compile(r'苏宁|国美|京东|五星电器|永乐|大中电器|天猫|淘宝|拼多多|山姆|Costco|开市客|麦德龙|红星美凯龙|居然之家')
# 非目标业态
SERVICE = re.compile(r'维修|家政|保洁|疏通|安装队|售后点|快修|啄木鸟|物业|装修公司|装饰设计|保洁')
# 工程/施工类（做项目不做代理，按需可留）
ENGINEER = re.compile(r'工程公司|安装工程|机电安装|建筑工程|施工队')
# 经销/贸易主体特征
DEALER = re.compile(r'有限公司|商贸|贸易|机电|设备|电器|家电|舒适家|暖通|水处理|环保|科技|实业|商行|经营部|建材|五金')
# 品类
CAT_WATER = re.compile(r'净水|直饮水|软水|纯水|水处理|饮水|滤')
CAT_HVAC = re.compile(r'暖通|空调|地暖|采暖|新风|壁挂炉|锅炉|制冷|热泵')
CAT_APPLIANCE = re.compile(r'家电|电器|厨电|家居|建材|卫浴')

# 高德 newtype 前缀：0603xx 家电数码卖场，0604xx 家居建材
# 只要「购物 > 家电数码/家居建材」类门店 POI；17xx 是「公司企业/工厂」，不是门店
NEWTYPE_KEEP = ('0600', '0603', '0604', '0605', '0606')
# 制造/配件/工业：不是经销商
MFG = re.compile(r'汽车空调|配件|制造|加工|股份|压缩机|制冷设备厂|设备厂$|厂$|工业|材料科技|新材料|保温管|通风设备')
BRAND_ONLY = re.compile(r'^(格力|美的|海尔|大金|三菱|日立|松下|TCL|海信|奥克斯|方太|老板|史密斯|沁园|安吉尔|怡口|卡萨帝|COLMO)[^（(]*$')


# 腾讯地图 category 白名单：只有「购物-家电/家居建材」与「公司企业」是候选经销商
TMAP_KEEP_SHOP = ('购物:数码家电', '购物:家具家居建材', '购物:其它购物', '购物:五金店')


def load_tmap(wd):
    """腾讯地图 WebService 原始结果（raw/tmap_*.json 就是接口 JSON 本体）"""
    rows, seen = [], set()
    for f in sorted(glob.glob(os.path.join(wd, 'raw', 'tmap_*.json'))):
        try:
            j = json.load(open(f, encoding='utf-8'))
        except Exception:
            continue
        if j.get('status') not in (0, None):
            continue
        for p in (j.get('data') or []):
            key = p.get('id') or ((p.get('title') or '') + '|' + (p.get('address') or ''))
            if key in seen:
                continue
            seen.add(key)
            rows.append({
                'id': p.get('id', ''),
                'name': (p.get('title') or '').strip(),
                'addr': (p.get('address') or '').strip(),
                'tel': (p.get('tel') or '').strip(),
                'newtype': '',
                'typecode': '',
                'brand': '',
                'rate': '',
                'rev': '',
                'district': ((p.get('ad_info') or {}).get('district') or '').strip(),
                'kw': '',
                'src': 'tmap',
                'cat': p.get('category') or '',
            })
    return rows


def load_pois(wd):
    rows, seen = [], set()
    for f in sorted(glob.glob(os.path.join(wd, 'raw', 'amap_*.json'))):
        try:
            d = json.load(open(f, encoding='utf-8'))
            j = json.loads(d.get('txt') or '{}')
        except Exception:
            continue
        # 兼容早期直接存接口 JSON 的格式
        if 'poi_list' in (d.get('data') or {}):
            j = d
        for p in ((j.get('data') or {}).get('poi_list') or []):
            key = p.get('id') or (p.get('name', '') + '|' + p.get('address', ''))
            if key in seen:
                continue
            seen.add(key)
            rows.append({
                'id': p.get('id', ''),
                'name': (p.get('name') or '').strip(),
                'addr': (p.get('address') or '').strip(),
                'tel': (p.get('tel') or '').strip(),
                'newtype': p.get('newtype') or '',
                'typecode': p.get('typecode') or '',
                'brand': (p.get('display_brand') or '').strip(),
                'rate': p.get('rating') or '',
                'rev': p.get('review_total') or '',
                'district': (((p.get('ad_info') or {}).get('district')
                              or (re.search(r'上海市?(\S{2,4}?[区县])', p.get('address') or '') or ['', ''])[1]) or '').strip(),
                'kw': p.get('kw') or '',
                'src': 'amap',
                'cat': '',
            })
    return rows


def brand_hits(name):
    return [b for b in BRANDS if b.lower() in name.lower()]


def judge(r):
    """返回 (keep, reason, signals)"""
    n = r['name']
    reasons = []
    if not n:
        return False, '无名', {}
    if SERVICE.search(n):
        return False, '维修/家政/物业类', {}
    if MARKET.search(n):
        return False, '连锁卖场/平台自营', {}
    if EXCLUSIVE.search(n):
        return False, '品牌专卖/直营店', {}
    bh = brand_hits(n)
    # 名称里只有一个品牌且无经销特征 → 品牌店
    if len(bh) == 1 and not DEALER.search(n.replace(bh[0], '')):
        return False, '单一品牌门店', {}
    if len(bh) == 0 and not DEALER.search(n) and '店' in n:
        return False, '无主体信息的小门店', {}
    if bh and not DEALER.search(n):
        core_nb = n
        for b in bh:
            core_nb = core_nb.replace(b, '')
        core_nb = re.sub(r'[（(].*?[)）]|净水器?|软水机|纯水机|饮水机|净饮|热水器|壁挂炉|空调|地暖|新风|电器|设备|旗舰店|专卖店|专营店|店', '', core_nb).strip()
        if len(core_nb) < 2:
            return False, '纯品牌名门店(无主体)', {}
    if MFG.search(n):
        return False, '制造/配件/工业类', {}
    if ENGINEER.search(n):
        return False, '工程施工类（不做代理）', {}
    # 品牌直营判定要先去括号，否则「格力电器(黄兴路店)」会漏掉
    core = re.sub(r'[（(].*?[)）]', '', n).strip()
    if BRAND_ONLY.match(core):
        return False, '品牌直营（无经销主体名）', {}
    # 品牌子公司：名称含品牌 + 「有限公司」，且没有商贸/经销/建材特征
    if bh and '有限公司' in core and not re.search(r'商贸|贸易|经销|五金|建材|舒适家', core):
        return False, '品牌直营（品牌子公司）', {}
    # 业态判断：腾讯数据源用 category 白名单，高德用 newtype 前缀
    if r.get('src') == 'tmap':
        cat = r.get('cat') or ''
        top2 = ':'.join(cat.split(':')[:2])
        if top2 in TMAP_KEEP_SHOP:
            pass
        elif top2 == '公司企业:公司企业':
            # 公司型 POI：必须是经销主体，且不在工业/园区地址（那是工厂）
            industrial = re.search(r'工业区|工业园|厂房|园区|创业园|科技园|幢|仓库|生产基地', r['addr'] or '')
            if not DEALER.search(n) or industrial:
                return False, '公司非经销主体/工业地址', {}
        else:
            return False, '非门店业态(' + (cat or '空') + ')', {}
    # 门店型 POI（06xx）直接要；公司型（17xx）只有「商贸/设备/机电」主体且在商业地址才要
    elif not r['newtype'].startswith(NEWTYPE_KEEP):
        industrial = re.search(r'工业区|工业园|厂房|园区|创业园|科技园|幢|仓库', r['addr'] or '')
        if r['newtype'].startswith('17') and DEALER.search(n) and not industrial:
            pass
        else:
            return False, '非门店业态(公司/工厂/服务点)', {}
    if not DEALER.search(n) and '店' not in n:
        return False, '门店主体不明', {}

    sig = {
        'n_brand': len(bh),
        'brands': '/'.join(bh),
        'is_entity': bool(re.search(r'有限公司|商贸|贸易|实业|商行|经营部', n)),
        'water': bool(CAT_WATER.search(n) or CAT_WATER.search(r['kw'])),
        'hvac': bool(CAT_HVAC.search(n) or CAT_HVAC.search(r['kw'])),
        'appliance': bool(CAT_APPLIANCE.search(n)),
        'service': bool(re.search(r'工程|安装|售后|服务|技术|设计', n)),
        'has_tel': bool(r['tel']),
        'in_market': bool(re.search(r'建材|家居|五金|装饰|城|广场|市场', r['addr'])),
    }
    return True, '保留', sig


def main():
    argv = sys.argv[1:]
    src = 'amap'
    wd = '.'
    for a in argv:
        if a.startswith('--source='):
            src = a.split('=', 1)[1].strip().lower()
        else:
            wd = a
    if src == 'tmap':
        rows = load_tmap(wd)
    elif src == 'all':
        rows = load_pois(wd) + load_tmap(wd)
    else:
        rows = load_pois(wd)
    sfx = '' if src == 'amap' else '_' + src
    kept, dropped = [], []
    for r in rows:
        ok, why, sig = judge(r)
        if ok:
            r['signals'] = sig
            kept.append(r)
        else:
            r['reason'] = why
            dropped.append(r)

    # 同主体聚合（名称去掉括号门店后缀）
    def subject(name):
        return re.sub(r'[（(].*?[)）]|店$|分店$', '', name).strip()

    groups = defaultdict(list)
    for r in kept:
        groups[subject(r['name'])].append(r)

    with open(os.path.join(wd, 'stage2_poi%s.csv'%sfx), 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f)
        w.writerow(['主体', '门店名', '区', '地址', '电话', '品类(水/暖/家电)', '品牌命中',
                    '主体特征', '服务能力', '门店数', '评价数', 'POI_ID'])
        for subj, items in sorted(groups.items(), key=lambda kv: -len(kv[1])):
            s = items[0]['signals']
            cats = '/'.join(k for k, v in (('水', s['water']), ('暖', s['hvac']), ('家电', s['appliance'])) if v)
            w.writerow([subj, items[0]['name'], items[0]['district'], items[0]['addr'],
                        items[0]['tel'], cats, s['brands'],
                        '是' if s['is_entity'] else '否', '是' if s['service'] else '否',
                        len(items), items[0]['rev'], items[0]['id']])

    with open(os.path.join(wd, 'stage2_poi%s_dropped.csv'%sfx), 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f)
        w.writerow(['门店名', '区', '地址', '淘汰原因', 'POI_ID'])
        for r in dropped:
            w.writerow([r['name'], r['district'], r['addr'], r['reason'], r['id']])

    with open(os.path.join(wd, 'targets%s.tsv'%sfx), 'w', encoding='utf-8') as f:
        for subj, items in sorted(groups.items(), key=lambda kv: -len(kv[1])):
            f.write('\t'.join([subj, items[0]['name'], items[0]['tel'], items[0]['addr'], items[0]['district']]) + '\n')

    stats = {'raw_poi': len(rows), 'kept_rows': len(kept), 'kept_subjects': len(groups), 'dropped': len(dropped)}
    json.dump(stats, open(os.path.join(wd, 'poi_stats%s.json'%sfx), 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    print(json.dumps(stats, ensure_ascii=False))
    from collections import Counter
    print('淘汰原因 TOP:', Counter(r['reason'] for r in dropped).most_common(8))


if __name__ == '__main__':
    main()
