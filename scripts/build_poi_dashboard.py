#!/usr/bin/env python3
"""POI 经销商看板: poi_stats.json + bd_list.json -> dashboard.html

用法: python build_poi_dashboard.py <workdir>
"""
import csv
import html
import json
import os
import sys
from collections import Counter

BAND_COLOR = {'A 优先联系': '#c0392b', 'B 值得联系': '#d68910', 'C 观察': '#7f8c8d', 'D 暂缓': '#9aa0a6'}


def load(p, default):
    if not os.path.exists(p):
        return default
    return json.load(open(p, encoding='utf-8'))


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
    cfg = load(os.path.join(wd, 'config.json'), {})
    stats = load(os.path.join(wd, 'poi_stats%s.json' % sfx), {})
    bd = load(os.path.join(wd, 'bd_list%s.json' % sfx), [])

    market = cfg.get('market', {}) or {}
    city = market.get('city', '')
    product = market.get('product', '')
    run_date = market.get('run_date', '')
    kws = (cfg.get('poi', {}) or {}).get('keywords', [])

    raw = stats.get('raw_poi', 0)
    kept_rows = stats.get('kept_rows', 0)
    kept_subj = stats.get('kept_subjects', 0)
    dropped = stats.get('dropped', 0)

    bands = Counter(r['分层'] for r in bd)
    title = f"{city} · {product} 经销商线索" if product else f"{city} 门店经销商线索"

    rows = []
    for r in bd:
        c = BAND_COLOR.get(r['分层'], '#7f8c8d')
        rows.append(f"""
    <tr>
      <td class="score"><span class="badge" style="background:{c}">{r['总分']}</span></td>
      <td><strong>{html.escape(r['主体'])}</strong><div class="sub">{html.escape(r.get('门店名', ''))}</div></td>
      <td>{html.escape(r.get('区', '') or '—')}</td>
      <td><span class="cat">{html.escape(r.get('品类(水/暖/家电)', ''))}</span></td>
      <td class="sub">{html.escape(r.get('电话', '')) or '—'}</td>
      <td class="ev">{html.escape(r.get('地址', ''))[:60]}</td>
      <td>{r.get('门店数', 1)}</td>
      <td><span class="bucket" style="color:{c};border-color:{c}">{r['分层']}</span></td>
    </tr>""")

    drop_rows = []
    try:
        dr = list(csv.DictReader(open(os.path.join(wd, 'stage2_poi%s_dropped.csv' % sfx), encoding='utf-8-sig')))
        for r in dr[:10]:
            drop_rows.append(f"<tr><td>{html.escape(r['门店名'])}</td><td>{html.escape(r['淘汰原因'])}</td></tr>")
        drop_top = Counter(r['淘汰原因'] for r in dr).most_common(6)
    except Exception:
        drop_top = []

    doc = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>{html.escape(title)}</title>
<style>
:root{{--bg:#f6f7f9;--card:#fff;--ink:#1f2328;--sub:#6b7280;--line:#e6e8eb;--accent:#0f766e}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--ink);font:14px/1.6 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif}}
.wrap{{max-width:1180px;margin:0 auto;padding:32px 20px 60px}}
h1{{font-size:26px;margin:0 0 6px}}
.lead{{color:var(--sub);margin:0 0 24px}}
.funnel{{display:flex;gap:10px;flex-wrap:wrap;margin:0 0 26px}}
.step{{flex:1;min-width:150px;background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px}}
.step .k{{font-size:24px;font-weight:700;color:var(--accent)}}
.step .t{{color:var(--sub);font-size:12px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:18px 18px 6px;margin:0 0 22px}}
.card h2{{font-size:15px;margin:0 0 12px}}
table{{width:100%;border-collapse:collapse;font-size:13px}}
th{{text-align:left;color:var(--sub);font-weight:600;border-bottom:1px solid var(--line);padding:8px 6px;font-size:12px}}
td{{border-bottom:1px solid #f0f1f2;padding:9px 6px;vertical-align:top}}
.sub{{color:var(--sub);font-size:12px}}
.ev{{color:#374151;font-size:12px;max-width:320px}}
.badge{{display:inline-block;min-width:34px;text-align:center;color:#fff;border-radius:6px;padding:2px 6px;font-weight:700;font-size:12px}}
.bucket{{border:1px solid;border-radius:20px;padding:1px 8px;font-size:11px;white-space:nowrap}}
.cat{{background:#eef6f5;color:#0f766e;border-radius:4px;padding:1px 6px;font-size:11px}}
.note{{background:#fff8e6;border:1px solid #f5d98b;border-radius:12px;padding:14px 16px;font-size:13px}}
.muted{{color:var(--sub);font-size:12px}}
</style></head><body><div class="wrap">
<h1>{html.escape(title)}</h1>
<p class="lead">数据源：高德地图 POI（浏览器会话内检索）· {html.escape(run_date)} · 关键词：{html.escape('、'.join(kws))}</p>

<div class="funnel">
  <div class="step"><div class="k">{raw}</div><div class="t">① 采集门店 POI</div></div>
  <div class="step"><div class="k">{kept_rows}</div><div class="t">② 粗筛保留门店</div></div>
  <div class="step"><div class="k">{kept_subj}</div><div class="t">③ 去重后经营主体</div></div>
  <div class="step"><div class="k">{bands.get('A 优先联系', 0)}</div><div class="t">④ A 类优先联系</div></div>
</div>

<div class="card"><h2>潜在经销商清单（按分数排序）</h2>
<table><thead><tr><th>分</th><th>主体 / 门店</th><th>区</th><th>品类</th><th>电话</th><th>地址</th><th>店数</th><th>分层</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table>
<p class="muted">分层：A ≥75 优先联系 / B 60–74 值得联系 / C 45–59 观察 / D &lt;45 暂缓</p>
</div>

<div class="card"><h2>被剔除的（为什么不是我们的经销商）</h2>
<table><thead><tr><th>门店</th><th>淘汰原因</th></tr></thead><tbody>{''.join(drop_rows)}</tbody></table>
<p class="muted">淘汰分布：{html.escape('　'.join(f'{k} {v}' for k, v in drop_top))}</p>
</div>

<div class="card"><h2>怎么用</h2>
<ol>
<li><strong>A 类先打电话</strong>：话术不是「要不要进货」，而是「你在做的品牌里有没有净水/暖通这一块，我们给你区域独家 + 安装支持」。</li>
<li><strong>品类越宽越值钱</strong>：同时做水+暖+家电的门店，本来就是多品牌代理结构，加一个品牌不需要改它的生意模式。</li>
<li><strong>有安装能力的优先</strong>：净水暖通是重安装品类，只有零售没安装队的分销商接不住售后。</li>
</ol>
</div>

<div class="note"><strong>未核验项（如实标注）</strong><br>
① 工商信息（注册资本、经营范围、成立年限、参保人数）未核验 —— 地图 POI 不提供，需天眼查/企查查登录后逐个补；<br>
② 品牌授权清单未核验 —— 「是否真的代理多个品牌」目前靠名称与品类推断，电话确认时必须问；<br>
③ 门店数按名称去后缀聚合，加盟店可能被合并计数。<br>
以上三项都不影响初筛，但<strong>不能拿去做合同决策</strong>。</div>
</div></body></html>"""

    out = os.path.join(wd, 'dashboard%s.html' % sfx)
    open(out, 'w', encoding='utf-8').write(doc)
    print(out)


if __name__ == '__main__':
    main()
