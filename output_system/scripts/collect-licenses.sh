#!/usr/bin/env bash
# 出荷するイメージに入る部品のライセンスを集めて、docs/licenses-components.md を作り直す。
# アプリを更新するたびに（イメージを作り直したあとで）実行する。
#
# 使い方（どこから実行してもよい。docker compose build を済ませたあとで実行する）:
#   scripts/collect-licenses.sh [--check]
#
#   --check  docs/licenses-components.md を書き換えずに、集めた結果に、非商用に限るライセンスの部品と、
#            確認できない部品が無いかだけを調べる
#
# 集め方（詳しくは docs/licenses.md の「一覧の更新」）
#   Python  イメージの 2 つの環境（/opt/venv・/opt/conversion-venv）に導入された部品のメタデータ。
#           道具（scripts/license_inventory.py）を、イメージの中の Python に標準入力で渡して動かす
#           （道具はイメージに入っていない）。
#   Ubuntu  イメージの dpkg の状態と、/usr/share/doc/<部品>/copyright。
#   画面    frontend/package-lock.json の、本番の依存。
#   入手先  backend/uv.lock。
#
# 終了コード
#   0  一覧を作った（--check のときは、問題が無い）
#   1  非商用に限るライセンスの部品、確認できない部品、本文に非商用に類する語があり読んだ記録が
#      無い部品のどれかがある（一覧は作る。--check は作らない）
#   2  集められなかった（イメージが無い・docker の失敗）。または、uv.lock にあり、マーカー
#      （環境の条件）以外の理由でイメージに無い部品がある（一覧がイメージの中身を映していない。
#      一覧は作らない）
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
tool="${root}/scripts/license_inventory.py"
output="${root}/docs/licenses-components.md"

check_only=0
case "${1:-}" in
  --check) check_only=1 ;;
  "") ;;
  -h | --help)
    sed -n '2,/^set -euo/p' "${BASH_SOURCE[0]}" | sed -e '$d' -e 's/^# \{0,1\}//'
    exit 0
    ;;
  *)
    echo "知らない引数です: $1（--help で使い方を見る）" >&2
    exit 2
    ;;
esac

tmp="$(mktemp -d)"
trap 'rm -rf "${tmp}"' EXIT

fail() {
  echo "集められませんでした: $1" >&2
  exit 2
}

# イメージの中の Python で、道具を動かす。標準出力に結果の JSON が出る。
# -v /var/lib/mmd/records -v /var/lib/mmd/models: docker compose run は、既定で、サービスの名前付き
#   ボリューム（記録とモデル）をつなぐ。この道具は、部品のメタデータを読むだけで、記録にもモデルにも
#   触れない。同じ置き場へ、中身が空の匿名ボリュームを重ねて、本物の記録とモデルをつながない
#   （匿名ボリュームは --rm で消える。実測で、置き場が空になり、名前付きボリュームが増減しないことを
#   確かめた）。置き場は docker-compose.yml の volumes と同じ（テストが食い違いを見つける）。
in_image() {
  (cd "${root}" && docker compose run --rm --no-deps -T \
    -v /var/lib/mmd/records -v /var/lib/mmd/models \
    --entrypoint python app - "$@" <"${tool}")
}

image="$(cd "${root}" && docker compose config --images | head -n 1)"
[ -n "${image}" ] || fail "イメージの名前を読めません（docker-compose.yml）"
image_id="$(docker image inspect --format '{{.Id}}' "${image}" 2>/dev/null)" \
  || fail "イメージ ${image} がありません。docker compose build を実行してください"
image_created="$(TZ=Asia/Tokyo date -d "$(docker image inspect --format '{{.Created}}' "${image}")" '+%Y-%m-%d %H:%M JST')"

echo "[集める] Python の部品（イメージの中）" >&2
in_image collect-python \
  --environment "サーバー=/opt/venv/lib/python3.12/site-packages" \
  --environment "変換=/opt/conversion-venv/lib/python3.12/site-packages" \
  --output /dev/stdout >"${tmp}/python.json" 2>"${tmp}/python.err" \
  || fail "Python の部品を読めません: $(tail -n 3 "${tmp}/python.err")"

echo "[集める] Ubuntu の部品（イメージの中）" >&2
in_image collect-os --output /dev/stdout >"${tmp}/os.json" 2>"${tmp}/os.err" \
  || fail "Ubuntu の部品を読めません: $(tail -n 3 "${tmp}/os.err")"

echo "[集める] 画面の部品（package-lock.json）" >&2
python3 -I "${tool}" collect-npm --lock "${root}/frontend/package-lock.json" \
  --output "${tmp}/npm.json" || fail "package-lock.json を読めません"

status=0
python3 -I "${tool}" check --python "${tmp}/python.json" --os "${tmp}/os.json" \
  --npm "${tmp}/npm.json" --uv-lock "${root}/backend/uv.lock" \
  --group interpreter --group generation --group conversion >&2 || status=$?
# 終了コード 2 は、uv.lock の部品が、マーカー以外の理由でイメージに無いこと。一覧を作らずに止める。
[ "${status}" -ne 2 ] || fail "uv.lock の部品が、マーカー以外の理由でイメージに入っていません（上の出力）"

if [ "${check_only}" -eq 1 ]; then
  exit "${status}"
fi

python3 -I "${tool}" render --python "${tmp}/python.json" --os "${tmp}/os.json" \
  --npm "${tmp}/npm.json" --uv-lock "${root}/backend/uv.lock" \
  --group interpreter --group generation --group conversion \
  --supplement "${root}/licenses/supplement" \
  --collected-at "$(TZ=Asia/Tokyo date '+%Y-%m-%d')" \
  --image "${image}（イメージ ID ${image_id:0:19}、作成 ${image_created}）" \
  >"${tmp}/licenses-components.md" || fail "一覧を作れません"

cp "${tmp}/licenses-components.md" "${output}"
echo "[作成] ${output}" >&2
exit "${status}"
