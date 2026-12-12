#!/usr/bin/env python3
"""双源线索池合并：高德 bd_list.csv + 腾讯 bd_list_tmap.csv → total_bd_pool.csv

两个地图的 POI 库互不重合（实测重叠仅 10/115），单跑一个源会漏掉一半候选。
本脚本按「主体名归一」去重，同主体取更高分、并用腾讯电话补高德的空电话。

用法: python merge_pool.py <工作目录>
输入: <wd>/bd_list.csv（高德，--source=amap 产出）、<wd>/bd_list_tmap.csv
输出: <wd>/total_bd_pool.csv, <wd>/total_pool_stats.json
"""
import collections
import csv
import json
import os
import re
import sys

FIELDS = ['总分', '分层', '主体', '区', '品类', '电话', '层级', '来源', '地址']


def norm(s):
    """主体名归一：去括号后缀、去「上海」、去公司后缀、去标点"""
    s = re.sub(r'[（(].*?[)）]', '', s or '')
    s = re.sub(r'上海市?|上海', '', s)
    s = re.sub(r'有限公司|有限责任公司|分公司|公司|店$|分店$', '', s)
    return re.sub(r'[\s\-·.,，、]', '', s).strip()


def pack(r, src):
    return {
        '来源': src,
        '主体': r.get('主体', ''),
        '区': r.get('区', ''),
        '电话': (r.get('电话') or '').strip(),
        '品类': r.get('品类(水/暖/家电)') or r.get('品类', ''),
        '层级': r.get('渠道层级') or '核心（净水/暖通设备）',
        '总分': int(r.get('总分') or 0),
        '分层': r.get('分层', ''),
        '地址': r.get('地址', ''),
    }


def main():
    wd = sys.argv[1] if len(sys.argv) > 1 else '.'
    amap_f = os.path.join(wd, 'bd_list.csv')
    tmap_f = os.path.join(wd, 'bd_list_tmap.csv')
    if not os.path.exists(amap_f) and not os.path.exists(tmap_f):
        print('ERROR: bd_list.csv 与 bd_list_tmap.csv 都不存在，先跑 score_poi_stage3.py', file=sys.stderr)
        raise SystemExit(3)

    pool, dup = {}, 0
    for path, src in ((amap_f, '高德'), (tmap_f, '腾讯')):
        if not os.path.exists(path):
            continue
        for r in csv.DictReader(open(path, encoding='utf-8-sig')):
            k = norm(r.get('主体', ''))
            if not k:
                continue
            cur = pool.get(k)
            if cur is None:
                pool[k] = pack(r, src)
                continue
            dup += 1
            new = pack(r, src)
            # 换源时电话优先取腾讯（高德 tel 恒空）
            if not cur['电话'] and new['电话']:
                cur['电话'] = new['电话']
                cur['来源'] = cur['来源'] + '+腾讯' if '腾讯' not in cur['来源'] else cur['来源']
            if new['总分'] > cur['总分']:
                cur['总分'], cur['分层'] = new['总分'], new['分层']
                if not cur['电话'] and new['电话']:
                    cur['电话'] = new['电话']
            if new['品类'] and not cur['品类']:
                cur['品类'] = new['品类']
            if new['层级'].startswith('核心'):
                cur['层级'] = new['层级']

    vals = sorted(pool.values(), key=lambda v: -v['总分'])
    with open(os.path.join(wd, 'total_bd_pool.csv'), 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(vals)

    # 供 build_poi_dashboard.py --source=total 直接消费
    dash = []
    for v in vals:
        d = dict(v)
        d['门店名'] = ''
        d['门店数'] = 1
        d['品类(水/暖/家电)'] = v['品类']
        d['渠道层级'] = v['层级']
        dash.append(d)
    json.dump(dash, open(os.path.join(wd, 'bd_list_total.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=2)

    raw_sum, kept_sum, drop_sum = 0, 0, 0
    for st in ('poi_stats.json', 'poi_stats_tmap.json'):
        p = os.path.join(wd, st)
        if os.path.exists(p):
            s = json.load(open(p, encoding='utf-8'))
            raw_sum += s.get('raw_poi', 0)
            kept_sum += s.get('kept_rows', 0)
            drop_sum += s.get('dropped', 0)
    json.dump({'raw_poi': raw_sum, 'kept_rows': kept_sum, 'kept_subjects': len(vals),
               'dropped': drop_sum, 'merged_overlap': dup,
               'with_tel': sum(1 for v in vals if v['电话'])},
              open(os.path.join(wd, 'poi_stats_total.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=2)

    stats = {
        'total': len(vals),
        'with_tel': sum(1 for v in vals if v['电话']),
        'tel_rate': round(100.0 * sum(1 for v in vals if v['电话']) / max(1, len(vals)), 1),
        'overlap': dup,
        'bands': dict(collections.Counter(v['分层'] for v in vals)),
        'tier_core': sum(1 for v in vals if v['层级'].startswith('核心')),
        'category': dict(collections.Counter(v['品类'] or '空' for v in vals)),
    }
    json.dump(stats, open(os.path.join(wd, 'total_pool_stats.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=2)
    print(json.dumps(stats, ensure_ascii=False))
    for v in vals[:10]:
        print(f"  {v['总分']:>3} {v['分层'][:1]} {v['主体'][:26]:<28}{v['区'][:4]:<5}{v['电话'][:18]:<20}{v['来源']}")


if __name__ == '__main__':
    main()
