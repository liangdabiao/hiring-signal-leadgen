#!/usr/bin/env python3
"""生成 BD 清单看板: run_stats.json + stage2_firms.json + bd_list.json -> dashboard.html

用法: python build_dashboard.py <workdir>
"""
import json
import html
import sys
import os

BUCKET_COLOR = {'优先跟进': '#c0392b', '值得跟进': '#d68910', '观察': '#7f8c8d'}


def load(p, default):
    if not os.path.exists(p):
        return default
    return json.load(open(p, encoding='utf-8'))


def main():
    wd = sys.argv[1] if len(sys.argv) > 1 else '.'
    cfg = load(os.path.join(wd, 'config.json'), {})
    stats = load(os.path.join(wd, 'run_stats.json'), {})
    bd = load(os.path.join(wd, 'bd_list.json'), [])
    firms = load(os.path.join(wd, 'stage2_firms.json'), [])

    market = cfg.get('market', {}) or {}
    city = market.get('city', '')
    product = market.get('product', '')
    source = stats.get('source') or market.get('source', 'BOSS 直聘')
    run_date = stats.get('run_date') or market.get('run_date', '')
    kws = stats.get('keywords') or market.get('keywords', [])

    raw_jobs = stats.get('raw_jobs', 0)
    kept_jobs = stats.get('kept_jobs', 0)
    n_firms = stats.get('n_firms', len(firms))
    n_priority = sum(r['bucket'] == '优先跟进' for r in bd)
    n_worth = sum(r['bucket'] == '值得跟进' for r in bd)
    n_watch = sum(r['bucket'] == '观察' for r in bd)

    title = f"{city} · {product} BD 清单" if product else f"{city} 招聘信号 BD 清单"

    rows = []
    for r in bd:
        color = BUCKET_COLOR.get(r['bucket'], '#7f8c8d')
        rows.append(f"""
    <tr>
      <td class="score"><span class="badge" style="background:{color}">{r['total']}</span></td>
      <td><strong>{html.escape(r['company'])}</strong><div class="sub">{html.escape(r.get('area', ''))}</div></td>
      <td>{html.escape(r['title'])}</td>
      <td><span class="tier">{r['tier']}</span> {html.escape(r['tier_name'])}</td>
      <td class="ev">{html.escape(r.get('evidence', ''))[:160]}</td>
      <td class="sub">{html.escape(r.get('financing', ''))}<br>{html.escape(r.get('scale', ''))}</td>
      <td><span class="bucket" style="color:{color};border-color:{color}">{r['bucket']}</span></td>
    </tr>""")

    firm_rows = []
    for f in sorted(firms, key=lambda x: -len(x['jobs']))[:12]:
        firm_rows.append(
            f"<tr><td>{html.escape(f['company'])}</td><td>{html.escape(f.get('area', ''))}</td>"
            f"<td>{len(f['jobs'])}</td>"
            f"<td>{html.escape(' / '.join(j['title'] for j in f['jobs']))[:80]}</td></tr>")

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
th{{text-align:left;color:var(--sub);font-weight:600;border-bottom:1px solid var(--line);padding:8px 10px;white-space:nowrap}}
td{{border-bottom:1px solid #f0f1f3;padding:10px;vertical-align:top}}
.sub{{color:var(--sub);font-size:12px}}
.ev{{color:#374151;max-width:340px;font-size:12px}}
.score{{width:56px}}
.badge{{display:inline-block;min-width:34px;text-align:center;color:#fff;border-radius:8px;padding:2px 6px;font-weight:700}}
.tier{{display:inline-block;background:#ecfdf5;color:#0f766e;border-radius:6px;padding:0 6px;font-size:12px;margin-right:4px}}
.bucket{{border:1px solid;border-radius:20px;padding:1px 10px;font-size:12px;white-space:nowrap}}
.note{{color:var(--sub);font-size:12px;margin-top:10px}}
ul{{padding-left:20px}} li{{margin-bottom:6px}}
</style></head>
<body><div class="wrap">
<h1>{html.escape(title)}</h1>
<p class="lead">数据源：{html.escape(source)} · {html.escape(city)} × {len(kws)} 组关键词（{html.escape('、'.join(kws))}）；采集时间 {html.escape(run_date)}。</p>

<div class="funnel">
  <div class="step"><div class="k">{raw_jobs}</div><div class="t">① 大名单：抓取岗位</div></div>
  <div class="step"><div class="k">{kept_jobs}</div><div class="t">② 规则粗筛：保留岗位</div></div>
  <div class="step"><div class="k">{n_firms}</div><div class="t">③ 去重后企业</div></div>
  <div class="step"><div class="k">{len(bd)}</div><div class="t">④ 深读 JD + 企业信息</div></div>
  <div class="step"><div class="k">{n_priority} / {n_worth} / {n_watch}</div><div class="t">⑤ 优先 / 值得 / 观察</div></div>
</div>

<div class="card">
<h2>BD 清单（按总分排序）</h2>
<table>
<thead><tr><th>总分</th><th>企业</th><th>代表岗位</th><th>需求档位</th><th>证据原文（JD 摘录）</th><th>融资 / 规模</th><th>分档</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table>
<p class="note">评分：需求强度 30 + 需求时效 20 + 客户类型 20 + 企业规模 15 + 近期变化 15 = 100；≥80 优先跟进，65–79 值得跟进，其余观察。</p>
</div>

<div class="card">
<h2>粗筛后企业池（在招获客岗数 Top 12）</h2>
<table><thead><tr><th>企业</th><th>地区</th><th>在招获客岗</th><th>岗位</th></tr></thead>
<tbody>{''.join(firm_rows)}</tbody></table>
</div>

<div class="card">
<h2>方法与未核验项</h2>
<ul>
<li><strong>粗筛三刀</strong>：① 中介/代招、门店类剔除；② 岗位不含开发客户剔除；③ 技术岗误入、外包/无需开发剔除。</li>
<li><strong>需求四档</strong>：90 开辟新业务/新市场；80 招销售负责人、搭体系；75 在搭获客流程（线索/CRM/SOP）；65 常规招销售。</li>
<li><strong>未核验</strong>：参保人数、被执行人、经营异常等风险记录——招聘站不提供，工商数据站需登录，本轮记 0 分并标注「未核验」。</li>
<li><strong>需求时效</strong>本轮按「岗位在招」计 14 分，未做两次采集的前后对比。</li>
<li><strong>融资/规模</strong>来自招聘页企业自述，非工商登记，可能有误。</li>
</ul>
</div>
</div></body></html>"""

    out = os.path.join(wd, 'dashboard.html')
    open(out, 'w', encoding='utf-8').write(doc)
    print(f'看板已生成: {out}  ({len(doc)} 字符)')


if __name__ == '__main__':
    main()
