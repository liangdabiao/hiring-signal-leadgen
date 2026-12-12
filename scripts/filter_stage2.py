#!/usr/bin/env python3
"""规则粗筛: <workdir>/raw/kw_*.json -> 企业池 + 深读目标清单

用法: python filter_stage2.py <workdir>

产物:
  stage2_firms.csv      企业池（人工看）
  stage2_firms.json     企业池（下一步用）
  stage2_dropped.csv    淘汰明细 + 原因（复盘用）
  targets.tsv           深读目标清单，供浏览器逐家抓 JD
  run_stats.json        漏斗数字，供看板用
"""
import json
import csv
import glob
import re
import sys
import os

DEFAULTS = {
    'drop_company': r'人力资源|劳务|人才服务|人才集团|中介|派遣|外包服务|猎头|商务咨询|咨询顾问',
    'drop_title': r'门店|导购|店长|店员|专卖|置业顾问|房产经纪|房产销售|房源|催收|保险代理|招生|地推|驻店|司机|配送|中介',
    'require_dev': r'销售|客户|大客户|BD|商务|拓展|渠道|业务|开发|KA|客户经理',
    'tech_only': r'工程师|程序|算法|运维|架构师|设计师|全栈|测试|实施顾问',
    'non_dev': r'无需开发|不需开发|无需拓展|公司提供客户',
}
REASON = {
    'drop_company': '中介/代招或人力外包',
    'drop_title': '门店/非B2B岗位',
    'require_dev': '岗位不涉及开发客户',
    'tech_only': '技术岗误入',
    'non_dev': '非自主开发客户',
}


def main():
    wd = sys.argv[1] if len(sys.argv) > 1 else '.'
    cfg_path = os.path.join(wd, 'config.json')
    cfg = json.load(open(cfg_path, encoding='utf-8')) if os.path.exists(cfg_path) else {}
    flt = cfg.get('filters', {}) or {}
    pat = {k: re.compile(flt.get(k) or v, re.I) for k, v in DEFAULTS.items()}

    files = sorted(glob.glob(os.path.join(wd, 'raw', 'kw_*.json')))
    if not files:
        print(f'未找到 {wd}/raw/kw_*.json，请先跑 collect_boss.sh')
        sys.exit(1)

    rows = []
    for f in files:
        try:
            d = json.load(open(f, encoding='utf-8'))
        except Exception:
            print(f'跳过损坏文件 {f}')
            continue
        for it in d.get('items', []):
            v = it.get('values', {})
            rows.append({
                'title': (v.get('title') or '').strip().replace('\n', ' '),
                'company': (v.get('company') or '').strip(),
                'area': (v.get('area') or '').strip(),
                'tags': (v.get('tags') or '').strip().replace('\n', ' '),
                'url': (v.get('url') or '').strip(),
            })

    raw_n = len(rows)

    # 去重：同名岗位 + 同公司
    seen, jobs = set(), []
    for r in rows:
        if not r['company'] or not r['title']:
            continue
        k = (r['title'], r['company'])
        if k in seen:
            continue
        seen.add(k)
        jobs.append(r)

    kept, dropped = [], []
    for j in jobs:
        why = []
        if pat['drop_company'].search(j['company']):
            why.append(REASON['drop_company'])
        if pat['drop_title'].search(j['title']):
            why.append(REASON['drop_title'])
        if not pat['require_dev'].search(j['title']):
            why.append(REASON['require_dev'])
        if pat['tech_only'].search(j['title']) and not re.search(r'销售|客户|商务|拓展', j['title']):
            why.append(REASON['tech_only'])
        if pat['non_dev'].search(j['title']) or '外包' in j['title']:
            why.append(REASON['non_dev'])
        if why:
            j['reason'] = '+'.join(dict.fromkeys(why))
            dropped.append(j)
        else:
            kept.append(j)

    firms = {}
    for j in kept:
        c = j['company']
        f = firms.setdefault(c, {'company': c, 'jobs': [], 'area': j['area']})
        f['jobs'].append({'title': j['title'], 'url': j['url'], 'tags': j['tags']})
        if not f['area']:
            f['area'] = j['area']

    print(f'原始岗位 {raw_n} → 去重 {len(jobs)} → 粗筛保留 {len(kept)} → 企业 {len(firms)}；淘汰 {len(dropped)}')

    def p(name):
        return os.path.join(wd, name)

    with open(p('stage2_firms.csv'), 'w', newline='', encoding='utf-8-sig') as fh:
        w = csv.writer(fh)
        w.writerow(['企业', '地区', '在招获客岗数', '岗位列表', 'JD链接'])
        for f in sorted(firms.values(), key=lambda x: -len(x['jobs'])):
            w.writerow([f['company'], f['area'], len(f['jobs']),
                        ' / '.join(x['title'] for x in f['jobs']), f['jobs'][0]['url']])

    with open(p('stage2_dropped.csv'), 'w', newline='', encoding='utf-8-sig') as fh:
        w = csv.writer(fh)
        w.writerow(['岗位', '企业', '地区', '淘汰原因'])
        for d in dropped:
            w.writerow([d['title'], d['company'], d['area'], d['reason']])

    json.dump(list(firms.values()), open(p('stage2_firms.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)

    # 深读目标：在招获客岗数降序 → 标题信号强度降序 → 企业名，取前 N 家
    limit = int((cfg.get('scoring') or {}).get('deep_read_limit', 12))
    boost_rx = (cfg.get('scoring') or {}).get('target_title_boost') or ''

    def boost(firm):
        if not boost_rx:
            return 0
        rx = re.compile(boost_rx, re.I)
        return sum(bool(rx.search(j['title'])) for j in firm['jobs'])

    targets = sorted(firms.values(), key=lambda x: (-len(x['jobs']), -boost(x), x['company']))[:limit]
    with open(p('targets.tsv'), 'w', encoding='utf-8') as fh:
        for x in targets:
            j = x['jobs'][0]
            fh.write('\t'.join([x['company'], j['title'], j['url'], x['area']]) + '\n')

    stats = {
        'raw_jobs': raw_n,
        'unique_jobs': len(jobs),
        'kept_jobs': len(kept),
        'n_firms': len(firms),
        'n_dropped': len(dropped),
        'n_targets': len(targets),
        'run_date': (cfg.get('market') or {}).get('run_date', ''),
        'city': (cfg.get('market') or {}).get('city', ''),
        'keywords': (cfg.get('market') or {}).get('keywords', []),
        'source': (cfg.get('market') or {}).get('source', 'BOSS 直聘'),
    }
    json.dump(stats, open(p('run_stats.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    print(f'\n保留企业 Top 10（按在招获客岗数）:')
    for f in sorted(firms.values(), key=lambda x: -len(x['jobs']))[:10]:
        print(f"  {len(f['jobs'])}  {f['company'][:22]:<24} {f['area'][:14]:<16} "
              f"{' / '.join(x['title'] for x in f['jobs'])[:46]}")
    print(f"\n深读目标 {len(targets)} 家已写入 targets.tsv；企业池 {len(firms)} 家。")


if __name__ == '__main__':
    main()
