# 出荷物の部品のライセンスの一覧（全件）

出荷するイメージに入る部品を、メタデータから機械的に集めた一覧です。**このファイルは道具（`scripts/license_inventory.py`）が作ります。手で書き換えません。** 集め直す手順は[licenses.md](licenses.md)の「一覧の更新」にあります。

- 集めた日: 2026-12-17
- 集めたイメージ: toshiakimamada-blip-mmd-output-system（イメージ ID sha256:8cf555a24b42、作成 2026-12-14 14:55 JST）
- 部品の数: Python 52・画面 6・Ubuntu 108
- 名前で判定した部品: Python 52・画面 6・Ubuntu 38
- 配布の区分 main を根拠にした部品: Ubuntu 70（ライセンスの名前だけでは判定できなかったもの）
- 判定していないもの（同梱された共有ライブラリ）: av 19.0.2（30 個）、ctranslate2 4.8.3（2 個）、llama_cpp_python 0.3.36（15 個）、numpy 2.5.4（3 個）、torch 2.14.1+cpu（11 個）
- 非商用に限るライセンスの部品: 0 件
- ライセンスを確認できなかった部品: 0 件
- 要確認の部品（本文に非商用に類する語があり、行を読んだ記録が無いもの）: 0 件

「非商用に限るか」は、ライセンスの名前だけで判定した結果です。「いいえ」は、名前が既知の業務で使える種類に当たり、非商用に限る語（NC・Non-Commercial・research only）を含まないことを示します。法的な判断ではありません。

## Python（イメージの 2 つの環境）

環境の「サーバー」は `/opt/venv`（アプリサーバーと 2 つのワーカー）、「変換」は`/opt/conversion-venv`（翻訳モデルの変換）です。

| 名前 | 版 | ライセンス（メタデータの表記） | 入手先 | 環境 | 非商用に限るか | ライセンス文の同梱 | 注意 |
|---|---|---|---|---|---|---|---|
| annotated-doc | 0.0.5 | MIT | https://pypi.org/project/annotated-doc/0.0.5/ | サーバー・変換 | いいえ | あり（1 件） |  |
| annotated-types | 0.8.0 | MIT | https://pypi.org/project/annotated-types/0.8.0/ | サーバー | いいえ | あり（1 件） |  |
| anyio | 4.15.1 | MIT | https://pypi.org/project/anyio/4.15.1/ | サーバー・変換 | いいえ | あり（1 件） |  |
| av | 19.0.2 | BSD-3-Clause | https://pypi.org/project/av/19.0.2/ | サーバー | いいえ | あり（3 件） | 共有ライブラリを同梱（下の表） |
| click | 8.5.0 | BSD-3-Clause | https://pypi.org/project/click/8.5.0/ | サーバー・変換 | いいえ | あり（1 件） |  |
| ctranslate2 | 4.8.3 | MIT | https://pypi.org/project/ctranslate2/4.8.3/ | サーバー・変換 | いいえ | 部品に無い。補う文を同梱 | 共有ライブラリを同梱（下の表） |
| diskcache | 5.6.3 | Apache 2.0 | https://pypi.org/project/diskcache/5.6.3/ | サーバー | いいえ | あり（1 件） |  |
| fastapi | 0.143.0 | MIT | https://pypi.org/project/fastapi/0.143.0/ | サーバー | いいえ | あり（1 件） |  |
| faster-whisper | 1.2.1 | MIT | https://pypi.org/project/faster-whisper/1.2.1/ | サーバー | いいえ | あり（1 件） |  |
| filelock | 4.3.2 | MIT | https://pypi.org/project/filelock/4.3.2/ | サーバー・変換 | いいえ | あり（1 件） |  |
| flatbuffers | 25.12.19 | Apache 2.0 | https://pypi.org/project/flatbuffers/25.12.19/ | サーバー | いいえ | 部品に無い。補う文を同梱 |  |
| fsspec | 2026.9.0 | BSD-3-Clause | https://pypi.org/project/fsspec/2026.9.0/ | サーバー・変換 | いいえ | あり（1 件） |  |
| h11 | 0.16.0 | MIT | https://pypi.org/project/h11/0.16.0/ | サーバー・変換 | いいえ | あり（1 件） |  |
| hf-xet | 1.7.0 | Apache-2.0 | https://pypi.org/project/hf-xet/1.7.0/ | サーバー・変換 | いいえ | あり（1 件） |  |
| httpcore2 | 2.13.1 | BSD-3-Clause | https://pypi.org/project/httpcore2/2.13.1/ | サーバー・変換 | いいえ | あり（1 件） |  |
| httpx2 | 2.13.1 | BSD-3-Clause | https://pypi.org/project/httpx2/2.13.1/ | サーバー・変換 | いいえ | あり（1 件） |  |
| huggingface_hub | 2.2.0 | Apache-2.0 | https://pypi.org/project/huggingface-hub/2.2.0/ | サーバー・変換 | いいえ | あり（1 件） |  |
| idna | 3.20 | BSD-3-Clause | https://pypi.org/project/idna/3.20/ | サーバー・変換 | いいえ | あり（1 件） |  |
| Jinja2 | 3.1.6 | BSD License | https://pypi.org/project/jinja2/3.1.6/ | サーバー・変換 | いいえ | あり（1 件） |  |
| llama_cpp_python | 0.3.36 | MIT | https://pypi.org/project/llama-cpp-python/0.3.36/ | サーバー | いいえ | あり（1 件）。補う文を追加で同梱 | 共有ライブラリを同梱（下の表） |
| markdown-it-py | 4.2.0 | MIT License | https://pypi.org/project/markdown-it-py/4.2.0/ | 変換 | いいえ | あり（2 件） |  |
| MarkupSafe | 3.0.4 | BSD-3-Clause | https://pypi.org/project/markupsafe/3.0.4/ | サーバー・変換 | いいえ | あり（1 件） |  |
| mdurl | 0.1.2 | MIT License | https://pypi.org/project/mdurl/0.1.2/ | 変換 | いいえ | あり（1 件） |  |
| mpmath | 1.3.0 | BSD | https://pypi.org/project/mpmath/1.3.0/ | 変換 | いいえ | あり（1 件） |  |
| networkx | 3.7 | BSD-3-Clause | https://pypi.org/project/networkx/3.7/ | 変換 | いいえ | あり（1 件） |  |
| numpy | 2.5.4 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | https://pypi.org/project/numpy/2.5.4/ | サーバー・変換 | いいえ | あり（17 件） | 共有ライブラリを同梱（下の表） |
| onnxruntime | 1.31.0 | MIT License | https://pypi.org/project/onnxruntime/1.31.0/ | サーバー | いいえ | あり（2 件） |  |
| opentelemetry-api | 1.45.2 | Apache-2.0 | https://pypi.org/project/opentelemetry-api/1.45.2/ | サーバー | いいえ | あり（1 件） |  |
| packaging | 26.3 | Apache-2.0 OR BSD-2-Clause | https://pypi.org/project/packaging/26.3/ | サーバー・変換 | いいえ | あり（3 件） |  |
| protobuf | 7.36.2 | 3-Clause BSD License | https://pypi.org/project/protobuf/7.36.2/ | サーバー | いいえ | あり（1 件） |  |
| pydantic | 2.14.1 | MIT | https://pypi.org/project/pydantic/2.14.1/ | サーバー | いいえ | あり（1 件） |  |
| pydantic_core | 2.50.1 | MIT | https://pypi.org/project/pydantic-core/2.50.1/ | サーバー | いいえ | あり（1 件） |  |
| Pygments | 2.21.0 | BSD-2-Clause | https://pypi.org/project/pygments/2.21.0/ | 変換 | いいえ | あり（2 件） |  |
| PyYAML | 6.0.3 | MIT | https://pypi.org/project/pyyaml/6.0.3/ | サーバー・変換 | いいえ | あり（1 件） |  |
| regex | 2026.9.29 | Apache-2.0 AND CNRI-Python | https://pypi.org/project/regex/2026.9.29/ | 変換 | いいえ | あり（1 件） |  |
| rich | 15.0.0 | MIT | https://pypi.org/project/rich/15.0.0/ | 変換 | いいえ | あり（1 件） |  |
| safetensors | 0.8.0 | Apache Software License | https://pypi.org/project/safetensors/0.8.0/ | 変換 | いいえ | あり（1 件） |  |
| sentencepiece | 0.2.2 | Apache-2.0 | https://pypi.org/project/sentencepiece/0.2.2/ | サーバー・変換 | いいえ | 部品に無い。補う文を同梱 |  |
| setuptools | 84.1.0 | MIT | https://pypi.org/project/setuptools/84.1.0/ | 変換 | いいえ | あり（1 件） |  |
| shellingham | 1.5.4 | ISC License | https://pypi.org/project/shellingham/1.5.4/ | 変換 | いいえ | あり（1 件） |  |
| starlette | 1.7.0 | BSD-3-Clause | https://pypi.org/project/starlette/1.7.0/ | サーバー | いいえ | あり（1 件） |  |
| sympy | 1.14.0 | BSD | https://pypi.org/project/sympy/1.14.0/ | 変換 | いいえ | あり（2 件） |  |
| tokenizers | 0.23.3 | Apache Software License | https://pypi.org/project/tokenizers/0.23.3/ | サーバー・変換 | いいえ | 部品に無い。補う文を同梱 |  |
| torch | 2.14.1+cpu | Apache-2.0 AND Apache-2.0 WITH LLVM-exception AND BSD-2-Clause AND BSD-3-Clause AND BSL-1.0 AND MIT | https://download.pytorch.org/whl/cpu/torch/ | 変換 | いいえ | あり（86 件） | 共有ライブラリを同梱（下の表） |
| tqdm | 4.70.1 | MPL-2.0 AND MIT | https://pypi.org/project/tqdm/4.70.1/ | サーバー・変換 | いいえ | あり（1 件） | 弱いコピーレフト（MPL） |
| transformers | 5.20.1 | Apache 2.0 License | https://pypi.org/project/transformers/5.20.1/ | 変換 | いいえ | あり（1 件） |  |
| truststore | 0.10.5 | MIT | https://pypi.org/project/truststore/0.10.5/ | サーバー・変換 | いいえ | あり（1 件） |  |
| typer | 0.27.3 | MIT | https://pypi.org/project/typer/0.27.3/ | 変換 | いいえ | あり（1 件） |  |
| typing_extensions | 4.16.0 | PSF-2.0 | https://pypi.org/project/typing-extensions/4.16.0/ | サーバー・変換 | いいえ | あり（1 件） |  |
| typing-inspection | 0.4.4 | MIT | https://pypi.org/project/typing-inspection/0.4.4/ | サーバー | いいえ | あり（1 件） |  |
| uvicorn | 0.54.0 | BSD-3-Clause | https://pypi.org/project/uvicorn/0.54.0/ | サーバー | いいえ | あり（1 件） |  |
| websockets | 17.2 | BSD-3-Clause | https://pypi.org/project/websockets/17.2/ | サーバー | いいえ | あり（1 件） |  |

## 画面（npm の本番の依存）

画面のビルドに取り込まれる依存です。ライセンス文は、ビルドが `licenses/frontend.txt` に書き出します。

| 名前 | 版 | ライセンス | 入手先 | 非商用に限るか | 注意 |
|---|---|---|---|---|---|
| @remix-run/route-pattern | 0.22.1 | MIT | https://www.npmjs.com/package/@remix-run/route-pattern/v/0.22.1 | いいえ |  |
| cookie-es | 3.1.1 | MIT | https://www.npmjs.com/package/cookie-es/v/3.1.1 | いいえ |  |
| react | 19.3.0 | MIT | https://www.npmjs.com/package/react/v/19.3.0 | いいえ |  |
| react-dom | 19.3.0 | MIT | https://www.npmjs.com/package/react-dom/v/19.3.0 | いいえ |  |
| react-router | 8.5.3 | MIT | https://www.npmjs.com/package/react-router/v/8.5.3 | いいえ |  |
| scheduler | 0.28.0 | MIT | https://www.npmjs.com/package/scheduler/v/0.28.0 | いいえ |  |

## Ubuntu 24.04 の部品

イメージの土台（ubuntu:24.04）と、apt で入れた部品の全件です。ライセンスは、各部品の copyright ファイル（イメージの `/usr/share/doc/<名前>/copyright`）の「License:」の名前です。名前は Debian 独自の書き方が多く、式や説明の文も混ざるため、名前らしいものだけを出します。「License:」の後ろが本文の文の値は、名前に使いません。「本文から: 」は、「License:」の名前を読み取れない部品について、copyright の本文に出る決まった言い回し（GNU General Public License・GNU Lesser General Public License・GCC Runtime Library Exception・Python Software Foundation License Version 2）から見つけた名前です。本文に名前が出ることを示すだけで、部品全体のライセンスとは限りません（ほかの部品の説明や、ライセンスの歴史の文に出ることもあります）。注意の欄は、これらの名前から作ります。「非商用に限るか」は、名前に非商用に限る語が無く、かつ配布の区分が main（自由に再配布できる自由なソフトウェアだけを入れる区分）なら「いいえ」にします。本文から見つけた名前は、この判定に使いません。

### Ubuntu 24.04 の部品の一覧

| 名前 | 版 | ライセンス（copyright の表記。名前らしいものだけ） | 配布の区分 | 入手先 | 非商用に限るか | 注意 |
|---|---|---|---|---|---|---|
| apt | 2.8.4ubuntu0.1 | GPL-2+、GPL-2、BSD-3-clause、Expat | main | https://packages.ubuntu.com/noble/apt | いいえ | 強いコピーレフト（GPL） |
| base-files | 13ubuntu10.5 | 本文から: GPL | main | https://packages.ubuntu.com/noble/base-files | いいえ | 強いコピーレフト（GPL） |
| base-passwd | 3.6.3build1 | GPL-2、public-domain | main | https://packages.ubuntu.com/noble/base-passwd | いいえ | 強いコピーレフト（GPL） |
| bash | 5.2.21-2ubuntu4 | GPL-3+、GPL-2+、GFDL-NIV-1.3、Latex2e、BSD-4-clause-UC、MIT-like、permissive | main | https://packages.ubuntu.com/noble/bash | いいえ | 強いコピーレフト（GPL）。例外つき |
| bsdutils | 1:2.39.3-9ubuntu6.7 | GPL-2+、GPL-2、GPL-3+、public-domain、BSD-4-clause、MIT、BSD-3-clause、BSLA ほか | main | https://packages.ubuntu.com/noble/bsdutils | いいえ | 強いコピーレフト（GPL）、弱いコピーレフト（LGPL） |
| ca-certificates | 20261130ubuntu0.24.04.1 | GPL-2+、MPL-2.0 | main | https://packages.ubuntu.com/noble/ca-certificates | いいえ | 強いコピーレフト（GPL）、弱いコピーレフト（MPL） |
| coreutils | 9.4-3ubuntu6.3 | GPL-3+、BSD-4-clause-UC、ISC、FSFULLR、GFDL-NIV-1.3 | main | https://packages.ubuntu.com/noble/coreutils | いいえ | 強いコピーレフト（GPL） |
| dash | 0.5.12-6ubuntu5 | BSD-3-Clause、public-domain、GPL-2+、BSD-3-clause | main | https://packages.ubuntu.com/noble/dash | いいえ | 強いコピーレフト（GPL） |
| debconf | 1.5.86ubuntu1 | BSD-2-clause | main | https://packages.ubuntu.com/noble/debconf | いいえ |  |
| debianutils | 5.17build1 | GPL-2+、public-domain、SMAIL-GPL | main | https://packages.ubuntu.com/noble/debianutils | いいえ | 強いコピーレフト（GPL） |
| diffutils | 1:3.10-1ubuntu0.1 | GPL-3+、FSFULLR、LGPL-2.1+、LGPL-2.0+、GPL-2+、X11、FSFAP、GFDL-NIV-1.3 ほか | main | https://packages.ubuntu.com/noble/diffutils | いいえ | 強いコピーレフト（GPL）。例外つき、弱いコピーレフト（LGPL） |
| dpkg | 1.22.6ubuntu6.6 | GPL-2+、public-domain-s-s-d | main | https://packages.ubuntu.com/noble/dpkg | いいえ | 強いコピーレフト（GPL） |
| e2fsprogs | 1.47.0-2.4~exp1ubuntu4.1 | GPL-2、LGPL-2、BSD-3-Clause、Apache-2、ISC、GPL、MIT-US-export、Kazlib ほか | main | https://packages.ubuntu.com/noble/e2fsprogs | いいえ | 強いコピーレフト（GPL）。例外つき、弱いコピーレフト（LGPL） |
| findutils | 4.9.0-5build1 | GFDL-NIV-1.3+、GPL-3+、FSFAP、FSFULLR、GPL-2+、X11、public-domain、GPL ほか | main | https://packages.ubuntu.com/noble/findutils | いいえ | 強いコピーレフト（GPL）。例外つき、弱いコピーレフト（LGPL） |
| gcc-14-base | 14.2.0-4ubuntu2~24.04.2 | 本文から: GPL、GCC-exception、LGPL | main | https://packages.ubuntu.com/noble/gcc-14-base | いいえ | 強いコピーレフト（GPL）。例外つき、弱いコピーレフト（LGPL） |
| gpgv | 2.4.4-2ubuntu17.7 | GPL-3+、permissive、LGPL-2.1+、LGPL-3+、GPL-2+、Expat、BSD-3-clause、RFC-Reference ほか | main | https://packages.ubuntu.com/noble/gpgv | いいえ | 強いコピーレフト（GPL）、弱いコピーレフト（LGPL） |
| grep | 3.11-4build1 | GPL-3+ | main | https://packages.ubuntu.com/noble/grep | いいえ | 強いコピーレフト（GPL） |
| gzip | 1.12-1ubuntu3.2 | GPL-3+、GFDL-1.3+-no-invariant、FSF-manpages | main | https://packages.ubuntu.com/noble/gzip | いいえ | 強いコピーレフト（GPL） |
| hostname | 3.23+nmu2ubuntu2 | GPL-2 | main | https://packages.ubuntu.com/noble/hostname | いいえ | 強いコピーレフト（GPL） |
| init-system-helpers | 1.66ubuntu1 | BSD-3-clause、GPL-2+ | main | https://packages.ubuntu.com/noble/init-system-helpers | いいえ | 強いコピーレフト（GPL） |
| libacl1 | 2.3.2-1build1.1 | GPL-2+、LGPL-2+ | main | https://packages.ubuntu.com/noble/libacl1 | いいえ | 強いコピーレフト（GPL）、弱いコピーレフト（LGPL） |
| libapt-pkg6.0t64 | 2.8.4ubuntu0.1 | GPL-2+、GPL-2、BSD-3-clause、Expat | main | https://packages.ubuntu.com/noble/libapt-pkg6.0t64 | いいえ | 強いコピーレフト（GPL） |
| libassuan0 | 2.5.6-1build1 | LGPL-2.1+、GAP~FSF、LGPL-3+、GPL-2+、GPL-3+、GAP | main | https://packages.ubuntu.com/noble/libassuan0 | いいえ | 弱いコピーレフト（LGPL）、強いコピーレフト（GPL）。例外つき |
| libattr1 | 1:2.5.2-1ubuntu0.1 | GPL-2+、LGPL-2+ | main | https://packages.ubuntu.com/noble/libattr1 | いいえ | 強いコピーレフト（GPL）、弱いコピーレフト（LGPL） |
| libaudit-common | 1:3.1.2-2.1ubuntu0.1 | GPL-2、LGPL-2.1 | main | https://packages.ubuntu.com/noble/libaudit-common | いいえ | 強いコピーレフト（GPL）、弱いコピーレフト（LGPL） |
| libaudit1 | 1:3.1.2-2.1ubuntu0.1 | GPL-2、LGPL-2.1 | main | https://packages.ubuntu.com/noble/libaudit1 | いいえ | 強いコピーレフト（GPL）、弱いコピーレフト（LGPL） |
| libblkid1 | 2.39.3-9ubuntu6.7 | GPL-2+、GPL-2、GPL-3+、public-domain、BSD-4-clause、MIT、BSD-3-clause、BSLA ほか | main | https://packages.ubuntu.com/noble/libblkid1 | いいえ | 強いコピーレフト（GPL）、弱いコピーレフト（LGPL） |
| libbz2-1.0 | 1.0.8-5.1ubuntu0.1 | BSD-variant、GPL-2 | main | https://packages.ubuntu.com/noble/libbz2-1.0 | いいえ | 強いコピーレフト（GPL） |
| libc-bin | 2.39-0ubuntu8.13 | 本文から: LGPL、GPL | main | https://packages.ubuntu.com/noble/libc-bin | いいえ | 弱いコピーレフト（LGPL）、強いコピーレフト（GPL） |
| libc6 | 2.39-0ubuntu8.13 | 本文から: LGPL、GPL | main | https://packages.ubuntu.com/noble/libc6 | いいえ | 弱いコピーレフト（LGPL）、強いコピーレフト（GPL） |
| libcap-ng0 | 0.8.4-2build2 | LGPL-2.1+、GPL-2+、GPL-3 | main | https://packages.ubuntu.com/noble/libcap-ng0 | いいえ | 弱いコピーレフト（LGPL）、強いコピーレフト（GPL） |
| libcap2 | 1:2.66-5ubuntu2.4 | BSD-3-clause、GPL-2、GPL-2+ | main | https://packages.ubuntu.com/noble/libcap2 | いいえ | 強いコピーレフト（GPL） |
| libcom-err2 | 1.47.0-2.4~exp1ubuntu4.1 | GPL-2、LGPL-2、BSD-3-Clause、Apache-2、ISC、GPL、MIT-US-export、Kazlib ほか | main | https://packages.ubuntu.com/noble/libcom-err2 | いいえ | 強いコピーレフト（GPL）。例外つき、弱いコピーレフト（LGPL） |
| libcrypt1 | 1:4.4.36-4build1 | 本文から: LGPL | main | https://packages.ubuntu.com/noble/libcrypt1 | いいえ | 弱いコピーレフト（LGPL） |
| libdb5.3t64 | 5.3.28+dfsg2-7 | Sleepycat、BSD-3-clause、Ms-PL、GPL、Artistic、X11、MIT-old、TCL-like ほか | main | https://packages.ubuntu.com/noble/libdb5.3t64 | いいえ | 強いコピーレフト（GPL） |
| libdebconfclient0 | 0.271ubuntu3 | BSD-2-Clause、GPL-2+、BSD-2-clause | main | https://packages.ubuntu.com/noble/libdebconfclient0 | いいえ | 強いコピーレフト（GPL） |
| libexpat1 | 2.6.1-2ubuntu0.9 | MIT | main | https://packages.ubuntu.com/noble/libexpat1 | いいえ |  |
| libext2fs2t64 | 1.47.0-2.4~exp1ubuntu4.1 | GPL-2、LGPL-2、BSD-3-Clause、Apache-2、ISC、GPL、MIT-US-export、Kazlib ほか | main | https://packages.ubuntu.com/noble/libext2fs2t64 | いいえ | 強いコピーレフト（GPL）。例外つき、弱いコピーレフト（LGPL） |
| libffi8 | 3.4.6-1build1 | Expat、X11、GPL-2+、GPL-3+、MPL-1.1、LGPL-2.1+、public-domain、GPL | main | https://packages.ubuntu.com/noble/libffi8 | いいえ | 強いコピーレフト（GPL）、弱いコピーレフト（MPL）、弱いコピーレフト（LGPL） |
| libgcc-s1 | 14.2.0-4ubuntu2~24.04.2 | 本文から: GPL、GCC-exception、LGPL | main | https://packages.ubuntu.com/noble/libgcc-s1 | いいえ | 強いコピーレフト（GPL）。例外つき、弱いコピーレフト（LGPL） |
| libgcrypt20 | 1.10.3-2ubuntu0.2 | 本文から: LGPL、GPL | main | https://packages.ubuntu.com/noble/libgcrypt20 | いいえ | 弱いコピーレフト（LGPL）、強いコピーレフト（GPL） |
| libgmp10 | 2:6.3.0+dfsg-2ubuntu6.1 | GPL-2+、LGPL-3+、GPL-3+ | main | https://packages.ubuntu.com/noble/libgmp10 | いいえ | 強いコピーレフト（GPL）。例外つき、弱いコピーレフト（LGPL） |
| libgnutls30t64 | 3.8.3-1.1ubuntu3.6 | Expat、Apache-2.0、LGPLv3+_or_GPLv2+、LGPLv2.1+、GPLv3+、BSD-3-Clause | main | https://packages.ubuntu.com/noble/libgnutls30t64 | いいえ | 弱いコピーレフト（LGPL）、強いコピーレフト（GPL） |
| libgpg-error0 | 1.47-3build2.1 | LGPL-2.1+、BSD-3-clause、g10-permissive、GPL-3+ | main | https://packages.ubuntu.com/noble/libgpg-error0 | いいえ | 弱いコピーレフト（LGPL）、強いコピーレフト（GPL） |
| libhogweed6t64 | 3.9.1-2.2build1.1 | LGPL-3+、GPL-2+、LGPL-2+、Expat、GPL-3+、public-domain、GPL-2、GAP | main | https://packages.ubuntu.com/noble/libhogweed6t64 | いいえ | 弱いコピーレフト（LGPL）、強いコピーレフト（GPL）。例外つき |
| libidn2-0 | 2.3.7-2build1.1 | GPL-3+、LGPL-3+、GPL-2+、Unicode | main | https://packages.ubuntu.com/noble/libidn2-0 | いいえ | 強いコピーレフト（GPL）、弱いコピーレフト（LGPL） |
| liblz4-1 | 1.9.4-1build1.1 | BSD-2-clause、GPL-2+ | main | https://packages.ubuntu.com/noble/liblz4-1 | いいえ | 強いコピーレフト（GPL） |
| liblzma5 | 5.6.1+really5.4.5-1ubuntu0.4 | PD、probably-PD、GPL-2+、LGPL-2.1+、permissive-fsf、Autoconf、permissive-nowarranty、GPL-2 ほか | main | https://packages.ubuntu.com/noble/liblzma5 | いいえ | 強いコピーレフト（GPL）、弱いコピーレフト（LGPL） |
| libmd0 | 1.1.0-2build1.1 | BSD-3-clause、BSD-3-clause-Aaron-D-Gifford、BSD-2-clause、BSD-2-clause-NetBSD、ISC、Beerware、public-domain-md4、public-domain-md5 ほか | main | https://packages.ubuntu.com/noble/libmd0 | いいえ |  |
| libmount1 | 2.39.3-9ubuntu6.7 | GPL-2+、GPL-2、GPL-3+、public-domain、BSD-4-clause、MIT、BSD-3-clause、BSLA ほか | main | https://packages.ubuntu.com/noble/libmount1 | いいえ | 強いコピーレフト（GPL）、弱いコピーレフト（LGPL） |
| libncursesw6 | 6.4+20240113-1ubuntu2.2 | MIT、X11、BSD-3-clause | main | https://packages.ubuntu.com/noble/libncursesw6 | いいえ |  |
| libnettle8t64 | 3.9.1-2.2build1.1 | LGPL-3+、GPL-2+、LGPL-2+、Expat、GPL-3+、public-domain、GPL-2、GAP | main | https://packages.ubuntu.com/noble/libnettle8t64 | いいえ | 弱いコピーレフト（LGPL）、強いコピーレフト（GPL）。例外つき |
| libnpth0t64 | 1.6-3.1build1 | LGPL-2.1+ | main | https://packages.ubuntu.com/noble/libnpth0t64 | いいえ | 弱いコピーレフト（LGPL） |
| libp11-kit0 | 0.25.3-4ubuntu2.2 | BSD-3-clause、FSFULLR、GPL-2+、GPL-3+、X11、ISC、customFSFULLRWD、Apache-2.0 ほか | main | https://packages.ubuntu.com/noble/libp11-kit0 | いいえ | 強いコピーレフト（GPL）。例外つき、弱いコピーレフト（LGPL） |
| libpam-modules | 1.5.3-5ubuntu5.7 | BSD-3-clause、GPL、GPL-2、GPL-2+、GPL-3、GPL-3+、BSD-tcp_wrappers、LGPL-2+ ほか | main | https://packages.ubuntu.com/noble/libpam-modules | いいえ | 強いコピーレフト（GPL）。例外つき、弱いコピーレフト（LGPL） |
| libpam-modules-bin | 1.5.3-5ubuntu5.7 | BSD-3-clause、GPL、GPL-2、GPL-2+、GPL-3、GPL-3+、BSD-tcp_wrappers、LGPL-2+ ほか | main | https://packages.ubuntu.com/noble/libpam-modules-bin | いいえ | 強いコピーレフト（GPL）。例外つき、弱いコピーレフト（LGPL） |
| libpam-runtime | 1.5.3-5ubuntu5.7 | BSD-3-clause、GPL、GPL-2、GPL-2+、GPL-3、GPL-3+、BSD-tcp_wrappers、LGPL-2+ ほか | main | https://packages.ubuntu.com/noble/libpam-runtime | いいえ | 強いコピーレフト（GPL）。例外つき、弱いコピーレフト（LGPL） |
| libpam0g | 1.5.3-5ubuntu5.7 | BSD-3-clause、GPL、GPL-2、GPL-2+、GPL-3、GPL-3+、BSD-tcp_wrappers、LGPL-2+ ほか | main | https://packages.ubuntu.com/noble/libpam0g | いいえ | 強いコピーレフト（GPL）。例外つき、弱いコピーレフト（LGPL） |
| libpcre2-8-0 | 10.42-4ubuntu2.2 | BSD-3-clause-Cambridge、BSD-3-clause、X11、BSD-2-clause、public-domain | main | https://packages.ubuntu.com/noble/libpcre2-8-0 | いいえ |  |
| libproc2-0 | 2:4.0.4-4ubuntu3.3 | LGPL-2.1+、LGPL-2.0+、GPL-2.0+ | main | https://packages.ubuntu.com/noble/libproc2-0 | いいえ | 弱いコピーレフト（LGPL）、強いコピーレフト（GPL） |
| libpython3-stdlib | 3.12.3-0ubuntu2.1 | 本文から: PSF-2.0、GPL | main | https://packages.ubuntu.com/noble/libpython3-stdlib | いいえ | 強いコピーレフト（GPL） |
| libpython3.12-minimal | 3.12.3-1ubuntu0.18 | 本文から: PSF-2.0、GPL | main | https://packages.ubuntu.com/noble/libpython3.12-minimal | いいえ | 強いコピーレフト（GPL） |
| libpython3.12-stdlib | 3.12.3-1ubuntu0.18 | 本文から: PSF-2.0、GPL | main | https://packages.ubuntu.com/noble/libpython3.12-stdlib | いいえ | 強いコピーレフト（GPL） |
| libreadline8t64 | 8.2-4build1 | GPL-3+、GPL-2+、GFDL-NIV-1.3+、ISC-no-attribution、GPL-3 | main | https://packages.ubuntu.com/noble/libreadline8t64 | いいえ | 強いコピーレフト（GPL） |
| libseccomp2 | 2.5.5-1ubuntu3.1 | LGPL-2.1 | main | https://packages.ubuntu.com/noble/libseccomp2 | いいえ | 弱いコピーレフト（LGPL） |
| libselinux1 | 3.5-2ubuntu2.1 | public-domain、GPL-2 | main | https://packages.ubuntu.com/noble/libselinux1 | いいえ | 強いコピーレフト（GPL） |
| libsemanage-common | 3.5-1build5 | LGPL-2.1+、GPL-2 | main | https://packages.ubuntu.com/noble/libsemanage-common | いいえ | 弱いコピーレフト（LGPL）、強いコピーレフト（GPL） |
| libsemanage2 | 3.5-1build5 | LGPL-2.1+、GPL-2 | main | https://packages.ubuntu.com/noble/libsemanage2 | いいえ | 弱いコピーレフト（LGPL）、強いコピーレフト（GPL） |
| libsepol2 | 3.5-2build1 | LGPL-2.1+、Zlib、GPL-2、GPL-2+ | main | https://packages.ubuntu.com/noble/libsepol2 | いいえ | 弱いコピーレフト（LGPL）、強いコピーレフト（GPL） |
| libsmartcols1 | 2.39.3-9ubuntu6.7 | GPL-2+、GPL-2、GPL-3+、public-domain、BSD-4-clause、MIT、BSD-3-clause、BSLA ほか | main | https://packages.ubuntu.com/noble/libsmartcols1 | いいえ | 強いコピーレフト（GPL）、弱いコピーレフト（LGPL） |
| libsqlite3-0 | 3.45.1-1ubuntu2.12 | public-domain、GPL-2+ | main | https://packages.ubuntu.com/noble/libsqlite3-0 | いいえ | 強いコピーレフト（GPL） |
| libss2 | 1.47.0-2.4~exp1ubuntu4.1 | GPL-2、LGPL-2、BSD-3-Clause、Apache-2、ISC、GPL、MIT-US-export、Kazlib ほか | main | https://packages.ubuntu.com/noble/libss2 | いいえ | 強いコピーレフト（GPL）。例外つき、弱いコピーレフト（LGPL） |
| libssl3t64 | 3.0.13-0ubuntu3.18 | Apache-2.0、Artistic、GPL-1+ | main | https://packages.ubuntu.com/noble/libssl3t64 | いいえ | 強いコピーレフト（GPL） |
| libstdc++6 | 14.2.0-4ubuntu2~24.04.2 | 本文から: GPL、GCC-exception、LGPL | main | https://packages.ubuntu.com/noble/libstdc++6 | いいえ | 強いコピーレフト（GPL）。例外つき、弱いコピーレフト（LGPL） |
| libsystemd0 | 255.4-1ubuntu8.19 | LGPL-2.1+、CC0-1.0、GPL-2、Expat、public-domain、GPL-2+ | main | https://packages.ubuntu.com/noble/libsystemd0 | いいえ | 弱いコピーレフト（LGPL）、強いコピーレフト（GPL）。例外つき |
| libtasn1-6 | 4.19.0-3ubuntu0.24.04.2 | 本文から: LGPL、GPL | main | https://packages.ubuntu.com/noble/libtasn1-6 | いいえ | 弱いコピーレフト（LGPL）、強いコピーレフト（GPL） |
| libtinfo6 | 6.4+20240113-1ubuntu2.2 | MIT、X11、BSD-3-clause | main | https://packages.ubuntu.com/noble/libtinfo6 | いいえ |  |
| libudev1 | 255.4-1ubuntu8.19 | LGPL-2.1+、CC0-1.0、GPL-2、Expat、public-domain、GPL-2+ | main | https://packages.ubuntu.com/noble/libudev1 | いいえ | 弱いコピーレフト（LGPL）、強いコピーレフト（GPL）。例外つき |
| libunistring5 | 1.1-2build1.1 | LGPL-3+、GPL-2+、FreeSoftware、GPL-3+、GFDL-NIV-1.2+、Expat、X11 | main | https://packages.ubuntu.com/noble/libunistring5 | いいえ | 弱いコピーレフト（LGPL）、強いコピーレフト（GPL）。例外つき |
| libuuid1 | 2.39.3-9ubuntu6.7 | GPL-2+、GPL-2、GPL-3+、public-domain、BSD-4-clause、MIT、BSD-3-clause、BSLA ほか | main | https://packages.ubuntu.com/noble/libuuid1 | いいえ | 強いコピーレフト（GPL）、弱いコピーレフト（LGPL） |
| libxxhash0 | 0.8.2-2build1 | BSD-2-clause、GPL-2+ | main | https://packages.ubuntu.com/noble/libxxhash0 | いいえ | 強いコピーレフト（GPL） |
| libzstd1 | 1.5.5+dfsg2-2ubuntu0.1 | BSD-3-clause、GPL-2、zlib、Expat | main | https://packages.ubuntu.com/noble/libzstd1 | いいえ | 強いコピーレフト（GPL） |
| login | 1:4.13+dfsg1-4ubuntu3.2 | BSD-3-clause、GPL-1、GPL-2+、public-domain | main | https://packages.ubuntu.com/noble/login | いいえ | 強いコピーレフト（GPL） |
| logsave | 1.47.0-2.4~exp1ubuntu4.1 | GPL-2、LGPL-2、BSD-3-Clause、Apache-2、ISC、GPL、MIT-US-export、Kazlib ほか | main | https://packages.ubuntu.com/noble/logsave | いいえ | 強いコピーレフト（GPL）。例外つき、弱いコピーレフト（LGPL） |
| mawk | 1.3.4.20240123-1build1 | GPL-2.0-only、X11、CC-BY-3.0 | main | https://packages.ubuntu.com/noble/mawk | いいえ | 強いコピーレフト（GPL） |
| media-types | 10.1.0 | ad-hoc | main | https://packages.ubuntu.com/noble/media-types | いいえ |  |
| mount | 2.39.3-9ubuntu6.7 | GPL-2+、GPL-2、GPL-3+、public-domain、BSD-4-clause、MIT、BSD-3-clause、BSLA ほか | main | https://packages.ubuntu.com/noble/mount | いいえ | 強いコピーレフト（GPL）、弱いコピーレフト（LGPL） |
| ncurses-base | 6.4+20240113-1ubuntu2.2 | MIT、X11、BSD-3-clause | main | https://packages.ubuntu.com/noble/ncurses-base | いいえ |  |
| ncurses-bin | 6.4+20240113-1ubuntu2.2 | MIT、X11、BSD-3-clause | main | https://packages.ubuntu.com/noble/ncurses-bin | いいえ |  |
| netbase | 6.4 | GPL-2 | main | https://packages.ubuntu.com/noble/netbase | いいえ | 強いコピーレフト（GPL） |
| openssl | 3.0.13-0ubuntu3.18 | Apache-2.0、Artistic、GPL-1+ | main | https://packages.ubuntu.com/noble/openssl | いいえ | 強いコピーレフト（GPL） |
| passwd | 1:4.13+dfsg1-4ubuntu3.2 | BSD-3-clause、GPL-1、GPL-2+、public-domain | main | https://packages.ubuntu.com/noble/passwd | いいえ | 強いコピーレフト（GPL） |
| perl-base | 5.38.2-3.2ubuntu0.7 | GPL-1+、Artistic、Expat、REGCOMP、GPL-3+-WITH-BISON-EXCEPTION、Unicode、BZIP、ZLIB ほか | main | https://packages.ubuntu.com/noble/perl-base | いいえ | 強いコピーレフト（GPL）、弱いコピーレフト（LGPL） |
| procps | 2:4.0.4-4ubuntu3.3 | LGPL-2.1+、LGPL-2.0+、GPL-2.0+ | main | https://packages.ubuntu.com/noble/procps | いいえ | 弱いコピーレフト（LGPL）、強いコピーレフト（GPL） |
| python3 | 3.12.3-0ubuntu2.1 | 本文から: PSF-2.0、GPL | main | https://packages.ubuntu.com/noble/python3 | いいえ | 強いコピーレフト（GPL） |
| python3-minimal | 3.12.3-0ubuntu2.1 | 本文から: PSF-2.0、GPL | main | https://packages.ubuntu.com/noble/python3-minimal | いいえ | 強いコピーレフト（GPL） |
| python3.12 | 3.12.3-1ubuntu0.18 | 本文から: PSF-2.0、GPL | main | https://packages.ubuntu.com/noble/python3.12 | いいえ | 強いコピーレフト（GPL） |
| python3.12-minimal | 3.12.3-1ubuntu0.18 | 本文から: PSF-2.0、GPL | main | https://packages.ubuntu.com/noble/python3.12-minimal | いいえ | 強いコピーレフト（GPL） |
| readline-common | 8.2-4build1 | GPL-3+、GPL-2+、GFDL-NIV-1.3+、ISC-no-attribution、GPL-3 | main | https://packages.ubuntu.com/noble/readline-common | いいえ | 強いコピーレフト（GPL） |
| sed | 4.9-2ubuntu0.24.04.1 | GPL-3+、X11、GFDL-NIV-1.3+、ISC、BSD-4-clause-UC、BSL-1、pcre | main | https://packages.ubuntu.com/noble/sed | いいえ | 強いコピーレフト（GPL） |
| sensible-utils | 0.0.22 | GPL-2+、All-permissive、configure、installsh、BSD-2-clause | main | https://packages.ubuntu.com/noble/sensible-utils | いいえ | 強いコピーレフト（GPL） |
| sysvinit-utils | 3.08-6ubuntu3 | GPL-2.0+、LGPL-2.1+、GPL-3.0、GPL-2.0 | main | https://packages.ubuntu.com/noble/sysvinit-utils | いいえ | 強いコピーレフト（GPL）、弱いコピーレフト（LGPL） |
| tar | 1.35+dfsg-3ubuntu0.5 | GPL-3+、LGPL-2.1+、LGPL-3+、GPL-2+ | main | https://packages.ubuntu.com/noble/tar | いいえ | 強いコピーレフト（GPL）。例外つき、弱いコピーレフト（LGPL） |
| tzdata | 2026f-0ubuntu0.24.04.1 | public-domain、ICU | main | https://packages.ubuntu.com/noble/tzdata | いいえ |  |
| ubuntu-keyring | 2023.11.28.1 | 本文から: GPL | main | https://packages.ubuntu.com/noble/ubuntu-keyring | いいえ | 強いコピーレフト（GPL） |
| unminimize | 0.2.1 | GPL-2.0+ | main | https://packages.ubuntu.com/noble/unminimize | いいえ | 強いコピーレフト（GPL） |
| util-linux | 2.39.3-9ubuntu6.7 | GPL-2+、GPL-2、GPL-3+、public-domain、BSD-4-clause、MIT、BSD-3-clause、BSLA ほか | main | https://packages.ubuntu.com/noble/util-linux | いいえ | 強いコピーレフト（GPL）、弱いコピーレフト（LGPL） |
| zlib1g | 1:1.3.dfsg-3.1ubuntu2.3 | Zlib | main | https://packages.ubuntu.com/noble/zlib1g | いいえ |  |

### copyright に「非商用」に類する語がある部品

copyright の本文に、非商用に限る語を含む行がある部品です。語があることは、使うことを非商用に限るという意味とは限りません。行を読んで確かめた結果は、[licenses.md](licenses.md)にあります。

| 部品 | 行 |
|---|---|
| debianutils | allowed only for non-commercial distribution and only if you |
| libselinux1 | non-commercially developed program that may contain "bugs" (as that |

## 部品に同梱された共有ライブラリ

Python の部品の wheel が、自分の中に同梱している共有ライブラリです。この道具は、共有ライブラリのライセンスを判定しません（名前だけを一覧にします）。配布するときは、ここにある部品を再評価します（[licenses.md](licenses.md)）。

| 部品 | 同梱の共有ライブラリ |
|---|---|
| av 19.0.2 | libSvtAv1Enc-cc8e453e.so.4.2.0、libXau-154567c4.so.6.0.0、libasound-c7818c60.so.2.0.0、libavcodec-d61378e8.so.63.1.102、libavdevice-c9c4901c.so.63.1.102、libavfilter-6a4661f8.so.12.1.102、libavformat-7f5186bf.so.63.1.102、libavutil-8f0ab4ee.so.61.1.102、libdav1d-0fe430b9.so.7.0.0、libdrm-b0291a67.so.2.4.0、libgmp-8c6c054f.so.10.5.0、libgnutls-e2125fb5.so.30.42.0、libhogweed-e2118ea2.so.7.0、libnettle-6eb03162.so.9.0、libopus-114e2b1a.so.0.11.1、libsharpyuv-48a062bd.so.0.1.2、libswresample-d0a74e06.so.7.1.102、libswscale-cd7831fd.so.10.1.102、libunistring-09f6121d.so.5.2.1、libvmaf-258f7447.so.3.2.0、libvpl-e4e9cae8.so.2.16、libvpx-e67815b1.so.12.1.0、libwebp-0c5118d0.so.7.2.0、libwebpmux-e1880640.so.3.1.2、libx264-d6533a8d.so.165、libx265-eebb7db1.so.217、libxcb-5ddf6756.so.1.1.0、libxcb-shape-7716c890.so.0.0.0、libxcb-shm-0be6dfbf.so.0.0.0、libxcb-xfixes-6de855b8.so.0.0.0 |
| ctranslate2 4.8.3 | libctranslate2-bdb19cbc.so.4.8.3、libgomp-e985bcbb.so.1.0.0 |
| llama_cpp_python 0.3.36 | libggml-base.so、libggml-base.so.0、libggml-base.so.0.25.3、libggml-cpu.so、libggml-cpu.so.0、libggml-cpu.so.0.25.3、libggml.so、libggml.so.0、libggml.so.0.25.3、libllama-common.so、libllama-common.so.0、libllama-common.so.0.5.0、libllama.so、libllama.so.0、libllama.so.0.5.0 |
| numpy 2.5.4 | libgfortran-83c28eba-468e71e5.so.5.0.0、libquadmath-2284e583-a9307bba.so.0.0.0、libscipy_openblas64_-f48b354e.so |
| torch 2.14.1+cpu | libaoti_custom_ops.so、libbackend_with_compiler.so、libc10.so、libgomp.so.1、libjitbackend_test.so、libshm.so、libtorch.so、libtorch_cpu.so、libtorch_global_deps.so、libtorch_python.so、libtorchbind_test.so |

## このイメージに入らない部品

`uv.lock` にあるが、このイメージ（Linux）には入らない版です（別の OS 用の版など）。`uv.lock` のマーカー（環境の条件）を通らないと届かない部品だけが、ここに載ります。マーカーなしで届くのにイメージに無い部品は、この表に載せず、`scripts/collect-licenses.sh` が終了コード 2 で止まります。

| 名前 | 版 | 入手先 | 外れる理由（`uv.lock` のマーカー） |
|---|---|---|---|
| colorama | 0.4.6 | https://pypi.org/project/colorama/0.4.6/ | sys_platform == 'win32' |
| httpx2-jsfetch | 1.0 | https://pypi.org/project/httpx2-jsfetch/1.0/ | sys_platform == 'emscripten' |
| torch | 2.14.1 | https://download.pytorch.org/whl/cpu/torch/ | sys_platform == 'darwin' |
