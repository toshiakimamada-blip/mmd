#!/usr/bin/env bash
# 出荷物（アプリのイメージ）に入る部品の、既知の脆弱性を確かめる。
# 更新のたびに実行する。結果は Markdown で標準出力へ出し、--record で docs/vulnerabilities.md へ追記する。
#
# 使い方（どこから実行してもよい。ネットワークに接続できる環境で実行する）:
#   scripts/check-vulnerabilities.sh [--skip-image] [--record] [--label <ラベル>]
#
#   --skip-image   イメージの確認（apt）を省く。イメージを作る前に、ロックファイルだけを確かめるとき
#   --record       結果を docs/vulnerabilities.md の末尾へ追記する。追記したあと、「対応」の列の
#                  （要記入）を、更新したか、使い続ける理由に書き換える
#   --label        記録の見出しに付ける言葉（既定: 手動の確認）。例: 更新の前
#
# 終了コード
#   0  出荷物に、既知の脆弱性が無い
#   1  出荷物に、既知の脆弱性がある（結果は出力される）
#   2  確認できなかった（道具の失敗・ネットワーク・ロックファイルのずれ）。「脆弱性なし」ではない
#
# 確かめる対象（詳しくは docs/operations.md の「部品と AI モデルの版の固定と、脆弱性の確認」）
#   版の固定  uv.lock が pyproject.toml と合っている（uv lock --check）、package-lock.json が
#             package.json と合っている（npm ci --dry-run）、AI モデルの定義が版を固定している
#   Python    イメージの 2 つの環境に入る依存（interpreter・generation・conversion グループ）を、
#             pip-audit で確かめる（pip-audit は backend/uv.lock の audit グループで版を固定）
#   画面      npm audit --omit=dev（ビルドした静的ファイルに入る本番の依存）。開発用の依存は、参考
#   イメージ  作ったイメージの中で、Ubuntu のセキュリティの更新が出ている部品（apt）
#   取り下げ  出荷する部品の版が、PyPI で取り下げられていない（yanked でない）こと
#
# 試験のための環境変数: NODE_RUNNER（npm を動かす道具。既定は tools/with-pinned-node.sh）
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
node_runner="${NODE_RUNNER:-${root}/tools/with-pinned-node.sh}"
report_tool="${root}/scripts/vulnerability_report.py"
record_file="${root}/docs/vulnerabilities.md"

skip_image=0
record=0
label="手動の確認"
original_arguments="$*"

while [ "$#" -gt 0 ]; do
  case "$1" in
    --skip-image) skip_image=1 ;;
    --record) record=1 ;;
    --label)
      shift
      if [ "$#" -eq 0 ]; then echo "--label に値がありません" >&2; exit 2; fi
      label="$1"
      ;;
    -h | --help)
      sed -n '2,/^set -euo/p' "${BASH_SOURCE[0]}" | sed -e '$d' -e 's/^# \{0,1\}//'
      exit 0
      ;;
    *)
      echo "知らない引数です: $1（--help で使い方を見る）" >&2
      exit 2
      ;;
  esac
  shift
done

tmp="$(mktemp -d)"
trap 'rm -rf "${tmp}"' EXIT

# 確認できなかったときの終わり方。「脆弱性なし」と区別するため、終了コードは 2。
fail() {
  echo "確認できませんでした: $1" >&2
  if [ "$#" -ge 2 ] && [ -s "$2" ]; then
    echo "--- 出力の末尾（$2）" >&2
    tail -n 5 "$2" >&2
  fi
  exit 2
}

step() {
  echo "[確認] $1" >&2
}

# --- 1. 版の固定 ---------------------------------------------------------------------------
step "版の固定（uv.lock・package-lock.json・AI モデルの定義）"
# uv lock --check は、ロックファイルが pyproject.toml と合っているかを調べる。ロックし直さない。
(cd "${root}/backend" && uv lock --check) >/dev/null 2>"${tmp}/uv-lock-check.err" \
  || fail "uv.lock が pyproject.toml と合っていません。backend/ で uv lock を実行してください" "${tmp}/uv-lock-check.err"
(cd "${root}/frontend" && "${node_runner}" npm ci --dry-run) >/dev/null 2>"${tmp}/npm-ci.err" \
  || fail "npm ci --dry-run に失敗しました。package-lock.json と package.json のずれ、Node.js と npm の版（Node.js 24 以上・npm 11.10 以上が要ります）、通信の失敗のいずれかです。出力の末尾で確かめてください" "${tmp}/npm-ci.err"
python3 -I "${report_tool}" models --models-file "${root}/config/models.toml" \
  --backend-src "${root}/backend/src" 2>"${tmp}/models.err" \
  || fail "AI モデルの定義で、版が固定されていません" "${tmp}/models.err"

# --- 2. Python ------------------------------------------------------------------------------
step "Python の依存（pip-audit）"
# 出荷するイメージの 2 つの環境に入る依存だけを書き出す。テスト用の依存（dev）と audit は入れない。
# 環境の条件（; 以降）と、PyTorch の CPU 版の印（+cpu）は、脆弱性の照合のために外す。
# 書き出しは、いったんファイルへ書き、uv の失敗を見逃さない（パイプの途中の失敗は、無言の終了になる）。
(cd "${root}/backend" && uv export --locked --no-emit-project --no-hashes --no-default-groups \
  --group interpreter --group generation --group conversion) \
  >"${tmp}/uv-export.txt" 2>"${tmp}/uv-export.err" \
  || fail "uv export に失敗しました（uv.lock を読めません）" "${tmp}/uv-export.err"
{ grep -v '^[[:space:]]*#' "${tmp}/uv-export.txt" || true; } \
  | sed -e 's/ ;.*$//' -e 's/+cpu$//' \
  | sort -u >"${tmp}/requirements.txt"
if [ "$(wc -l <"${tmp}/requirements.txt")" -lt 10 ]; then
  fail "uv export が、依存の一覧を出しませんでした" "${tmp}/requirements.txt"
fi
# uv.lock は、取り下げ（yanked）の印を持たない。ロックしたあとで取り下げられた版を、PyPI に聞いて見つける。
python3 -I "${report_tool}" yanked --requirements "${tmp}/requirements.txt" \
  --output "${tmp}/yanked.json" 2>"${tmp}/yanked.err" \
  || fail "取り下げられた版を、PyPI に聞けませんでした" "${tmp}/yanked.err"
# pip-audit は、見つけたときも、見つけなかったときも、JSON を出す。失敗したときは JSON が出ない。
(cd "${root}/backend" && uv run --locked --isolated --only-group audit pip-audit \
  -r "${tmp}/requirements.txt" --no-deps --disable-pip --progress-spinner off \
  -f json -o "${tmp}/pip-audit.json") >/dev/null 2>"${tmp}/pip-audit.err" || true
[ -s "${tmp}/pip-audit.json" ] || fail "pip-audit が結果を出しませんでした" "${tmp}/pip-audit.err"

# --- 3. 画面 --------------------------------------------------------------------------------
step "画面の依存（npm audit）"
# npm audit は、指摘があると終了コード 1 になるため、終了コードでは判断しない（JSON の中身で判断する）。
(cd "${root}/frontend" && "${node_runner}" npm audit --omit=dev --json) \
  >"${tmp}/npm-prod.json" 2>"${tmp}/npm-prod.err" || true
(cd "${root}/frontend" && "${node_runner}" npm audit --json) \
  >"${tmp}/npm-all.json" 2>"${tmp}/npm-all.err" || true

# --- 4. イメージ ----------------------------------------------------------------------------
render_arguments=()
if [ "${skip_image}" -eq 0 ]; then
  step "イメージの apt（セキュリティの更新が出ている部品）"
  # 作ったイメージの中で、apt の一覧を新しくして、更新が出ている部品を調べる。root で動かす（apt のため）。
  # apt-get update は、通信に失敗しても終了コード 0 で終わる（一覧が空のまま「更新なし」に見える）。
  # --error-on=any を付けて、失敗を 100 にし、ここで止める。
  (cd "${root}" && docker compose run --rm --no-deps -T --user root --entrypoint sh app \
    -c 'apt-get --error-on=any update -qq >/dev/null && apt list --upgradable 2>/dev/null') \
    >"${tmp}/apt.txt" 2>"${tmp}/apt.err" \
    || fail "イメージの apt を確かめられません。docker compose build を済ませ、ネットワークに接続してください" "${tmp}/apt.err"
  render_arguments+=(--apt "${tmp}/apt.txt")
fi

# --- 5. 結果 --------------------------------------------------------------------------------
when="$(TZ=Asia/Tokyo date '+%Y-%m-%d %H:%M JST')"
status=0
python3 -I "${report_tool}" render \
  --pip-audit "${tmp}/pip-audit.json" --npm-prod "${tmp}/npm-prod.json" --npm-all "${tmp}/npm-all.json" \
  --yanked "${tmp}/yanked.json" \
  --when "${when}" --label "${label}" \
  --command "scripts/check-vulnerabilities.sh${original_arguments:+ ${original_arguments}}" \
  ${render_arguments[@]+"${render_arguments[@]}"} >"${tmp}/report.md" || status=$?
# render の終了コードは、0（指摘なし）か 1（指摘あり）だけ。ほかの値と、記録の形でない出力は、
# 確認の失敗として扱う（道具が動かなかったときに、指摘ありや指摘なしと取り違えない）。
case "${status}" in
  0 | 1) ;;
  2) exit 2 ;;
  *) fail "レポートの道具が、想定外の終了コード ${status} で終わりました" ;;
esac
head -c 3 "${tmp}/report.md" | grep -q '^## ' \
  || fail "レポートの道具の出力が、記録の形ではありません" "${tmp}/report.md"

cat "${tmp}/report.md"
if [ "${record}" -eq 1 ]; then
  [ -f "${record_file}" ] || fail "記録のファイルがありません: ${record_file}"
  { echo; cat "${tmp}/report.md"; } >>"${record_file}"
  echo "[記録] ${record_file} へ追記しました。「対応」の列の（要記入）を書き換えてください" >&2
fi
exit "${status}"
