#!/usr/bin/env bash
# 采集 BOSS 直聘岗位列表 -> <workdir>/raw/kw_<n>.json
#
# 用法:
#   collect_boss.sh <workdir>            # 新开会话采集（自动校验城市，不匹配则退出码 2）
#   collect_boss.sh <workdir> <session>  # 复用已停留在正确城市的会话
#
# 前置: bsk doctor 全 ok；config.json 已就绪
#
# 注意: fill / press / read 的会话参数是 --session <id>，不是 --scope。
#       --scope 只在 open 时表示「调用方作用域」，传给 fill/press 会静默空转。

set -uo pipefail

WD="${1:?用法: collect_boss.sh <workdir> [session]}"
SESSION="${2:-}"

export PATH="/c/Users/${USER:-${USERNAME:-$(whoami)}}/.local/bin:$PATH"
export BSK_AUTO_START=0

CFG="$WD/config.json"
[ -f "$CFG" ] || { echo "缺少 $CFG"; exit 1; }
mkdir -p "$WD/raw"

read_cfg() {
  python -c "import json,sys;print(json.load(open(sys.argv[1],encoding='utf-8'))['market'][sys.argv[2]])" "$CFG" "$1"
}
CITY_CODE=$(read_cfg city_code)
CITY=$(read_cfg city)
mapfile -t KWS < <(python -c "import json,sys;print('\n'.join(json.load(open(sys.argv[1],encoding='utf-8'))['market']['keywords']))" "$CFG")
[ ${#KWS[@]} -gt 0 ] || { echo "config.json 的 market.keywords 为空"; exit 1; }

SEL='input[placeholder*="搜索职位"]'
FIELDS='[{"key":"title","selector":".job-name","read":"text"},{"key":"company","selector":".boss-info","read":"text"},{"key":"area","selector":".company-location","read":"text"},{"key":"tags","selector":".tag-list","read":"text"},{"key":"url","selector":".job-name","read":"attribute","attribute":"href"}]'

jget() { python -c "import sys,json;d=json.load(sys.stdin);print(d.get('$2',''))" <<<"$1"; }

CREATED=0
if [ -z "$SESSION" ]; then
  REP=$(bsk open "https://www.zhipin.com/web/geek/jobs?city=$CITY_CODE" --scope "hs$RANDOM" --json 2>/dev/null)
  SESSION=$(jget "$REP" session_id)
  [ -n "$SESSION" ] || { echo "无法创建会话，请检查 bsk doctor"; exit 1; }
  CREATED=1

  # 冷启动时首屏常停在「加载中」，二次导航可解
  for attempt in 1 2 3; do
    sleep 4
    AREA=$(bsk read --session "$SESSION" --selector 'li.job-card-box .company-location' \
           --fields-json '[{"key":"t","read":"text"}]' 2>/dev/null \
           | python -c "import sys,json;d=json.load(sys.stdin);print(((d['items'][0]['values']['t'] or '') if d['items'] else ''))" 2>/dev/null)
    [ -n "$AREA" ] && break
    bsk navigate "https://www.zhipin.com/web/geek/jobs?city=$CITY_CODE" --session "$SESSION" >/dev/null 2>&1
  done

  case "$AREA" in
    *"$CITY"*) echo "城市校验通过: $(echo "$AREA" | tr -d ' ')" ;;
    *)
      echo "WARN: 首条结果地点为 '${AREA:-空}'，不含目标城市 $CITY"
      echo "BOSS 按站点内部城市状态出结果，URL 的 city 参数只在首屏生效，搜索后会跳回本地城市。"
      echo "请按 references/bsk-recipes.md 第 2.2 节切换城市（点城市按钮 → 选目标城市），然后复用会话："
      echo "  collect_boss.sh $WD $SESSION"
      exit 2
      ;;
  esac
fi

i=0
PREV_SIG=""
for kw in "${KWS[@]}"; do
  i=$((i + 1))
  bsk fill --value "$kw" --selector "$SEL" --session "$SESSION" >/dev/null 2>&1
  bsk press Enter --selector "$SEL" --session "$SESSION" >/dev/null 2>&1
  sleep 3
  OUT="$WD/raw/kw_$i.json"
  bsk read --session "$SESSION" --selector 'li.job-card-box' --fields-json "$FIELDS" > "$OUT" 2>/dev/null

  INFO=$(python - "$OUT" "$CITY" <<'PY'
import json, sys, hashlib
d = json.load(open(sys.argv[1], encoding='utf-8'))
items = d.get('items', [])
titles = [(x['values'].get('title') or '').strip() for x in items]
sig = hashlib.md5('|'.join(titles).encode()).hexdigest()[:8]
n_city = sum(sys.argv[2] in (x['values'].get('area') or '') for x in items)
print(f"n={len(items)} city={n_city} sig={sig} url={d.get('page_url','')[-60:]}")
PY
)
  echo "[$i] $kw -> $INFO"

  SIG=$(echo "$INFO" | sed -n 's/.*sig=\([^ ]*\).*/\1/p')
  if [ -n "$PREV_SIG" ] && [ "$SIG" = "$PREV_SIG" ]; then
    echo "    WARN: 结果与上一关键词完全相同，搜索词可能未生效，检查 \(SEL\) 选择器"
  fi
  PREV_SIG="$SIG"
done

if [ "$CREATED" = "1" ]; then
  bsk close --session "$SESSION" >/dev/null 2>&1
  echo "已关闭会话 $SESSION"
fi

echo "采集完成，文件在 $WD/raw/"
echo "提示: 单关键词上限约 15 条；翻页无效，靠多关键词扩量。"
