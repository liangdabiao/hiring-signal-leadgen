#!/usr/bin/env bash
# 高德 POI 采集（浏览器会话内 XHR，避开接口直连风控）
# 用法: collect_amap.sh <session_id> <outdir>
# 前置: 已用 bsk open 打开 https://www.amap.com/ssr/search?query=xxx&city=310000 的会话
# 关键: 高德对高频请求返回 HTTP 419，必须 28 秒以上间隔；单次 pagesize 上限 20
set -uo pipefail

SID="${1:?用法: collect_amap.sh <session_id> <outdir>}"
OUT="${2:?缺少输出目录}"
cd "$OUT" || exit 1
mkdir -p raw

export PATH="/c/Users/49707/.local/bin:$PATH"
export BSK_AUTO_START=0

KWS=("净水器" "净水设备" "软水机" "暖通" "中央空调" "地暖" "新风系统" "水处理设备")
PAGES=2
GAP=28

obs() { bsk sync --session "$SID" --json 2>/dev/null | python -c "import sys,json;print(json.load(sys.stdin).get('observation_id',''))"; }

fetch_page() { # $1=kw $2=page $3=outfile -> echoes http status
  local kw="$1" page="$2" file="$3" o
  o=$(obs)
  bsk evaluate --session "$SID" --observation "$o" --timeout 45s "
new Promise(function(res){
  var x=new XMLHttpRequest();
  x.open('GET','/service/poiInfo?query_type=TQUERY&pagesize=20&pagenum=$page&qii=true&cluster_state=5&need_utd=true&utd_sceneid=1000&div=PC1000&addr_poi_merge=true&is_classify=true&zoom=13&city=310000&keywords='+encodeURIComponent('$kw'),true);
  x.withCredentials=true; x.timeout=12000;
  x.onload=function(){res({s:x.status,txt:x.responseText})};
  x.ontimeout=function(){res({s:0,err:'timeout'})};
  x.onerror=function(){res({s:-1,err:'error'})};
  x.send();
})" 2>/dev/null > "$file"
  python - "$file" <<'EOF'
import json,sys
try:
    d=json.load(open(sys.argv[1],encoding='utf-8'))
    print(d.get('s'))
except Exception:
    print('bad')
EOF
}

n_ok=0
for idx in "${!KWS[@]}"; do
  kw="${KWS[$idx]}"
  for pg in $(seq 1 "$PAGES"); do
    f="raw/amap_$((idx+1))_$pg.json"
    [[ -f "$f" ]] && { n_ok=$((n_ok+1)); echo "  skip $kw p$pg (已有)"; continue; }
    st=$(fetch_page "$kw" "$pg" "$f")
    if [[ "$st" != "200" ]]; then
      echo "  ! $kw p$pg -> $st，退避 60s 重试"
      sleep 60
      st=$(fetch_page "$kw" "$pg" "$f")
    fi
    if [[ "$st" != "200" ]]; then
      echo "  !! $kw p$pg 最终失败($st)，跳过"
      rm -f "$f"
      continue
    fi
    cnt=$(python - "$f" <<'EOF'
import json,sys
d=json.load(open(sys.argv[1],encoding='utf-8'))
try:
    j=json.loads(d.get('txt') or '{}')
    print(len((j.get('data') or {}).get('poi_list') or []))
except Exception:
    print(0)
EOF
)
    echo "  $kw p$pg -> 200, $cnt 条"
    n_ok=$((n_ok+1))
    [[ "$cnt" -lt 20 ]] && break
    sleep "$GAP"
  done
  sleep 3
done
echo "完成: $n_ok 个页面"
