# 既知の脆弱性の確認の記録

出荷するイメージに入る部品の、既知の脆弱性を確かめた結果の記録です。確かめる手順は、[operations.md](operations.md) の「部品と AI モデルの版の固定と、脆弱性の確認」にあります。

## 読み方と書き方

- 確認は、実装時と、アプリを更新するたびに行います。定期的な確認は設けません。
- 記録は、`scripts/check-vulnerabilities.sh --record` が、このファイルの末尾へ追記します。新しい記録は、下に加わります。
- 各記録の「出荷物」の表は、イメージに入る部品の指摘です。**指摘の行ごとに、「対応」の列へ、更新したか、使い続ける理由を書きます。** 追記した直後は、要記入の印が入っています。印を残したまま commit すると、自動テスト（`backend/test/deployment/test_vulnerabilities_record.py`）が失敗します。
  - 更新した: 上げた版と、その版の公開日（公開から 7 日以上たっていること）
  - 使い続ける: 何の脆弱性か・アプリでの使い方・出荷物への影響・見直す時機
- 「参考」の表は、出荷物に入らない部品（画面の開発用の依存）と、セキュリティの更新ではない apt の更新です。対応の記入は要りません。
- 識別子は、PYSEC・GHSA（GitHub の助言）・CVE（共通脆弱性識別子）です。apt の表では、更新が出ている Ubuntu の配布先（`noble-security` はセキュリティの更新）です。

## 記録

## 2026-11-27 14:30 JST 確認（実装時。更新する前のロックファイルとイメージ）

- 実行: `pip-audit`・`npm audit`・`apt list --upgradable` を手で実行（`scripts/check-vulnerabilities.sh` を作る前）。取り下げられた版は、2026-11-30 のロックの更新で見つけた
- 結果: 出荷物 8 件（Python 3・画面 0・イメージ 4・取り下げられた版 1）。参考 10 件（画面の開発用 10・イメージの通常の更新 3）

### 出荷物

#### Python（backend/uv.lock）

| 部品 | 版 | 識別子 | 内容 | 直せる版 | 対応 |
|---|---|---|---|---|---|
| diskcache | 5.6.3 | PYSEC-2026-2447, GHSA-w8v5-vhqr-4h9v, CVE-2025-69872 | DiskCache は、保存と読み込みに pickle を使う。キャッシュのフォルダーへ書き込める攻撃者が、読み込んだ側でコードを実行できる | なし | **使い続ける。** (1) 条件: キャッシュのフォルダーへ書き込めること。(2) アプリでの使い方: diskcache は、llama-cpp-python の `LlamaDiskCache`（ディスクのキャッシュ）だけが使う。アプリは `Llama` のキャッシュを設定せず（`set_cache` を呼ばない。既定は `None`）、キャッシュのフォルダーを作らない。(3) 出荷物への影響: なし。読み込むキャッシュが無い。(4) 見直す時機: diskcache の修正版が出たとき（更新のたびの確認で見る） |
| opentelemetry-api | 1.45.1 | CVE-2026-126360, GHSA-mf5v-w3w3-f6cg | `TraceContextTextMapPropagator.extract()` が、細工した `traceparent` の値で、正規表現の処理に時間がかかる（ReDoS） | 1.45.2 | **更新した。** 1.45.2（2026-10-29 公開。ロックした 2026-11-30 の時点で 31 日前）。FastAPI が取り込む部品 |
| setuptools | 84.0.0 | GHSA-xmj3-9gf7-h52w | Windows で、旧式の wheel の導入が、指定した場所の外に `__init__.py` を作る | 84.1.0 | **更新した。** 84.1.0（2026-10-19 公開。41 日前）。翻訳モデルの変換の環境（PyTorch が取り込む）だけに入る部品。Windows 限定の指摘で、イメージ（Linux）には当たらない |

#### 画面（frontend/package-lock.json の本番の依存）

指摘なし。

#### イメージ（Ubuntu のセキュリティの更新）

| 部品 | 版 | 識別子 | 内容 | 直せる版 | 対応 |
|---|---|---|---|---|---|
| libc-bin | 2.39-0ubuntu8.9 | noble-updates, noble-security | Ubuntu のセキュリティの更新が出ている | 2.39-0ubuntu8.12 | **更新した。** `docker compose build --pull` のビルドの出力では、土台のダイジェストが前と同じで、apt の層が `CACHED`（使い回し）と出た。使い回した層には、新しい更新が入らない。`Dockerfile` に `apt-get upgrade` と `APT_REFRESH` を足して作り直し、2026-11-30 の確認で 0 件になった |
| libc6 | 2.39-0ubuntu8.9 | noble-updates, noble-security | Ubuntu のセキュリティの更新が出ている | 2.39-0ubuntu8.12 | **更新した。** libc-bin と同じ作り直しで、2.39-0ubuntu8.12 に上がった（ビルドの出力で確かめた） |
| libexpat1 | 2.6.1-2ubuntu0.6 | noble-updates, noble-security | Ubuntu のセキュリティの更新が出ている | 2.6.1-2ubuntu0.7 | **更新した。** libc-bin と同じ作り直しで解消した |
| tzdata | 2026e-0ubuntu0.24.04.1 | noble-updates, noble-security | Ubuntu のセキュリティの更新が出ている | 2026f-0ubuntu0.24.04.1 | **更新した。** libc-bin と同じ作り直しで解消した |

#### 取り下げられた版（yanked）

| 部品 | 版 | 識別子 | 内容 | 直せる版 | 対応 |
|---|---|---|---|---|---|
| av | 19.0.1 | yanked | 取り下げられた版（理由: 特殊なチャンネル配置の音声を復号するときに、メモリの二重解放が起きる） | 19.0.2 | **更新した。** 19.0.2（2026-10-21 公開。39 日前）。アプリは、faster-whisper の音声の復号（`av`）を使わず、PCM を直接渡すため、影響を受ける使い方ではない。それでも取り下げられた版は使い続けない |

### 参考（出荷物に入らない、または脆弱性の指摘ではない）

- 画面の開発用の依存（`npm audit` の全体と、`--omit=dev` の差）: 10 件（high 1・moderate 9）。`eslint`（10.12.0）・`typescript-eslint` と `@typescript-eslint/*`（8.71.2）・`@eslint/config-array`・`minimatch`（10.2.6）・`undici`（8.11.2）。画面のビルドと検査の道具で、イメージの最終の段に残らない。`npm audit fix` で、主版を変えずに直した（eslint 10.15.0・typescript-eslint 8.73.0・minimatch 11.0.9・undici 8.13.1 など。入った版は、すべて公開から 9 日以上）。直したあとの `npm audit` は 0 件
- イメージの通常の更新（セキュリティの更新ではない）: libsqlite3-0・libsystemd0・libudev1。作り直しで解消した

## 2026-11-30 08:56 JST 確認（実装時。更新した後のロックファイルと、作り直したイメージ）

- 実行: `scripts/check-vulnerabilities.sh --record --label 実装時。更新した後のロックファイルと、作り直したイメージ`
- 結果: 出荷物 1 件（Python 1・画面 0・イメージ 0・取り下げられた版 0）。参考 0 件（画面の開発用 0・イメージの通常の更新 0）

### 出荷物

#### Python（backend/uv.lock）

| 部品 | 版 | 識別子 | 内容 | 直せる版 | 対応 |
|---|---|---|---|---|---|
| diskcache | 5.6.3 | PYSEC-2026-2447, CVE-2025-69872, GHSA-w8v5-vhqr-4h9v | DiskCache (python-diskcache) through 5.6.3 uses Python pickle for serialization by defaul… | なし | **使い続ける。** 最初の記録の diskcache の行と同じ理由。(1) 条件: キャッシュのフォルダーへ書き込めること。(2) アプリでの使い方: diskcache は、llama-cpp-python の `LlamaDiskCache` だけが使う。アプリは `Llama` のキャッシュを設定せず（`set_cache` を呼ばない。既定は `None`）、キャッシュのフォルダーを作らない。(3) 出荷物への影響: なし。(4) 見直す時機: diskcache の修正版が出たとき（更新のたびの確認で見る）。 |

#### 画面（frontend/package-lock.json の本番の依存）

指摘なし。

#### イメージ（Ubuntu のセキュリティの更新）

指摘なし。

### 参考（出荷物に入らない、または脆弱性の指摘ではない）

#### 画面の開発用の依存

指摘なし。

#### イメージの通常の更新（セキュリティの更新ではない）

指摘なし。

## 2026-12-04 08:45 JST 確認（更新の後。使う部品のライセンス文の同梱を足したイメージ）

- 実行: `scripts/check-vulnerabilities.sh --record --label 更新の後。使う部品のライセンス文の同梱を足したイメージ`
- 結果: 出荷物 2 件（Python 1・画面 1・イメージ 0・取り下げられた版 0）。参考 1 件（画面の開発用 1・イメージの通常の更新 0）
- イメージ: `docker compose build --pull --build-arg APT_REFRESH=…` で作り直し、apt の最新の更新を取り込んだ（ビルドの出力で、python3.12・libsqlite3-0 などの更新を取得したことを確かめた）。作り直したあとの確認で、Ubuntu のセキュリティの更新は 0 件
- 補足: この確認のあと、帰属表示のファイル名（`.txt` の付け方）だけを直して、もう 1 回作り直した。部品と apt の層は同じで、作り直したイメージでも、同じ結果（出荷物 2 件・イメージ 0 件）を確かめた（記録は追記していない）
- 前回の確認（2026-11-30）から増えた指摘: 画面の react-router の 1 件（助言の公開が 2026-12-01）。そのほかは同じ

### 出荷物

#### Python（backend/uv.lock）

| 部品 | 版 | 識別子 | 内容 | 直せる版 | 対応 |
|---|---|---|---|---|---|
| diskcache | 5.6.3 | PYSEC-2026-2447, CVE-2025-69872, GHSA-w8v5-vhqr-4h9v | DiskCache (python-diskcache) through 5.6.3 uses Python pickle for serialization by defaul… | なし | **使い続ける。** 2026-11-30 の記録の diskcache の行と同じ理由。2026-12-04 に、次の 3 つを確かめ直した。(a) PyPI の最新版は 5.6.3 のまま（修正版なし）。(b) 条件: キャッシュのフォルダーへ書き込めること。(c) アプリでの使い方: diskcache は、llama-cpp-python の `LlamaDiskCache`（`llama_cache.py` の 111 行目で `diskcache.Cache(cache_dir)` を作る）だけが使う。アプリのコード（`backend/src`）に `set_cache`・`LlamaDiskCache`・`diskcache` が無く、`Llama` のキャッシュは既定の `None` のまま。キャッシュのフォルダーを作らない。出荷物への影響: なし。見直す時機: diskcache の修正版が出たとき（更新のたびの確認で見る）。 |

#### 画面（frontend/package-lock.json の本番の依存）

| 部品 | 版 | 識別子 | 内容 | 直せる版 | 対応 |
|---|---|---|---|---|---|
| react-router | 8.0.0 - 8.5.0 | GHSA-2rq8-3rm6-2w8f, GHSA-qhgm-jj2j-75wj | high React Router: Unauthenticated denial of service via unbounded route-manifest path expansi… | npm audit fix で直せる | **更新した（この記録のあと）。** 8.5.3（2026-11-24 公開。`check_release_age.py` で、ロックした 2026-12-04 の時点で公開から 9 日と確かめた）。修正版は 8.5.1 以上で、8.5.3 はそれより新しい。更新する前の確かめ: (1) 何の脆弱性か: GHSA-2rq8-3rm6-2w8f は、サーバー側で経路を探す React Router のアプリが、細工した要求で資源を使い切る（サービス拒否）。GHSA-qhgm-jj2j-75wj は、React Router が持つ turbo-stream の復号が、攻撃者が与えた直列化データでプロトタイプを汚染する。助言の公開は 2026-12-01 で、2026-11-30 の確認のあとに出た。(2) アプリでの使い方: 助言が挙げる影響の範囲は、1 つ目が Framework モード・RSC モード、2 つ目が Framework モード。アプリは、ブラウザーだけで動く Data モード（`src/router.tsx` の `createBrowserRouter` と、`src/main.tsx` の `react-router/dom` の `RouterProvider`）で、React Router のサーバー側の仕組みを使わない。ビルドした画面のスクリプトに、turbo-stream の文字列は無かった。条件に当たらなかったが、更新できる版があるため上げた。更新後の確認: frontend の lint・型検査・vitest 全体（1277 件）・ビルドが通り、次の記録（react-router を 8.5.3 に上げたあと）で、画面の指摘が消えた。 |

#### イメージ（Ubuntu のセキュリティの更新）

指摘なし。

### 参考（出荷物に入らない、または脆弱性の指摘ではない）

#### 画面の開発用の依存

| 部品 | 版 | 識別子 | 内容 | 直せる版 |
|---|---|---|---|---|
| cross-spawn | 7.0.0 - 7.0.6 | GHSA-ghv9-86vm-4v8m | critical cross-spawn: Command injection on Windows when spawning batch files | npm audit fix で直せる |

#### イメージの通常の更新（セキュリティの更新ではない）

指摘なし。

## 2026-12-04 17:22 JST 確認（react-router を 8.5.3 に上げたあと）

- 実行: `scripts/check-vulnerabilities.sh --record --label react-router を 8.5.3 に上げたあと`
- 結果: 出荷物 1 件（Python 1・画面 0・イメージ 0・取り下げられた版 0）。参考 1 件（画面の開発用 1・イメージの通常の更新 0）
- 前回（同日 08:45）の記録から、画面の react-router の指摘 2 件が消えた（8.4.0 から 8.5.3 へ更新）。イメージは、画面の更新を含めて作り直し（`docker compose build --pull --build-arg APT_REFRESH=…`）、Ubuntu のセキュリティの更新は 0 件のまま

### 出荷物

#### Python（backend/uv.lock）

| 部品 | 版 | 識別子 | 内容 | 直せる版 | 対応 |
|---|---|---|---|---|---|
| diskcache | 5.6.3 | PYSEC-2026-2447, CVE-2025-69872, GHSA-w8v5-vhqr-4h9v | DiskCache (python-diskcache) through 5.6.3 uses Python pickle for serialization by defaul… | なし | **使い続ける。** 2026-11-30 の記録の diskcache の行と同じ理由。2026-12-04 に、次の 3 つを確かめ直した。(a) PyPI の最新版は 5.6.3 のまま（修正版なし）。(b) 条件: キャッシュのフォルダーへ書き込めること。(c) アプリでの使い方: diskcache は、llama-cpp-python の `LlamaDiskCache`（`llama_cache.py` の 111 行目で `diskcache.Cache(cache_dir)` を作る）だけが使う。アプリのコード（`backend/src`）に `set_cache`・`LlamaDiskCache`・`diskcache` が無く、`Llama` のキャッシュは既定の `None` のまま。キャッシュのフォルダーを作らない。出荷物への影響: なし。見直す時機: diskcache の修正版が出たとき（更新のたびの確認で見る）。 |

#### 画面（frontend/package-lock.json の本番の依存）

指摘なし。

#### イメージ（Ubuntu のセキュリティの更新）

指摘なし。

### 参考（出荷物に入らない、または脆弱性の指摘ではない）

#### 画面の開発用の依存

| 部品 | 版 | 識別子 | 内容 | 直せる版 |
|---|---|---|---|---|
| cross-spawn | 7.0.0 - 7.0.6 | GHSA-ghv9-86vm-4v8m, GHSA-m6qr-m48x-3xhh | critical cross-spawn: Command injection on Windows when spawning batch files; cross-spawn: Argumen… | npm audit fix で直せる |

#### イメージの通常の更新（セキュリティの更新ではない）

指摘なし。

## 2026-12-11 08:57 JST 確認（画面の開発用の依存の cross-spawn と minimatch を上げたあと）

- 実行: `scripts/check-vulnerabilities.sh --skip-image --record --label 画面の開発用の依存の cross-spawn と minimatch を上げたあと`
- 結果: 出荷物 31 件（Python 31・画面 0・イメージ 0・取り下げられた版 0）。参考 0 件（画面の開発用 0・イメージの通常の更新 0）
- イメージ: 確かめていません（`--skip-image`）。今回の変更は画面の開発用の依存（eslint が取り込む部品）だけです。イメージは画面のビルドの結果（`dist`）だけを取り込むため、イメージの中身は変わらず、作り直していません
- 前回（2026-12-04 17:22）の記録から、画面の開発用の cross-spawn の指摘が消えた（7.0.6 から 7.1.2 へ更新。7.1.2 は 2026-11-29 公開）。同じく開発用の minimatch も 11.0.9 から 11.0.10 へ更新した（2026-11-30 公開）。Python の filelock の指摘 30 件は、前回の記録の後に新しく出た指摘で、ロックファイルの filelock の版は前回と同じ 4.2.2

### 出荷物

#### Python（backend/uv.lock）

| 部品 | 版 | 識別子 | 内容 | 直せる版 | 対応 |
|---|---|---|---|---|---|
| diskcache | 5.6.3 | PYSEC-2026-2447, CVE-2025-69872, GHSA-w8v5-vhqr-4h9v | DiskCache (python-diskcache) through 5.6.3 uses Python pickle for serialization by defaul… | なし | **使い続ける。** 2026-11-30 の記録の diskcache の行と同じ理由。2026-12-11 に、次の 2 つを確かめ直した。(a) PyPI の最新版は 5.6.3 のまま（修正版なし）。(b) アプリのコード（`backend/src`）に `set_cache`・`LlamaDiskCache`・`diskcache` が無い。見直す時機: diskcache の修正版が出たとき（更新のたびの確認で見る）。 |
| filelock | 4.2.2 | CVE-2026-144333, GHSA-f65c-c2qh-wf3m | Impact If another local account can write to a StrictSoftFileLock claims directory, a c… | 4.3.0 | **4.3.2 へ更新した（この記録のあと）。** 4.3.2（2026-11-27 公開。`check_release_age.py` で、ロックした 2026-12-14 の時点で公開から 16 日と確かめた）。この行から下の 30 件の直せる版（4.3.0、最後の行は 4.2.12）より新しい。(1) 何の脆弱性か: この行から下の filelock の 30 件は、ロックの排他が崩れる・無関係のファイルやフォルダーを消す・ロックの取得が遅れる、などの指摘。多くは、別のローカルのアカウントがロックのファイルやフォルダーを書き換えられる・読めることが条件で、Windows だけの指摘も含む。(2) アプリでの使い方: アプリのコード（`backend/src`）は filelock を直接使わない。huggingface-hub（faster-whisper が取り込む。通訳の環境）と torch（翻訳モデルの変換の環境）が取り込む。(3) 更新後の確認: ロックファイルの差分は filelock だけで、ほかの部品の版は変わらない。作り直したイメージの 2 つの環境に 4.3.2 が入り、次の記録（filelock の更新の後）で、filelock の指摘が消えた。 |
| filelock | 4.2.2 | CVE-2026-144334, GHSA-fmp2-7mgr-gp5h | Impact On Windows, a local account allowed to create drive-root directories can influence… | 4.3.0 | **4.3.2 へ更新した（この記録のあと）。** 1 つ目の filelock の行（CVE-2026-144333）と同じ。 |
| filelock | 4.2.2 | CVE-2026-144335, GHSA-cx2x-xp53-fq3w | Impact On POSIX, an AsyncReadWriteLock constructor failure could prevent a forked child… | 4.3.0 | **4.3.2 へ更新した（この記録のあと）。** 1 つ目の filelock の行（CVE-2026-144333）と同じ。 |
| filelock | 4.2.2 | CVE-2026-144336, GHSA-qg3h-xpfc-449f | Impact If another local account can create or modify a SQLite lock database, loading its… | 4.3.0 | **4.3.2 へ更新した（この記録のあと）。** 1 つ目の filelock の行（CVE-2026-144333）と同じ。 |
| filelock | 4.2.2 | CVE-2026-144338, GHSA-5qxg-3g64-7g62 | Impact On POSIX, another account with write access to the parent directory of a SQLite lo… | 4.3.0 | **4.3.2 へ更新した（この記録のあと）。** 1 つ目の filelock の行（CVE-2026-144333）と同じ。 |
| filelock | 4.2.2 | CVE-2026-144339, GHSA-57mc-wxv7-332q | Impact On Windows, a local account with read access to a native lock file can delay a non… | 4.3.0 | **4.3.2 へ更新した（この記録のあと）。** 1 つ目の filelock の行（CVE-2026-144333）と同じ。 |
| filelock | 4.2.2 | CVE-2026-144340, GHSA-c7vg-7rqj-fjhq | Impact Concurrent AsyncSoftReadWriteLock waits could occupy every worker in the default… | 4.3.0 | **4.3.2 へ更新した（この記録のあと）。** 1 つ目の filelock の行（CVE-2026-144333）と同じ。 |
| filelock | 4.2.2 | CVE-2026-144342, GHSA-jcqr-c9r9-vgjh | Impact On Windows, a local account with read access to a shared strict-lock claims direct… | 4.3.0 | **4.3.2 へ更新した（この記録のあと）。** 1 つ目の filelock の行（CVE-2026-144333）と同じ。 |
| filelock | 4.2.2 | CVE-2026-144349, GHSA-jcf5-mpj4-xfg8 | Impact On POSIX, ReadWriteLock can remove empty directories from an unrelated directory… | 4.3.0 | **4.3.2 へ更新した（この記録のあと）。** 1 つ目の filelock の行（CVE-2026-144333）と同じ。 |
| filelock | 4.2.2 | CVE-2026-144350, GHSA-gvhc-qmqx-22pq | Impact On POSIX filesystems with atomic name exchange, SoftFileLock can misidentify an… | 4.3.0 | **4.3.2 へ更新した（この記録のあと）。** 1 つ目の filelock の行（CVE-2026-144333）と同じ。 |
| filelock | 4.2.2 | CVE-2026-144351, GHSA-69rv-9gxw-r2jh | Impact During stale-marker recovery, SoftFileLock can admit two holders if another acco… | 4.3.0 | **4.3.2 へ更新した（この記録のあと）。** 1 つ目の filelock の行（CVE-2026-144333）と同じ。 |
| filelock | 4.2.2 | CVE-2026-144352, GHSA-v72p-9mx4-gh3c | Impact Two ReadWriteLock callers can both acquire a write lock if the shared SQLite dat… | 4.3.0 | **4.3.2 へ更新した（この記録のあと）。** 1 つ目の filelock の行（CVE-2026-144333）と同じ。 |
| filelock | 4.2.2 | CVE-2026-144353, GHSA-hjx8-83j4-9x3q | Impact A ReadWriteLock database can retain an untrusted SQLite journal after its direct… | 4.3.0 | **4.3.2 へ更新した（この記録のあと）。** 1 つ目の filelock の行（CVE-2026-144333）と同じ。 |
| filelock | 4.2.2 | CVE-2026-144381, GHSA-gqj6-5294-r46r | Impact In a group-writable directory without the sticky bit, StrictSoftFileLock can mis… | 4.3.0 | **4.3.2 へ更新した（この記録のあと）。** 1 つ目の filelock の行（CVE-2026-144333）と同じ。 |
| filelock | 4.2.2 | CVE-2026-144382, GHSA-7mx6-8qvh-pvc4 | Impact A Linux user namespace can report the same overflow UID for unrelated host account… | 4.3.0 | **4.3.2 へ更新した（この記録のあと）。** 1 つ目の filelock の行（CVE-2026-144333）と同じ。 |
| filelock | 4.2.2 | CVE-2026-144383, GHSA-8gxc-gmm5-cjc4 | Impact An async lock can lose mutual exclusion after executor submission raises during re… | 4.3.0 | **4.3.2 へ更新した（この記録のあと）。** 1 つ目の filelock の行（CVE-2026-144333）と同じ。 |
| filelock | 4.2.2 | CVE-2026-144384, GHSA-h4mc-mqxc-5vrm | Impact On Linux, a soft lock can mistake a live holder for a stale one when the locking p… | 4.3.0 | **4.3.2 へ更新した（この記録のあと）。** 1 つ目の filelock の行（CVE-2026-144333）と同じ。 |
| filelock | 4.2.2 | CVE-2026-144385, GHSA-vggp-mrgc-7g8j | Impact Two ReadWriteLock callers can both enter write critical sections if another acco… | 4.3.0 | **4.3.2 へ更新した（この記録のあと）。** 1 つ目の filelock の行（CVE-2026-144333）と同じ。 |
| filelock | 4.2.2 | CVE-2026-144386, GHSA-x3f4-g3q6-f985 | Impact A SoftReadWriteLock heartbeat can overwrite the beginning of an unrelated file w… | 4.3.0 | **4.3.2 へ更新した（この記録のあと）。** 1 つ目の filelock の行（CVE-2026-144333）と同じ。 |
| filelock | 4.2.2 | CVE-2026-144387, GHSA-j77v-qg7h-37qr | Impact An account with write access to a SoftReadWriteLock generation directory can kee… | 4.3.0 | **4.3.2 へ更新した（この記録のあと）。** 1 つ目の filelock の行（CVE-2026-144333）と同じ。 |
| filelock | 4.2.2 | CVE-2026-144388, GHSA-8f2v-28m2-26xx | Impact On Unix, temporary-directory exhaustion during filelock import can disable a safeg… | 4.3.0 | **4.3.2 へ更新した（この記録のあと）。** 1 つ目の filelock の行（CVE-2026-144333）と同じ。 |
| filelock | 4.2.2 | CVE-2026-144389, GHSA-6hxh-7x44-pwfg | Impact On Windows, a local account with read access to a stale soft-lock marker can delay… | 4.3.0 | **4.3.2 へ更新した（この記録のあと）。** 1 つ目の filelock の行（CVE-2026-144333）と同じ。 |
| filelock | 4.2.2 | CVE-2026-144391, GHSA-q5j8-xrw5-8mhf | Impact On POSIX, a new StrictSoftFileLock sentinel can inherit group or other write per… | 4.3.0 | **4.3.2 へ更新した（この記録のあと）。** 1 つ目の filelock の行（CVE-2026-144333）と同じ。 |
| filelock | 4.2.2 | CVE-2026-144392, GHSA-f37p-fqrx-f498 | Impact On Windows, a local account with read access to an idle StrictSoftFileLock senti… | 4.3.0 | **4.3.2 へ更新した（この記録のあと）。** 1 つ目の filelock の行（CVE-2026-144333）と同じ。 |
| filelock | 4.2.2 | CVE-2026-144393, GHSA-jw9g-h6rh-jp8v | Impact On POSIX, SoftReadWriteLock can accept a protocol directory whose owner it trust… | 4.3.0 | **4.3.2 へ更新した（この記録のあと）。** 1 つ目の filelock の行（CVE-2026-144333）と同じ。 |
| filelock | 4.2.2 | CVE-2026-144394, GHSA-fff3-xpx8-wvvv | Impact On Linux, two processes can both hold a SoftReadWriteLock write lock after its p… | 4.3.0 | **4.3.2 へ更新した（この記録のあと）。** 1 つ目の filelock の行（CVE-2026-144333）と同じ。 |
| filelock | 4.2.2 | CVE-2026-144395, GHSA-22wc-j8c9-7gxg | Impact On POSIX, another account with rename access in a shared, non-sticky lock director… | 4.3.0 | **4.3.2 へ更新した（この記録のあと）。** 1 つ目の filelock の行（CVE-2026-144333）と同じ。 |
| filelock | 4.2.2 | CVE-2026-144403, GHSA-6w8w-m5rc-xhvp | Impact On POSIX, a StrictSoftFileLock holder and a soft-lock client using the same path… | 4.3.0 | **4.3.2 へ更新した（この記録のあと）。** 1 つ目の filelock の行（CVE-2026-144333）と同じ。 |
| filelock | 4.2.2 | CVE-2026-144404, GHSA-qhq2-c99f-cqjv | Impact On Windows, a process with read access to strict-lock claims can cause StrictSoft… | 4.3.0 | **4.3.2 へ更新した（この記録のあと）。** 1 つ目の filelock の行（CVE-2026-144333）と同じ。 |
| filelock | 4.2.2 | CVE-2026-144405, GHSA-386w-3w6q-9c53 | Summary On Unix, FileLock locks a regular file that already exists at the lock path, in… | 4.2.12 | **4.3.2 へ更新した（この記録のあと）。** 1 つ目の filelock の行（CVE-2026-144333）と同じ。 |

#### 画面（frontend/package-lock.json の本番の依存）

指摘なし。

#### イメージ（Ubuntu のセキュリティの更新）

確かめていません。

### 参考（出荷物に入らない、または脆弱性の指摘ではない）

#### 画面の開発用の依存

指摘なし。

## 2026-12-14 14:56 JST 確認（filelock の更新の後）

- 実行: `scripts/check-vulnerabilities.sh --record --label filelock の更新の後`
- 結果: 出荷物 1 件（Python 1・画面 0・イメージ 0・取り下げられた版 0）。参考 0 件（画面の開発用 0・イメージの通常の更新 0）
- イメージ: `docker compose build --pull --build-arg APT_REFRESH=…` で作り直した。ビルドの出力で、apt の層を作り直し、15 個の部品を更新したことと、イメージの 2 つの環境（`/opt/venv`・`/opt/conversion-venv`）に filelock 4.3.2 が入ったことを確かめた。Ubuntu のセキュリティの更新は 0 件
- 前回（2026-12-11 08:57）の記録から、Python の filelock の指摘 30 件が消えた（4.2.2 から 4.3.2 へ更新。4.3.2 は 2026-11-27 公開）。ロックファイルの差分は filelock だけで、ほかの部品の版は変わらない

### 出荷物

#### Python（backend/uv.lock）

| 部品 | 版 | 識別子 | 内容 | 直せる版 | 対応 |
|---|---|---|---|---|---|
| diskcache | 5.6.3 | PYSEC-2026-2447, CVE-2025-69872, GHSA-w8v5-vhqr-4h9v | DiskCache (python-diskcache) through 5.6.3 uses Python pickle for serialization by defaul… | なし | **使い続ける。** 2026-11-30 の記録の diskcache の行と同じ理由。2026-12-14 に、次の 2 つを確かめ直した。(a) PyPI の最新版は 5.6.3 のまま（修正版なし）。(b) アプリのコード（`backend/src`）に `set_cache`・`LlamaDiskCache`・`diskcache` が無い。見直す時機: diskcache の修正版が出たとき（更新のたびの確認で見る）。 |

#### 画面（frontend/package-lock.json の本番の依存）

指摘なし。

#### イメージ（Ubuntu のセキュリティの更新）

指摘なし。

### 参考（出荷物に入らない、または脆弱性の指摘ではない）

#### 画面の開発用の依存

指摘なし。

#### イメージの通常の更新（セキュリティの更新ではない）

指摘なし。
