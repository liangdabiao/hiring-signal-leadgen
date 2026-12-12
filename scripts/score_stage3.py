#!/usr/bin/env python3
"""需求判断 + 五维打分: targets.tsv + raw/jd_*.txt + raw/comp_*.txt -> bd_list

用法: python score_stage3.py <workdir>

约定输入（由前序步骤产出）:
  targets.tsv        企业 \t 岗位 \t JD链接 \t 地区
  raw/jd_<i>.txt     第 i 家的 JD 正文（.job-sec-text）
  raw/comp_<i>.txt   第 i 家的企业信息（.sider-company，可选）
"""
import json
import re
import csv
import sys
import os

TIERS = [
    (90, '开辟新业务/新市场',
     r'从零|(?<![\d.])0-1(?![\d])|0到1|空白市场|新市场|新业务|新区域|海外市场|招商|代理商|开辟|全新的'),
    (80, '招销售/市场负责人、搭体系',
     r'销售负责人|市场负责人|销售总监|市场总监|组建团队|搭建团队|团队搭建|搭建销售|销售体系'),
    (75, '在搭获客流程',
     r'线索池|CRM|获客|转化率|SOP|商机|客户池|销售流程|渠道搭建|渠道体系'),
    (65, '常规招销售',
     r'客户开发|维护客户|开发客户|客户关系|拜访|销售'),
]

# 招聘站会在 JD 正文里插入反爬水印，会污染证据句
NOISE = ['来自BOSS直聘', '来自Boss直聘', 'BOSS直聘', 'boss直聘', 'kanzhun', '直聘']


def clean(text):
    for n in NOISE:
        text = text.replace(n, '')
    return text

SIZE_MAP = [(r'10000人以上', 15), (r'1000-9999人', 12), (r'500-999人', 10),
            (r'100-499人', 9), (r'20-99人', 6), (r'0-20人', 3)]

FINANCING_TAGS = ['已上市', '天使轮', 'A轮', 'B轮', 'C轮', 'D轮', '战略融资',
                  '不需要融资', '未融资']


def evidence_line(text, m):
    """取命中关键词所在的整句（前后换行之间）。"""
    start = text.rfind('\n', 0, max(0, m.start() - 1))
    end = text.find('\n', m.end())
    line = text[start + 1: end if end > 0 else len(text)].strip()
    return line or text.strip().split('\n')[0][:80]


def main():
    wd = sys.argv[1] if len(sys.argv) > 1 else '.'
    cfg_path = os.path.join(wd, 'config.json')
    cfg = json.load(open(cfg_path, encoding='utf-8')) if os.path.exists(cfg_path) else {}
    city = (cfg.get('market') or {}).get('city', '')

    tpath = os.path.join(wd, 'targets.tsv')
    if not os.path.exists(tpath):
        print('缺少 targets.tsv，请先跑 filter_stage2.py')
        sys.exit(1)

    tiers = cfg.get('scoring', {}).get('tiers') or [
        {'score': s, 'name': n, 'pattern': p} for s, n, p in TIERS]
    tier_rules = [(t['score'], t['name'], re.compile(t['pattern'])) for t in tiers]

    rows, missing_jd = [], []
    with open(tpath, encoding='utf-8') as fh:
        lines = [l.rstrip('\n').split('\t') for l in fh if l.strip()]

    for i, cols in enumerate(lines, 1):
        cols += [''] * (4 - len(cols))
        company, title, url, area = cols[:4]

        jd = ''
        jp = os.path.join(wd, 'raw', f'jd_{i}.txt')
        if os.path.exists(jp):
            jd = clean(open(jp, encoding='utf-8').read().replace('\r', ''))
        if not jd.strip():
            missing_jd.append(company)

        tier, tier_name, ev = 65, '常规招销售', ''
        for score, name, rx in tier_rules:
            m = rx.search(jd)
            if m:
                tier, tier_name = score, name
                ev = evidence_line(jd, m)
                break

        # 需求强度 30 / 时效 20 / 客户类型 20 / 规模 15 / 变化 15
        d_strength = {90: 30, 80: 25, 75: 20, 65: 12}.get(tier, 12)
        d_time = 14 if jd.strip() else 0          # 仅「在招」，未做两次采集对比
        d_type = 20 if (city and city in area) else (15 if area else 10)

        comp = ''
        cp = os.path.join(wd, 'raw', f'comp_{i}.txt')
        if os.path.exists(cp):
            comp = re.sub(r'\s+', ' ', open(cp, encoding='utf-8').read())

        d_size = next((sc for pat, sc in SIZE_MAP if re.search(pat, comp)), 0)

        if re.search(r'已上市|[ABCD]轮|战略融资|天使轮', comp):
            d_change = 10
        elif '不需要融资' in comp:
            d_change = 5
        elif '未融资' in comp:
            d_change = 3
        else:
            d_change = 0

        financing = next((k for k in FINANCING_TAGS if k in comp), '未核验')
        scale = next((pat for pat, _ in SIZE_MAP if re.search(pat, comp)), '未核验')

        total = d_strength + d_time + d_type + d_size + d_change
        bucket = '优先跟进' if total >= 80 else ('值得跟进' if total >= 65 else '观察')

        rows.append({
            'company': company, 'title': title, 'area': area, 'url': url,
            'tier': tier, 'tier_name': tier_name, 'evidence': ev,
            'financing': financing, 'scale': scale,
            'd_strength': d_strength, 'd_time': d_time, 'd_type': d_type,
            'd_size': d_size, 'd_change': d_change,
            'total': total, 'bucket': bucket, 'jd_len': len(jd),
        })

    rows.sort(key=lambda r: -r['total'])

    out_csv = os.path.join(wd, 'bd_list.csv')
    with open(out_csv, 'w', newline='', encoding='utf-8-sig') as fh:
        w = csv.writer(fh)
        w.writerow(['企业', '代表岗位', '地区', '需求档位', '档位说明', '证据原文',
                    '融资阶段', '公司规模', '需求强度/30', '需求时效/20',
                    '客户类型/20', '企业规模/15', '近期变化/15', '总分', '分档', 'JD链接'])
        for r in rows:
            w.writerow([r['company'], r['title'], r['area'], r['tier'], r['tier_name'],
                        r['evidence'], r['financing'], r['scale'],
                        r['d_strength'], r['d_time'], r['d_type'], r['d_size'],
                        r['d_change'], r['total'], r['bucket'], r['url']])

    json.dump(rows, open(os.path.join(wd, 'bd_list.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)

    # 回填漏斗数字
    sp = os.path.join(wd, 'run_stats.json')
    if os.path.exists(sp):
        st = json.load(open(sp, encoding='utf-8'))
        st.update({'n_deep': len(rows),
                   'n_priority': sum(r['bucket'] == '优先跟进' for r in rows),
                   'n_worth': sum(r['bucket'] == '值得跟进' for r in rows),
                   'n_watch': sum(r['bucket'] == '观察' for r in rows)})
        json.dump(st, open(sp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    print(f'深读 {len(rows)} 家 | 优先 {sum(r["bucket"] == "优先跟进" for r in rows)} '
          f'| 值得 {sum(r["bucket"] == "值得跟进" for r in rows)} '
          f'| 观察 {sum(r["bucket"] == "观察" for r in rows)}')
    if missing_jd:
        print(f'WARN: {len(missing_jd)} 家未取到 JD 正文，已按最低档计分: '
              f'{", ".join(missing_jd[:5])}')
    print()
    for r in rows:
        print(f"{r['total']:>3} {r['bucket']:<5} [{r['tier']}] {r['company'][:20]:<22} {r['title'][:24]}")


if __name__ == '__main__':
    main()
