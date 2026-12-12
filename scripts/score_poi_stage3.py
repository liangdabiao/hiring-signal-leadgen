#!/usr/bin/env python3
"""POI 经销商线索打分（100 分制，六维）。

用法: python score_poi_stage3.py <工作目录>
输入: <wd>/stage2_poi.csv
输出: <wd>/bd_list.csv, <wd>/bd_list.json
"""
import csv
import json
import os
import re
import sys

# 五金/管件/阀门批发：是下沉渠道，不是净水暖通设备经销商
FRINGE = re.compile(r'五金|批发部|批发中心|管业|阀门|电料|锁具|油漆|涂料|灯具|装潢')
CORE = re.compile(r'净水|软水|纯水|水处理|暖通|中央空调|地暖|新风|壁挂炉|采暖')

W = {
    'cat_width': 25,   # 品类宽度：水/暖/家电 覆盖几类（越宽越像多品牌代理）
    'entity': 20,      # 主体资质：是否公司主体
    'service': 20,     # 服务能力：安装/工程/售后（重安装品类必须有）
    'multibrand': 20,  # 多品牌空间：无单一品牌绑定
    'contact': 10,     # 联系方式：有电话才可拨打（腾讯地图 tel 覆盖率 ~75%）
    'scale': 5,        # 门店数/评价
}


def score(row):
    cats = (row.get('品类(水/暖/家电)') or '').split('/')
    cats = [c for c in cats if c]
    d_cat = {3: W['cat_width'], 2: 18, 1: 10}.get(len(cats), 0)

    d_ent = 0
    if row.get('主体特征') == '是':
        d_ent += 15
        if any(k in row['主体'] for k in ('设备', '机电', '商贸', '实业', '科技')):
            d_ent += 5
    else:
        d_ent = 6

    d_svc = W['service'] if row.get('服务能力') == '是' else 5

    nb = int(row.get('品牌命中') and len([b for b in row['品牌命中'].split('/') if b]) or 0)
    d_brand = {0: W['multibrand'], 1: 10}.get(nb, 4)  # 名称挂 1 个品牌仍可能是多品牌代理

    d_tel = W['contact'] if row.get('电话') else 0

    stores = int(row.get('门店数') or 1)
    rev = row.get('评价数') or '0'
    try:
        rev = int(float(rev))
    except Exception:
        rev = 0
    d_scale = min(4, stores * 3) + (1 if rev > 10 else 0)

    total = d_cat + d_ent + d_svc + d_brand + d_tel + d_scale
    dims = {'品类宽度': d_cat, '主体资质': d_ent, '服务能力': d_svc,
            '多品牌空间': d_brand, '联系方式': d_tel, '门店规模': d_scale}
    n = row.get('主体') or ''
    tier = '核心（净水/暖通设备）'
    if FRINGE.search(n) and not CORE.search(n):
        tier = '外围（五金/管件批发）'
        total = min(total, 40)
        dims['品类宽度'] = 0
    dims['渠道层级'] = tier
    return total, dims


def band(total):
    if total >= 75:
        return 'A 优先联系'
    if total >= 60:
        return 'B 值得联系'
    if total >= 45:
        return 'C 观察'
    return 'D 暂缓'


def main():
    argv = sys.argv[1:]
    src_tag = 'amap'
    wd = '.'
    for a in argv:
        if a.startswith('--source='):
            src_tag = a.split('=', 1)[1].strip().lower()
        else:
            wd = a
    sfx = '' if src_tag == 'amap' else '_' + src_tag
    src = os.path.join(wd, 'stage2_poi%s.csv' % sfx)
    rows = list(csv.DictReader(open(src, encoding='utf-8-sig')))
    out = []
    for r in rows:
        total, dims = score(r)
        r2 = dict(r)
        r2.update(dims)
        r2['总分'] = total
        r2['分层'] = band(total)
        out.append(r2)
    out.sort(key=lambda x: -x['总分'])

    cols = ['主体', '门店名', '区', '电话', '地址', '品类(水/暖/家电)', '品牌命中', '门店数',
            '渠道层级', '品类宽度', '主体资质', '服务能力', '多品牌空间', '联系方式', '门店规模',
            '总分', '分层']
    with open(os.path.join(wd, 'bd_list%s.csv' % sfx), 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction='ignore')
        w.writeheader()
        for r in out:
            w.writerow(r)
    json.dump(out, open(os.path.join(wd, 'bd_list%s.json' % sfx), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=2)

    from collections import Counter
    c = Counter(r['分层'] for r in out)
    print('分层:', dict(c))
    for r in out[:12]:
        print(f"  {r['总分']:>3} {r['分层']:<8} {r['主体'][:20]:<22} {r['品类(水/暖/家电)']:<8} 店{r['门店数']} 电话{'有' if r['电话'] else '无'}")


if __name__ == '__main__':
    main()
