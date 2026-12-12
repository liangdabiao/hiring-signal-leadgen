#!/usr/bin/env bash
# 腾讯地图 POI 采集（净水/暖通/家电等线下门店类客户）
# 用法: collect_tmap.sh <工作目录>
# 依赖: 环境变量 TMAP_KEY 或 TMAP_WEBSERVICE_KEY（腾讯位置服务 Web Service Key）
set -uo pipefail

WD="${1:?用法: collect_tmap.sh <工作目录>}"
cd "$WD" || exit 1
mkdir -p raw

KEY="${TMAP_KEY:-${TMAP_WEBSERVICE_KEY:-}}"
[[ -z "$KEY" ]] && KEY="$(python -c "
import json,os
for p in ['config.json','../config.json']:
    try:
        d=json.load(open(p,encoding='utf-8'))
        k=(d.get('tmap') or {}).get('key') or d.get('apiToken') or ''
        if k and 'your_' not in k:
            print(k); break
    except Exception: pass
" 2>/dev/null)"

if [[ -z "$KEY" ]]; then
  echo "ERROR: 缺少腾讯地图 Key。请设置 export TMAP_KEY=你的Key，或在 config.json 写 {\"tmap\":{\"key\":\"...\"}}" >&2
  exit 3
fi

read -r CITY PAGESIZE PAGES <<< "$(python -c "
import json
c=json.load(open('config.json',encoding='utf-8'))
m=c.get('market') or {}
p=c.get('poi') or {}
print(m.get('city','上海'), p.get('page_size',20), p.get('pages',5))
")"

mapfile -t KWS < <(python -c "
import json
c=json.load(open('config.json',encoding='utf-8'))
for k in (c.get('poi') or {}).get('keywords') or (c.get('market') or {}).get('keywords') or []:
    print(k)
")

echo "城市=$CITY 关键词=${#KWS[@]} 页数=$PAGES 每页=$PAGESIZE"
total=0; fail=0

# Key 体检：district 接口有独立配额，能通说明 Key 有效，只是 search/suggestion/geocoder 的配额池空了。
# 配额是 24 小时滚动窗口（不是零点重置），同一 Key 可能几小时后自动恢复 —— 别急着换 Key。
probe_key() {
  local st
  st=$(curl -s -m 15 -G "https://apis.map.qq.com/ws/district/v1/list" \
        --data-urlencode "key=$KEY" --data-urlencode "output=json" \
        | python -c "import sys,json;print(json.load(sys.stdin).get('status'))" 2>/dev/null)
  if [[ "$st" == "0" ]]; then
    echo "  Key 有效（district status=0），是 place/search 的每日配额用尽。" >&2
    echo "  腾讯配额按 24 小时滚动窗口释放，不是零点重置；本次配额起点约在昨天同一时刻。" >&2
    echo "  处理：等窗口滑过 / 换 Key / 先走高德线（collect_amap_poi.sh）。" >&2
  else
    echo "  district status=$st —— Key 本身有问题（未启用 WebServiceAPI / 白名单 / 签名）。" >&2
    echo "  处理：控制台 → 应用管理 → 该 Key → 启用产品勾选 WebServiceAPI。" >&2
  fi
}

for idx in "${!KWS[@]}"; do
  kw="${KWS[$idx]}"
  for pg in $(seq 1 "$PAGES"); do
    out="raw/tmap_$((idx+1))_$pg.json"
    code=$(curl -s -m 25 -G "https://apis.map.qq.com/ws/place/v1/search" \
      --data-urlencode "key=$KEY" \
      --data-urlencode "keyword=$kw" \
      --data-urlencode "boundary=region($CITY,0)" \
      --data-urlencode "page_index=$pg" \
      --data-urlencode "page_size=$PAGESIZE" \
      --data-urlencode "output=json" \
      -o "$out" -w "%{http_code}")
    n=$(python - "$out" <<'EOF' 2>/dev/null
import json,sys
try:
    d=json.load(open(sys.argv[1],encoding='utf-8'))
    if d.get('status')!=0:
        print('ERR:'+str(d.get('status'))+':'+str(d.get('message'))[:60]); raise SystemExit
    print(len(d.get('data') or []))
except Exception:
    print('ERR:parse')
EOF
)
    if [[ "$n" == ERR* ]]; then
      fail=$((fail+1))
      echo "  ! $kw p$pg -> http=$code $n"
      # Key 无效/配额用尽就没必要继续：先体检再退出，别让用户猜
      if [[ "$n" == *":311"* || "$n" == *":120"* || "$n" == *":121"* || "$n" == *":110"* ]]; then
        rm -f "$out"   # 别把错误响应留在 raw/ 里冒充数据
        echo "已采到 $(ls raw/tmap_*.json 2>/dev/null | wc -l) 个有效分页，可先跑筛选" >&2
        probe_key
        exit 4
      fi
      continue
    fi
    total=$((total+n))
    echo "  $kw p$pg -> $n"
    [[ "$n" -lt "$PAGESIZE" ]] && break
    sleep 0.4
  done
done

echo "采集完成: 记录 $total 条, 失败请求 $fail 个"
exit 0
