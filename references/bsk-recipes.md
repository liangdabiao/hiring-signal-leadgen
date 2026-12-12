# browser-skill（bsk）招聘站采集配方

本文件记录在真实采集中验证过的命令、选择器与失败模式。**照抄可跑，改动前先读「坑」一节。**

## 0. 前置检查

```bash
export PATH="/c/Users/$USER/.local/bin:$PATH"
export BSK_AUTO_START=0
bsk doctor          # 9 项须全 ok；Chrome 扩展须 connected
bsk status --json    # 查看已有 session / browsers
```

`BSK_AUTO_START=0` 必须设，否则每条命令都会尝试拉起 daemon 并卡住。
若 daemon 未运行，先后台启动：`bsk daemon start --foreground`（run_in_background）。

## 1. 打开与作用域

```bash
bsk open "<url>" --scope <name>      # 新建会话
bsk navigate "<url>" --session <id>  # 在已有会话内跳转
bsk close --scope <name>             # 用完即关，避免残留
```

- `--scope` 与 `--session` 可混用在同一套命令里；未给时取最近会话。**多任务并行时必须显式给**。

**关键陷阱：只有 `open` 的 `--scope` 是「调用方作用域」。**

| 命令 | 会话参数 | `--scope` 的含义 |
|---|---|---|
| `open` | `--session`（复用）/ `--scope`（新开） | 调用方作用域名 |
| `read` / `fill` / `press` / `click` / `close` | `--session <id>` | **不是**会话选择器 |
| `screenshot` | `--session <id>` | 全页范围，只能填 `follow` / `current` |

把 `--scope` 传给 `fill`/`press` 时**不会报错**，但输入会落空或落到别的标签页——表现为「循环跑完了，8 个关键词结果一模一样」。可靠做法：`bsk open ... --json` 取 `session_id`，后续全部用 `--session "$SID"`。

```bash
REP=$(bsk open "$URL" --scope jd1 --json)
SID=$(printf '%s' "$REP" | python -c "import sys,json;print(json.load(sys.stdin)['session_id'])")
```

- 每个 JD 详情页用**独立会话**，读完立刻 `close`。复用同一 session 连续 `navigate` 会出现页面未刷新、读到上一条内容的情况。
- **冷启动会卡在「加载中，请稍候」**：首次 `open` 职位列表页常渲染不出来（读不到职位卡片）。先 `navigate` 到首页 `https://www.zhipin.com/gz/` 让站点初始化，再回职位页；或对同一 URL 再 `navigate` 一次，通常第二次就出内容。

## 2. BOSS 直聘（首选数据源）

### 2.1 列表页

```
https://www.zhipin.com/web/geek/jobs?city=<city_code>&query=<kw>
```

城市码：上海 `101020100`、北京 `101010100`、深圳 `101280600`、广州 `101280100`、杭州 `101210100`、成都 `101270100`。

### 2.2 城市切换（URL 里的 city 不一定生效）

页面会按 IP 定位城市，URL 参数常被忽略。可靠做法是走 UI：

```bash
bsk snapshot --session <id> --json          # 找城市按钮的 @eN 引用
bsk click @eN --session <id>                # 打开城市面板
bsk snapshot --session <id> --json          # 找目标城市的 @eN
bsk click @eM --session <id>                # 选中
sleep 3
bsk read --session <id> --selector 'li.job-card-box .job-area' \
  --fields-json '[{"key":"t","read":"text"}]'   # 验证：area 应含目标城市
```

### 2.3 列表字段提取（已验证可用的唯一写法）

```bash
FIELDS='[{"key":"title","selector":".job-name","read":"text"},
{"key":"company","selector":".boss-info","read":"text"},
{"key":"area","selector":".company-location","read":"text"},
{"key":"tags","selector":".tag-list","read":"text"},
{"key":"url","selector":".job-name","read":"attribute","attribute":"href"}]'

bsk read --session <id> --selector 'li.job-card-box' --fields-json "$FIELDS"
```

- 外层 `FIELDS` 必须写成**单行**；JSON 跨行会被 shell 拆断。
- 取 `href` 必须写 `"read":"attribute","attribute":"href"`；写成 `"read":"href"` 会整条命令报错。
- 公司名在 `.boss-info`（不是 `.company-name`，后者不存在）。`.company-location` 才是工作地点。
- 公司名与标题**可能错位**：同一 `li` 内 `.boss-info` 有多个节点时按索引对齐。抓完必须抽查 `title|company|url` 三列，发现错位就改用 `context` 定位。

### 2.4 关键词搜索（URL 的 query 常被忽略）

不要依赖 `?query=`，走搜索框：

```bash
SEL='input[placeholder*="搜索职位"]'
bsk fill --value "大客户销售" --selector "$SEL" --session <id>
bsk press Enter --selector "$SEL" --session <id>
sleep 3
```

**搜索会覆盖城市。** 站点内部维护着自己的城市状态（通常取 IP 定位或上次选择）。表现是：`open` 带 `city=101280100` 时首屏确实是广州，但一按搜索，URL 变成 `city=101280600`（深圳）——城市参数只在首屏生效。

所以顺序必须是**先切城市、再搜关键词**，切完之后站点状态被改写，后续搜索才会保持目标城市。切完一定要校验：

```bash
bsk read --session <id> --selector 'li.job-card-box .company-location' \
  --fields-json '[{"key":"t","read":"text"}]'
```

若结果地点不含目标城市，回到 2.2 重切。

### 2.5 翻页与虚拟滚动（最大限制）

- BOSS 列表是**虚拟滚动**，单关键词稳定只拿到 **15 条**。
- `bsk press End`、`bsk wheel --delta-y 1200` 反复滚动**不会增加条数**（读过 6 轮，每轮都是 15）。
- `?page=2` 参数**无效**，仍返回第一页。
- **结论：靠多关键词扩量**。6 组近义词 → 约 90 条岗位，这是当前可行上限。想要更多，加关键词或换城市，不要试图翻页。

### 2.6 JD 正文

```bash
bsk open "https://www.zhipin.com<job_detail_path>" --scope "jd_$i"
sleep 2
bsk read --scope "jd_$i" --selector '.job-sec-text' \
  --fields-json '[{"key":"t","read":"text"}]'
bsk close --scope "jd_$i"
```

- 正文只在 `.job-sec-text`（多个节点用换行拼接）。`[class*="job-sec"]` 这类模糊选择器在 `read` 里会报错，别用。
- 详情页有时要 3 秒才渲染完；读到空串就 `sleep 2` 重读一次。

### 2.7 企业信息（融资阶段 + 规模）

```bash
bsk read --scope "jd_$i" --selector '.sider-company' \
  --fields-json '[{"key":"t","read":"text"}]'
```

一次拿到「融资阶段 / 规模 / 行业 / 简介」。这是**免费**的企业画像，务必采；工商数据站要登录且有反爬。

## 3. 智联招聘 / 猎聘（匿名态基本不可用）

- 智联 `sou.zhaopin.com`：匿名只给 20 条，`kw` 参数被忽略，翻不动。
- 猎聘 `/zhaopin/`：返回壳页面，职位靠 JS 渲染，需登录。
- 结论：装了 bsk 就以 BOSS 为主源；需要交叉验证再用登录态人工补。

## 4. 工商数据（参保人数 / 被执行 / 经营异常）

- 爱企查 `aiqicha.baidu.com/s?q=` 要登录，未登录时结果区为空，`click` 搜索按钮也无结果。
- 企查查/天眼查同理，且有滑块。
- **不要**在没有登录态时反复试，浪费时间。直接把这几项标记为「未核验」，在打分里记 0 并在产物中显式注明。

## 5. bsk 使用纪律

| 事项 | 要求 |
|---|---|
| 超时 | 单条命令 120s 足够；循环采集给 300–600s |
| sleep | 导航后 2–3s，搜索提交后 3s，滚动后 2.5s |
| 清理 | 每个 scope 用完 `bsk close --scope`；收尾时把 `bsk status` 里的 session 全关 |
| 报错 | `read` 返回非 JSON 时先看 stderr，多半是选择器或 `FIELDS` 引号问题 |
| 成本 | 全程本地浏览器，无 API 费用；耗时主要在 sleep |

## 6. 一次成功采集的最小序列

```bash
bsk open "https://www.zhipin.com/web/geek/jobs?city=101020100" --scope lg
# （如需）按 2.2 切城市
for kw in 销售开发 大客户销售 商务拓展 渠道销售 客户经理 业务拓展; do
  bsk fill --value "$kw" --selector 'input[placeholder*="搜索职位"]' --session lg
  bsk press Enter --selector 'input[placeholder*="搜索职位"]' --session lg
  sleep 3
  bsk read --session lg --selector 'li.job-card-box' --fields-json "$FIELDS" > raw/kw_$i.json
  i=$((i+1))
done
bsk close --scope lg
```
