---
name: hiring-signal-leadgen
description: 做国内市场找客户/开发客户，产出可直接拨打的潜在客户名单（潜客名单）：说清卖什么、卖给谁、要几条、覆盖哪个城市即可。两条路径——入口 A 用招聘岗位 JD 反推企业采购需求（谁在招人就说明谁要买，捞出公司名+证据句）；入口 B 用腾讯/高德地图 POI 找线下经销商、门店、代理商、工程商（捞出公司名+电话+地址+渠道层级）。当用户提出「找客户」「开发客户」「潜客名单」「按招聘信号找客户」「从招聘岗位反推需求」「自动获客」「生成 BD/陌拜/电销名单」「谁在招人就说明谁要买」「招什么岗说明缺什么能力」「找经销商」「找代理商」「铺渠道」「地图上找门店」「区域代理名单」「门店名单」「leadgen / lead generation」「hiring signal」等需求时使用。依赖 browser-skill（bsk CLI）采集 BOSS 直聘岗位与高德地图，本机未安装时先按 browserskill.weixin.qq.com 的安装文档部署；地图线首选腾讯 WebService（需 TMAP_KEY，免费额度够用），高德作补充。
agent_created: true
---

# 招聘信号获客（Hiring Signal Leadgen）

## 这个技能在做什么

企业招什么岗，就暴露了它缺什么能力、准备花什么钱。招聘是最真实的采购信号——比任何意向表都硬。

本技能把「在招岗位」加工成一份**按需求强度排序、每条判断都带 JD 原文证据**的 BD 清单。分工是固定的：**机器负责「找」，人负责「谈」**。

## 何时使用

- 「帮我找一批可能会买 XX 的公司」「按招聘信号获客」「生成陌拜名单」
- 「哪类公司在扩销售团队，说明要买获客工具」
- 用户给一个行业/城市/产品，要一份可执行的 BD 清单
- 需要周期性扫描同一市场，看需求变化

不适用：把工商精准数据（参保人数、司法风险）当作**准入条件**的场景——招聘站拿不到，必须换天眼查/企查查等登录态数据源。

## 前置条件

**数据源 A（招聘站）**：

```bash
bsk doctor      # 9 项须全 ok，Chrome 扩展须 connected
```

`bsk` 不在 PATH 时先安装，见 `references/bsk-recipes.md` 第 0 节。安装未完成就**停下告诉用户**，不要改用 HTTP 直连硬抓——BOSS/智联/猎聘 都是 JS 渲染 + 登录校验，抓不到。

**数据源 B（地图 POI）**：需要一个腾讯位置服务 WebService Key，且该 Key 在控制台「应用管理 → 启用产品」里**勾选 WebServiceAPI**（只勾小程序/移动端会导致 search 恒报 121，而 district 却是通的，很容易误判成配额问题）。把 Key 写进 `config.json` 的 `tmap.key` 或 `export TMAP_KEY=...`。高德线不需要 Key，但需要 bsk。

## 五步流程

工作目录 `$WD` 由用户指定（默认 `./leadgen`）。每步产物落在 `$WD` 下。

### 第 0 步：定口径

复制 `assets/config.example.json` 到 `$WD/config.json`，改三处：

- `market.city` + `market.city_code`（上海 `101020100`、北京 `101010100`、深圳 `101280600`、广州 `101280100`、杭州 `101210100`、成都 `101270100`）
- `market.product`（卖什么，决定看板标题与话术）
- `market.keywords`（6 组以上近义词，这是**唯一的扩量手段**）

`filters` 留空即用内置三刀规则；`scoring.deep_read_limit` 控制深读家数（默认 12，建议 10–20）。

**走数据源 B（地图 POI）时**，还要改另外几组，别和岗位关键词混在一起：

- `market.product` **必须改**（如「净水/暖通（招募区域经销商）」）——否则看板标题会沿用模板里的「B2B 企业服务」
- `tmap.key`（腾讯 WebService Key，留空则读环境变量 `TMAP_KEY`）
- `poi.keywords`（**品类词**，不是岗位词：净水器/软水机/暖通/地暖…）
- `poi.page_size` 固定 20（接口上限），`poi.pages` 默认 3（腾讯单关键词上限 60 条 = 3 页 × 20）

### 第 1 步：抓大名单

```bash
bash scripts/collect_boss.sh "$WD"
```

- 脚本自动校验城市。**退出码 2 = 城市不对**，按 `references/bsk-recipes.md` 第 2.2 节切城市后，用 `bash scripts/collect_boss.sh "$WD" <scope>` 复用会话重跑。
- 单关键词上限约 15 条（虚拟滚动 + 翻页失效）。**不要试图翻页**，加关键词。
- 预期产出：6 关键词 ≈ 80–100 条岗位。

### 第 2 步：粗筛

```bash
python scripts/filter_stage2.py "$WD"
```

产出企业池、淘汰明细（带原因）、深读目标 `targets.tsv`、漏斗数字 `run_stats.json`。规则见 `references/scoring-rubric.md` 第四节。

这一步通常砍掉 5–15%，主要砍掉中介代招、门店岗、「公司提供客户」的纯执行岗。

### 第 3 步：逐家深读 JD

对 `targets.tsv` 每一行，**独立会话开详情页 → 读正文 → 读企业信息 → 立刻关闭**：

```bash
i=0
while IFS=$'\t' read -r c t u a; do
  i=$((i+1))
  REP=$(bsk open "https://www.zhipin.com$u" --scope "jdx$i" --json 2>/dev/null)
  SID=$(printf '%s' "$REP" | python -c "import sys,json;print(json.load(sys.stdin).get('session_id',''))")
  [ -n "$SID" ] || { echo "$i $c OPEN_FAIL"; continue; }
  sleep 2
  bsk read --session "$SID" --selector '.job-sec-text' \
    --fields-json '[{"key":"t","read":"text"}]' 2>/dev/null \
  | python -c "
import sys,json
d=json.load(sys.stdin)
open('$WD/raw/jd_$i.txt','w',encoding='utf-8').write('\n'.join(x['values']['t'] or '' for x in d['items']))
"
  bsk read --session "$SID" --selector '.sider-company' \
    --fields-json '[{"key":"t","read":"text"}]' 2>/dev/null \
  | python -c "
import sys,json,re
d=json.load(sys.stdin)
t=(d['items'][0]['values']['t'] or '') if d['items'] else ''
open('$WD/raw/comp_$i.txt','w',encoding='utf-8').write(re.sub(r'\s+',' ',t))
"
  bsk close --session "$SID" >/dev/null 2>&1
  echo "$i $c"
done < "$WD/targets.tsv"
```

- **会话参数是 `--session <id>`，不是 `--scope`。** `--scope` 只在 `open` 时表示调用方作用域；误传给 `read`/`fill`/`press` 会静默空转或报「caller scope」错误，看起来像命令成功、实际什么也没做。
- `.job-sec-text` 是唯一可靠的 JD 正文选择器；`[class*="job-sec"]` 模糊匹配会整条报错。
- 读到空串就再等 2 秒重读一次。
- 每家约 5 秒，12 家约 1 分钟。

### 第 3.5 步：补验头部线索

`targets.tsv` 按「在招岗位数」排序，会把**只招 1 个高管岗**的优质线索排到 15 名之外。打完分后，回看 `stage2_firms.csv`，手工检查有没有这类标题：架构师、负责人、总监、专家、0-1、首任。

发现即补验：抓 JD 存为 `raw/jd_<n+1>.txt`、企业信息存 `raw/comp_<n+1>.txt`，并**追加一行到 `targets.tsv`**，然后重跑第 4 步。这类线索往往就是名单里唯一能进「优先」的那家。

### 第 4 步：打分

```bash
python scripts/score_stage3.py "$WD"
```

五维 100 分：需求强度 30 + 时效 20 + 客户类型 20 + 规模 15 + 变化 15。档位判据与证据句规则见 `references/scoring-rubric.md`。

### 第 5 步：出看板

```bash
python scripts/build_dashboard.py "$WD"
```

交付 `dashboard.html` + `bd_list.csv`。用 `present_files` 打开看板，并在回复里给出 Top 3 企业、各自分数与**一句 JD 证据**——用户要的是能马上打电话的理由，不是表格。

## 数据源 B：地图 POI（客户是线下门店/经销商时）

招聘站找不到「经销商」，因为经销商不招人扩编、只在店里卖货。**客户换了，数据源就得换**：门店在地图上有 POI。

**首选腾讯地图 WebService**（零风控、电话覆盖 ~75%），高德作为补充：

```bash
export TMAP_KEY=你的Key            # 控制台 → 应用管理 → WebServiceAPI 必须勾选
# 1) 采集：8 关键词 × 3 页，24 个请求，几十秒跑完
bash scripts/collect_tmap.sh "$WD"
# 2) 粗筛 → 3) 打分 → 4) 看板（同一套逻辑，--source=tmap）
python scripts/filter_poi_stage2.py "$WD" --source=tmap
python scripts/score_poi_stage3.py "$WD" --source=tmap
python scripts/build_poi_dashboard.py "$WD" --source=tmap
# 5) 若两个源都跑过，合并去重成总名单（电话自动互换补齐）
python scripts/merge_pool.py "$WD"
# 6) 出双源合并看板（读 total_bd_pool.csv 的镜像 bd_list_total.json）
python scripts/build_poi_dashboard.py "$WD" --source=total
```

高德路线（POI 更多、地址更细，但要浏览器会话 + 28 秒间隔）：

```bash
bsk open "https://www.amap.com/ssr/search?query=净水器&city=310000" --scope poi
bash scripts/collect_amap_poi.sh <session_id> "$WD"
python scripts/filter_poi_stage2.py "$WD"            # 默认 --source=amap
python scripts/score_poi_stage3.py "$WD"
python scripts/build_poi_dashboard.py "$WD"
```

两条路线**结果互补、必须合并**：实测高德 27 家与腾讯 98 家只重叠 10 家，合并 115 家；高德 27 家里仅 2 家能在腾讯找到电话。

合并**只用 `merge_pool.py`**，它会按主体名归一去重、同主体取高分、用腾讯电话补高德的空电话。**不要用 `--source=all` 出总名单**——它只是把两个 raw 目录拼起来过筛，重叠主体会被算两次，漏斗数字会虚高。

列表类输出（`bd_list_tmap.csv` / `total_bd_pool.csv`）可直接给销售打电话；`dashboard*` 是给人看漏斗与判据的。

四条必须遵守的：

1. **腾讯 `status 121` 先探 `district` 接口**：`ws/district/v1/list` 若返回 0，说明 Key 有效、只是 search/suggestion/geocoder 的配额池空了。**配额是 24 小时滚动窗口，不是零点重置**——同一 Key 可能几小时后自动恢复，别急着换 Key。
2. **腾讯按 `category` 二级类目切业态**：`购物:数码家电` / `购物:家具家居建材` / `公司企业:公司企业` 是候选；`生活服务:家政`（维修点）直接剔。**「公司企业」必须保留**——"XX暖通设备工程有限公司"就在这一类里，那是经销商本体。
3. **高德接口只能在页面上下文里用 XHR 调**，`curl` 直连或直接导航到接口 URL 都会撞阿里滑块；间隔 ≥ 25 秒（实测 28 秒稳），`pagesize` 上限 20，否则 HTTP 419 空 body。
4. **五金水暖批发 ≠ 经销商**：名称含「五金/批发部/管业/阀门/电料」且不含净水暖通设备词的，是分销末梢，单列「外围」层并压到 D，不要混进区域代理名单。

判据、字段含义、实测淘汰分布见 `references/poi-source.md`。这条路径只能产出**候选池**（腾讯 268 条 → 98 家、高德 192 家 → 27 家），不能直接当可签单名单——「是经销商还是设备厂」必须电话或工商核实。

**交付后的第一通电话只问三件事**（问完 A/B/C 档才能变成可签单）：

1. 「你现在主要做哪几个牌子？」→ 单一品牌绑定 = 品牌专卖，不是代理候选
2. 「有没有拿过区域独家/授权？」→ 判断他是分销末梢还是能签区域代理
3. 「净水/暖通这块一年大概做多少？」→ 体量分级，决定给什么政策

不要一上来报产品参数。这三问是**验证名单**，不是推销；答完再决定要不要进第二轮。

## 输出契约

| 文件 | 内容 | 给谁看 |
|---|---|---|
| `dashboard.html` / `dashboard_tmap.html` / `dashboard_total.html` | 漏斗 + BD 清单 + 证据句 + 方法论（按数据源后缀） | 用户 |
| `bd_list.csv` / `bd_list_tmap.csv` | 全字段清单（按数据源后缀），可导入 CRM | 销售 |
| `total_bd_pool.csv` | 双源合并去重的总名单（含电话、渠道层级、来源） | 销售 |
| `stage2_firms.csv` | 企业池（含未深读的） | 复盘 |
| `stage2_dropped.csv` / `stage2_poi_tmap_dropped.csv` | 淘汰明细 + 原因 | 调规则 |
| `raw/jd_*.txt` | JD 原文 | 复核 |
| `raw/tmap_*.json` / `raw/amap_*.json` | 地图原始响应 | 复核 |
| `run_stats.json` / `poi_stats*.json` / `total_pool_stats.json` | 漏斗数字 | 二次加工 |

## 三条硬纪律

1. **每条判断必须有证据句。** 数据源 A 用 JD 原文（BD 打电话被反问「你凭什么觉得我需要」时，那句话就是答案）；数据源 B 用 POI 的 `category` + 主体名 + 地址（能证明「这是门店/公司、做这行」，**证明不了「他代理哪些品牌」**）。没有证据的判断不要写进清单。
2. **没核验的项必须标注。** 参保人数、被执行人、经营异常、品牌授权一律记「未核验」，不得记 0 分冒充「没问题」；只采一次的时效封顶 14 分，不得声称做过时间对比。
3. **不要为了凑数放宽档位。** 分数虚高的清单会让销售打一堆无效电话，比清单短更糟。

## 换行业怎么改

只换**数据源与关键词**，四档判据不动。对照表见 `references/scoring-rubric.md` 第六节。

- 线下连锁/净水暖通 → 腾讯地图 WebService POI（首选）+ 高德 POI（补量），按门店数筛，不用招聘站
- 制造/外贸 → BOSS + 阿里国际站，关键词换「外贸业务员、海外销售、招商」
- 医疗/器械 → BOSS + 医院招标公告，关键词换「市场准入、渠道经理、学术推广」

换源后只改 `scripts/collect_*.sh` 的采集层，`filter_stage2.py` 与 `score_stage3.py` 直接复用。

## 迭代

跑完一轮后，若某类企业反复落在「观察」但用户认为该跟进，先调 `config.json` 的 `filters` 与 `scoring.tiers`，不要改脚本逻辑。规则是可解释的资产，脚本只是执行器。

## 参考

- `references/bsk-recipes.md` — bsk 命令、选择器、城市切换、虚拟滚动上限、失败模式
- `references/scoring-rubric.md` — 四档判据、五维权重、粗筛三刀、行业换源表
- `references/poi-source.md` — 腾讯/高德字段与判据、category 白名单、配额窗口、双源合并口径
- `assets/config.example.json` — 配置模板（招聘关键词 + POI 品类词 + tmap Key 三段分开）
