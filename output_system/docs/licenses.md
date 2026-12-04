# 部品と AI モデルのライセンス

出荷するイメージに入る部品（Python・画面・Ubuntu）と、3 つの AI モデルのライセンスを確かめた結果です。**非商用に限るライセンスのものは、見つかっていません。ただし、業務で使えるかどうかの確認は、利用者が行います。確認の結果は、まだ記録していません**（[確認の結果](#確認の結果)）。

AI は、法的な判断をしていません。配布元の表示と、ライセンスの条文を、出典の URL と原文の引用つきで並べました。確かめてほしい点は、[利用者に確認してほしいこと](#利用者に確認してほしいこと)にあります。

## 結論

確認日は 2026-12-04（JST）です。

| 確かめたこと | 結果 |
|---|---|
| 非商用に限るライセンスの部品 | 見つかっていません。名前の判定で、非商用に限るものは 0 件、確認できなかったものも 0 件です。ただし、判定の根拠は 3 通りあり、1 つの数字にまとめられません（下の内訳）。全件は [licenses-components.md](licenses-components.md) にあります |
| 非商用に限るライセンスの AI モデル | 配布元の表示では、なし（MIT・CC BY-SA 4.0・Apache 2.0）。ただし FuguMT は、作者が「研究用を目的に公開しています」と書いています。**業務で使えるかは、利用者の確認が要ります** |
| 利用者の確認 | 確認事項 5 件を用意しました。結果の欄は未記入です |
| 帰属表示（著作権表示とライセンス文）の同梱 | 足りない部分があったため、直しました。Python の部品 5 つのライセンス文を配布元から補い、画面の部品と AI モデルのライセンス文と NOTICE を、イメージへ同梱しました。アプリを起動して `http://localhost:3001/licenses/NOTICE.txt` を開くと読めます（[帰属表示](#帰属表示の同梱)） |
| 配布するとき | このアプリは、利用者が自分の業務で使うもので、配布しない前提です。配布するときに再評価が要る部品があります（[注意の要る部品](#注意の要る部品)） |

判定の根拠ごとの件数です（`scripts/collect-licenses.sh` の出力と同じ数で、テストが一覧と食い違いを見つけます）。

- 名前で判定した部品: Python 52・画面 6・Ubuntu 38
- 配布の区分 main を根拠にした部品: Ubuntu 70（ライセンスの名前だけでは判定できなかったもの）
- 判定していないもの（同梱された共有ライブラリ）: av 19.0.2（30 個）、ctranslate2 4.8.3（2 個）、llama_cpp_python 0.3.36（15 個）、numpy 2.5.4（3 個）、torch 2.14.1+cpu（11 個）
- ライセンスの本文は、読んでいません。copyright の本文に非商用に類する語がある 2 部品（`debianutils`・`libselinux1`）だけ、行の前後を読みました（[部品のライセンス](#部品のライセンス)）。

## AI モデル 3 つ

| 役割 | モデルの名前（`config/models.toml`） | 配布元と版 | ライセンス（配布元の表示） | 非商用に限るか（ライセンスの名前での判定） |
|---|---|---|---|---|
| 文字起こし | `whisper-small-en`（Whisper small.en。CTranslate2 形式） | https://huggingface.co/Systran/faster-whisper-small.en の版 `d1d751a5f8271d482d14ca55d9e2deeebbae577f`（SYSTRAN） | MIT（モデルカードの `license: mit`） | いいえ（名前が MIT） |
| 翻訳 | `fugumt-en-ja`（FuguMT 英語から日本語） | https://huggingface.co/staka/fugumt-en-ja の版 `fbb91252110cf97d90291eb808629ab0b10f7928`（作者 staka） | CC BY-SA 4.0（モデルカードの `license: cc-by-sa-4.0`） | 名前（CC BY-SA 4.0）は、非商用に限る種類ではない。ただし作者が「研究用を目的に公開しています」と書いている。**利用者の確認が要る** |
| 要約と質問 | `qwen3-4b-q4-k-m`（Qwen3-4B の 4 ビット GGUF） | https://huggingface.co/Qwen/Qwen3-4B-GGUF の版 `bc640142c66e1fdd12af0bd68f40445458f3869b`（Qwen） | Apache 2.0（モデルカードの `license: apache-2.0`。LICENSE のファイルあり） | いいえ（名前が Apache 2.0） |

3 つとも、アプリが起動のときに、配布元から入手します（[models.md](models.md)）。配布元の表示は、2026-12-04 に、版を固定した URL（`/raw/<版>/README.md`）と Hugging Face の API で確かめました。

### 文字起こし: Whisper small.en

- **配布元の表示**: SYSTRAN の配布のモデルカードの冒頭に `license: mit`。https://huggingface.co/Systran/faster-whisper-small.en/raw/d1d751a5f8271d482d14ca55d9e2deeebbae577f/README.md
- **変換したのは SYSTRAN**: 同じモデルカードに、"This repository contains the conversion of openai/whisper-small.en to the CTranslate2 model format." とあります。元のモデルは OpenAI のものです。
- **LICENSE のファイルが無い**: この配布元の版のファイルは、`.gitattributes`・`README.md`・`config.json`・`model.bin`・`tokenizer.json`・`vocabulary.txt` です（https://huggingface.co/api/models/Systran/faster-whisper-small.en/revision/d1d751a5f8271d482d14ca55d9e2deeebbae577f）。
- **元のモデルの表示が分かれる**:
  - OpenAI の Hugging Face のモデルカード（https://huggingface.co/openai/whisper-small.en、版 `e8727524f962ee844a7319d92be39ac1bd25655a`）は、`license: apache-2.0`。
  - OpenAI の GitHub の README（https://github.com/openai/whisper）は、"Whisper's code and model weights are released under the MIT License. See LICENSE for further details."。LICENSE は "MIT License / Copyright (c) 2022 OpenAI"。
- **文面の事実**: MIT の LICENSE の許諾は "to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software" で、文面に非商用に限る条件の記述がありません（`licenses/models/whisper-LICENSE.txt`）。Apache 2.0 も、許諾の文面に非商用に限る条件の記述がありません（下の Qwen3-4B の引用）。
- **確認が要ること**: 表示が MIT と Apache 2.0 に分かれていること。SYSTRAN の配布を公式の配布元として扱ってよいか（`config/models.toml` の冒頭にある、従来からの確認事項）。→ [確認事項 2](#利用者に確認してほしいこと)

### 翻訳: FuguMT

- **配布元の表示**: Hugging Face のモデルカードの冒頭に `license: cc-by-sa-4.0`。本文に、ライセンスの説明はありません。LICENSE のファイルも無く、ファイルは `.gitattributes`・`README.md`・`config.json`・`generation_config.json`・`pytorch_model.bin`・`source.spm`・`special_tokens_map.json`・`target.spm`・`tokenizer_config.json`・`vocab.json` です。https://huggingface.co/staka/fugumt-en-ja/raw/fbb91252110cf97d90291eb808629ab0b10f7928/README.md
- **作者のページの記載**（GitHub の README の「謝辞・ライセンス」の節。https://github.com/s-taka/fugumt 、master。この README の最後の更新は 2021-02-28）。原文のまま引用します。
  - 「「FuguMT model ver.202011.1」のライセンスは CC BY-SA 4.0 です。fine tuningを行う場合も本モデルのライセンスに従った取扱いをお願いいたします。（zipファイル内のreadmeもご確認ください。）」（原文は、CC BY-SA 4.0 に https://creativecommons.org/licenses/by-sa/4.0/deed.ja のリンクが付いています）
  - 「本モデルは研究用を目的に公開しています。」「作者（Satoshi Takahashi）は本モデルの動作を保証せず、本モデルを使用して発生したあらゆる結果について一切の責任を負いません。」
  - 同じ節の前の段落に、「本ソフトウェアは研究用を目的に公開しています。」「本ソフトウェア（Code）はMIT-Licenseです。」（作者が公開した翻訳環境のソフトウェアについての記載）
  - 「※ 出典を書く際はBlogのURL記載またはリンクをお願いします。 https://staka.jp/wordpress/」
  - 「モデル作成では上記ソフトウェアに加え、下記のデータセット・ソフトウェアを使用しています。」として、学習に使ったデータの一覧があります。CC BY-SA 4.0（JESC・JSNLI）、CC BY-SA 3.0（京都フリー翻訳タスク）、CC BY 2.0 FR（Tanaka Corpus・Tatoeba）、WikiMatrix（Creative Commons Attribution-ShareAlike license）、CCAligned（"No claims of intellectual property are made on the work of preparation of the corpus."）。
  - 同じ節の最後に、「※ FuguMT model ver.202011.1ではTatoeba、CCAlignedは使用しておらず、ver.202101.1以降のモデルで使用予定です。」とあります（原文）。上の学習データの一覧は、モデルの版によって、使ったデータが違うことを示します。**アプリが入手する Hugging Face の配布物（版 `fbb91252110cf97d90291eb808629ab0b10f7928`、最終更新 2023-08-15）が、ver.202011.1 なのか、ver.202101.1 以降なのかは、確かめていません。** 配布物と作者の README の版の対応は、README から読み取れませんでした。
- **CC BY-SA 4.0 の要約が書いていること**: Creative Commons の要約（https://creativecommons.org/licenses/by-sa/4.0/deed.en）は、"Share — copy and redistribute the material in any medium or format for any purpose, even commercially. Adapt — remix, transform, and build upon the material for any purpose, even commercially." と書いています。同じ要約は、"This deed highlights only some of the key features and terms of the actual license. It is not a license and has no legal value." とも書いています。
- **条文の言い回し**（https://creativecommons.org/licenses/by-sa/4.0/legalcode.en 。第 3 条 (a)(1) と (b) の条件は、"If You Share" の場合の条件です）。
  - 第 1 条 Share: "Share means to provide material to the public by any means or process that requires permission under the Licensed Rights, such as reproduction, public display, public performance, distribution, dissemination, communication, or importation, and to make material available to the public including in ways that members of the public may access the material from a place and at a time individually chosen by them."
  - 第 1 条 Adapted Material: "Adapted Material means material subject to Copyright and Similar Rights that is derived from or based upon the Licensed Material and in which the Licensed Material is translated, altered, arranged, transformed, or otherwise modified in a manner requiring permission under the Copyright and Similar Rights held by the Licensor."
  - 第 2 条 (a)(4): "Media and formats; technical modifications allowed. The Licensor authorizes You to exercise the Licensed Rights in all media and formats whether now known or hereafter created, and to make technical modifications necessary to do so. … For purposes of this Public License, simply making modifications authorized by this Section 2(a)(4) never produces Adapted Material."
  - 第 3 条 (a)(1): "If You Share the Licensed Material (including in modified form), You must: … indicate if You modified the Licensed Material and retain an indication of any previous modifications; and indicate the Licensed Material is licensed under this Public License, and include the text of, or the URI or hyperlink to, this Public License."
  - 第 3 条 (b): "In addition to the conditions in Section 3(a), if You Share Adapted Material You produce, the following conditions also apply. The Adapter's License You apply must be a Creative Commons license with the same License Elements, this version or later, or a BY-SA Compatible License."
- **このアプリの使い方**（事実）: モデルは、起動のときに配布元から入手し、PC の名前付きボリューム（モデル置き場）に置きます。入手したあと、CTranslate2 の形式へ変換し、8 ビット整数へ量子化します（[models.md](models.md)）。変換後のファイルは、PC の中だけにあり、配布していません。翻訳の出力（字幕）は、会議の記録として PC の中に保存します。
- **使えないと分かった場合の代わり**: [translation_alternatives.md](../config/translation_alternatives.md) に、業務で使えるライセンスの候補（ElanMT-BT・OPUS-MT en-jap・M2M100 418M）があります。
- **確認していないこと**: 作者のページが「zipファイル内のreadmeもご確認ください」と書く zip（`FuguMT_ver.202011.1.zip`）は、取得していません。Hugging Face の配布物が、この zip の版と同じかも、確かめていません。
- **確認が要ること**: → [確認事項 1](#利用者に確認してほしいこと)

### 要約と質問: Qwen3-4B

- **配布元の表示**: モデルカードの冒頭に `license: apache-2.0` と `license_link: https://huggingface.co/Qwen/Qwen3-4B-GGUF/blob/main/LICENSE`。リポジトリに LICENSE のファイルがあります。https://huggingface.co/Qwen/Qwen3-4B-GGUF/raw/bc640142c66e1fdd12af0bd68f40445458f3869b/README.md
- **LICENSE の内容**: Apache License 2.0。末尾に "Copyright 2025 Alibaba Cloud"。許諾（第 2 条）は、"a perpetual, worldwide, non-exclusive, no-charge, royalty-free, irrevocable copyright license to reproduce, prepare Derivative Works of, publicly display, publicly perform, sublicense, and distribute the Work and such Derivative Works in Source or Object form." で、文面に非商用に限る条件の記述がありません（`licenses/models/qwen3-4b-LICENSE.txt`）。
- **このアプリの使い方**: `Qwen3-4B-Q4_K_M.gguf` だけを入手し、変更せずに使います。LICENSE は入手しないため、ライセンス文を `licenses/models/` に同梱しました。
- **確認が要ること**: → [確認事項 3](#利用者に確認してほしいこと)

## 部品のライセンス

イメージに入る部品を、メタデータから機械的に集めて、ライセンスの名前から「非商用に限るか」を判定しました。判定は、名前が既知の業務で使える種類（MIT・BSD・Apache 2.0・ISC・PSF・MPL・GPL・LGPL など）に当たり、非商用に限る語（NC・Non-Commercial・research only など）を含まないことです。ライセンスの本文は読んでいません。全件の表は [licenses-components.md](licenses-components.md) にあります。

| 区分 | 件数 | 集め方 | 判定の根拠と件数 |
|---|---|---|---|
| Python | 52（サーバーの環境 16・変換の環境 14・両方 22） | イメージの 2 つの環境（`/opt/venv`・`/opt/conversion-venv`）に導入された部品の METADATA | 名前で判定: 52。非商用に限る 0・確認できない 0 |
| 画面（npm の本番の依存） | 6 | `frontend/package-lock.json`（開発用と、開発用で省略できる peer 依存を除いた部品の `license`）。ビルドに取り込まれたのは 4 つ（react・react-dom・react-router・scheduler）。ほか 2 つ（cookie-es・@remix-run/route-pattern）は、ビルドが書き出したライセンス文の一覧に出ないため、取り込まれていません | 名前で判定: 6。非商用に限る 0・確認できない 0 |
| Ubuntu 24.04 | 108（すべて配布の区分が main） | イメージの dpkg の状態と、各部品の copyright | 名前で判定: 38。配布の区分 main を根拠: 70。非商用に限る 0・確認できない 0 |

- Python の部品のライセンスの名前は、すべて、許諾が広い種類（MIT・BSD・Apache 2.0・ISC・PSF など）か、弱いコピーレフトの MPL-2.0（tqdm）です。**この判定は、部品のライセンスの名前についてです。wheel が同梱する共有ライブラリは判定していません**（av・ctranslate2・llama_cpp_python・numpy・torch。[注意の要る部品](#注意の要る部品)）。
- Ubuntu の部品のうち 70 件は、copyright のライセンスの名前が Debian 独自の書き方で、名前だけでは判定できませんでした。そのため、**配布の区分が main であること**を根拠にしました。Ubuntu のページは、main を "free and open-source applications that are free software, can be freely redistributed and are fully supported by Canonical" と説明しています（https://wiki.ubuntu.com/Repositories ）。イメージの dpkg の状態で、108 件の `Section` に区分の接頭辞（`universe/` など）が付くものは 0 件でした（Ubuntu の配布の索引は、main 以外に接頭辞を付けます。`http://archive.ubuntu.com/ubuntu/dists/noble/universe/binary-amd64/Packages.gz` の `Section: universe/games` などで確かめました）。それでも、名前に非商用に限る語があれば「はい」にします。
- ライセンスの名前に GPL を含む Ubuntu の部品が 78 件あります（bash・coreutils など）。システムの道具として入っており、アプリは改変も、結び付けもしません。配布するときの扱いは、利用者が確認します（[確認事項 4](#利用者に確認してほしいこと)）。
- **copyright に「非商用」に類する語がある部品は、行を読んで確かめました**（道具が、本文の行を一覧にします。[licenses-components.md](licenses-components.md)）。読んだ行の記録は、道具の `REVIEWED_NONCOMMERCIAL_LINES` にあり、記録に無い行を持つ部品が現れると、`check` が「要確認」にして終了コード 1 になります。
  - `debianutils`: SMAIL-GPL の第 3 条 (c) の括弧書きに、"This alternative is allowed only for non-commercial distribution and only if you received the program in object code or executable form alone." とあります。ソースコードの入手先を案内して済ませる方法を、配布が非商用で、自分がバイナリだけを受け取った場合に限る、という意味に読めます。部品を使うことを非商用に限る記述には読めません。
  - `libselinux1`: public-domain の部分の免責の文に、"You agree that this software is a non-commercially developed program that may contain "bugs"" とあります。ソフトウェアが非商用で開発されたものだという説明に読めます。使うことを非商用に限る記述には読めません。
  - どちらも、AI が行の前後を読んだ結果です。法的な判断ではありません。

## 注意の要る部品

配布しない前提（利用者が自分の業務で、自分の PC だけで使う）のとき、次の部品の義務が働くかは、利用者が確認します（[確認事項 4](#利用者に確認してほしいこと)）。バックログ作成時の確認では、av の FFmpeg について「配布しない前提では義務は通常生じない」と書かれています。**配布するとき（イメージや変換後のモデルを、自分以外へ渡すとき）は、再評価が要ります。**

| 部品 | 分かったこと（事実） | 配布するとき（利用者が判断する点） |
|---|---|---|
| av 19.0.2（PyAV） | wheel の `av.libs/` に、共有ライブラリ 30 個を同梱しています。FFmpeg（libavcodec・libavformat など）のほか、libx264・libx265・libgnutls・libgmp・libnettle・libhogweed・libunistring などです。同梱の FFmpeg は 9.0.2 で、FFmpeg 自身が出すライセンスの表示（`avutil_license()`）は "LGPL version 3 or later"。ビルドの設定（`avutil_configuration()`）に `--enable-version3`・`--enable-libx264`・`--enable-libx265` があり、`--enable-gpl` はありません（イメージの中で、2026-12-04 に確かめた）。libx264 と libx265 は、上流の公開元が GNU GPL で公開しています（https://www.videolan.org/developers/x264.html の "released under the terms of the GNU GPL"、https://github.com/videolan/x265 の readme.rst の "x265 is free to use under the GNU GPL"。商用ライセンスの案内も併記）。PyAV の側は、同梱の FFmpeg が libx264・libx265 を有効にしたことを書いています（https://github.com/PyAV-Org/pyav-ffmpeg の README）。wheel のライセンス文は、PyAV 自身の BSD-3-Clause だけで、FFmpeg・libx264・libx265 のライセンス文は入っていません。faster-whisper が `faster_whisper/audio.py` の 15 行目で `import av` します。アプリは音声の復号（av）を使わず、PCM を直接渡します（[vulnerabilities.md](vulnerabilities.md) の 2026-11-27 の記録） | 再評価。GPL・LGPL の部品を含む可能性があり、ライセンス文の同梱と、ソースの提供などが論点になります |
| ctranslate2 4.8.3 | wheel の `ctranslate2.libs/` に、libgomp（GCC の OpenMP の実行時ライブラリ）を同梱しています。GCC の libgomp は、Ubuntu の `gcc-14-base` の copyright が "licensed under the terms of the GNU General Public License (v3 or later) with version 3.1 of the GCC Runtime Library Exception" と書く部品の 1 つです。同梱の複製の GCC の版は、確かめていません。wheel にライセンス文が無いため、CTranslate2 の LICENSE（MIT）を補いました | 再評価（GCC Runtime Library Exception の条件） |
| tqdm 4.70.1 | MPL-2.0 AND MIT。弱いコピーレフトです。アプリは改変せず、配布もしません | 再評価（MPL-2.0 の条件） |
| numpy 2.5.4 | wheel の `numpy.libs/` に、OpenBLAS（libscipy_openblas64_）・libgfortran・libquadmath を同梱しています。numpy の LICENSE（17 ファイル）に、これらのライセンスが含まれます | 再評価（libgfortran・libquadmath は GCC の部品） |
| torch 2.14.1+cpu（CPU 版） | wheel の `torch/lib/libgomp.so.1` に、GCC の OpenMP の実行時ライブラリ（libgomp）を同梱しています（`torch/lib` の共有ライブラリ 11 個の 1 つ。ほかは libtorch など PyTorch 自身のもの）。ctranslate2 の libgomp と同じ GCC の部品ですが、同梱の複製の GCC の版は確かめていません。torch の wheel のライセンス文は 86 ファイルで、libgomp のライセンス文が含まれるかは確かめていません | 再評価（GCC Runtime Library Exception の条件） |
| llama-cpp-python 0.3.36 | イメージの中で、ソースから組み立てます。組み立てた共有ライブラリ（libllama・libggml）は llama.cpp（MIT）です。wheel のライセンス文は、llama-cpp-python 自身の分だけだったため、llama.cpp の LICENSE（コミット `0c1e57098bba43ac29e6e3b677cdceebdd22334f`）を補いました | ライセンス文は同梱した。MIT がほかに求める条件の有無は、配布するときに利用者が確認する |
| Ubuntu 24.04 の部品 | GPL・LGPL の部品が多数あります（bash・coreutils・libc6・libstdc++6 など）。アプリは、これらを改変せず、結び付けもしません | イメージを渡すときの、各部品のソースの提供などの扱い（再評価） |
| certifi（MPL-2.0） | `uv.lock` にはありますが、出荷する 2 つの環境には入りません（pip-audit の道具の依存で、イメージにも開発環境の `uv sync` にも入らない）。社内のネットワークの証明書は、certifi の `cacert.pem` を書き換えず、Ubuntu の証明書の保管先（`update-ca-certificates`）と、環境変数（`SSL_CERT_FILE`・`SSL_CERT_DIR`）で渡しています（`Dockerfile`） | 出荷物に入っていない、という事実だけを記録した。入るようになったら、再評価する |
| Docker Engine（利用者の PC） | イメージの外にあります。Docker 社のページは、"Apache License, Version 2.0." と書き、別の文で "Commercial use of Docker Engine obtained via Docker Desktop within larger enterprises (exceeding 250 employees OR with annual revenue surpassing $10 million USD), requires a paid subscription." と書いています（https://docs.docker.com/engine/ の Licensing）。バックログを作ったときの確認では、利用者の PC は、WSL2 の Ubuntu 上の Docker Engine（`docker info` の OperatingSystem が "Ubuntu 24.04 LTS"）で、Docker Desktop ではありません | → [確認事項 5](#利用者に確認してほしいこと) |

同梱の共有ライブラリを拾う範囲: 道具は、wheel の `<名前>.libs/` と、`lib/` という名前のフォルダー（`torch/lib`・`llama_cpp/lib`・site-packages 直下の `lib`）の下にある、`.so` または `.so.<版>` で終わるファイルを拾います。パッケージ自身の拡張モジュール（`_ext.cpython-312-x86_64-linux-gnu.so` のように、`lib/` の外にあるもの）は、拾いません。この範囲の外にある共有ライブラリは、拾えていません。拾った共有ライブラリは、名前を一覧にするだけで、ライセンスは判定していません（[licenses-components.md](licenses-components.md) の「部品に同梱された共有ライブラリ」）。

## 帰属表示の同梱

MIT・BSD・Apache 2.0 などは、ソフトウェアを渡すときに、著作権表示とライセンス文を付けることを求めます。CC BY-SA 4.0 は、出典・ライセンスの表示・改変の表示を求めます。配布しない前提のとき、これらの義務が働くかは、利用者が確認します（[確認事項 4](#利用者に確認してほしいこと)）。**足りない所は、見つけて直しました。**

| 対象 | 確かめた結果 | 直したこと |
|---|---|---|
| Python の部品 | 52 のうち、ctranslate2・flatbuffers・sentencepiece・tokenizers の 4 つは、wheel にライセンス文のファイルがありません。llama-cpp-python は、自分のライセンス文だけがあり、組み立てた llama.cpp のライセンス文がありません。ほかの部品には、wheel の `dist-info` の中にライセンス文があります | 5 つのライセンス文を、配布元の同じ版（タグ・コミット）から補い、`licenses/supplement/` に置きました。出どころ（取得元の URL・取得日・SHA-256）は、同じフォルダーの `SOURCE.txt` にあります。ビルドが、ライセンス文の無い部品を見つけたら失敗します（`bundle --strict`） |
| 画面の部品 | ビルドしたスクリプト（`dist/assets/*.js`）に、`@license` のコメントがありません。react などの MIT の表示が、成果物に残りません | Vite の `build.license` で、取り込んだ 4 つの部品のライセンス文を `licenses/frontend.txt` に書き出します |
| AI モデル | Systran の配布と FuguMT の配布に、LICENSE のファイルがありません。Qwen3-4B は、LICENSE を入手しません。音声の区切りの検出モデル（Silero VAD。MIT）が、faster-whisper の wheel に同梱されていますが、ライセンス文はありません | NOTICE に、作者・ライセンス・配布元の URL と版・変更したこと・作者の出典の依頼を書きました。OpenAI の Whisper・Qwen3-4B・Silero VAD のライセンス文を `licenses/models/` に置きました。CC BY-SA 4.0 は、ライセンスの文面の代わりに URL を示してよい（第 3 条 (a)(2)）ため、文面は同梱せず、URL を NOTICE に書きました |
| Ubuntu の部品 | 108 件すべてに、`/usr/share/doc/<名前>/copyright` があります | そのまま |
| FFmpeg など（av の wheel） | ライセンス文が入っていません | NOTICE に書き、配布するときの再評価の対象にしました（上の表） |

同梱の形:

- リポジトリ: `output_system/NOTICE`（表示のまとめ）、`output_system/licenses/`（モデルと補うライセンス文）。
- イメージ: `/app/static/licenses/`。アプリサーバーが、画面のファイルと同じ仕組みで、`/licenses/` として配ります。
  - `http://localhost:3001/licenses/NOTICE.txt`
  - `http://localhost:3001/licenses/README.txt`（この場所の案内）
  - `http://localhost:3001/licenses/frontend.txt`
  - `http://localhost:3001/licenses/python/INDEX.txt`（部品ごとのライセンス文のファイルの場所）
  - `http://localhost:3001/licenses/models/SOURCES.txt`
- 拡張子が `.txt` でないファイルは、ブラウザーが表示せずに保存を始めるため、同梱のときに、名前の最後に `.txt` を足します（`LICENSE` → `LICENSE.txt`）。
- **画面にリンクを置いていません。** 基本設計書の画面共通の枠が、ヘッダに操作のボタンもリンクも置かず、フッタも置かないと定めているためです（[screen.md](../../ai_generated/basic_design/screen.md) の「画面共通の枠」）。画面にリンクを置く場合は、設計の変更になります。

## 利用者に確認してほしいこと

次の 5 件を、社内の規程に沿って確認してください。法的な判断は、AI が行いません。結果は、下の[確認の結果](#確認の結果)に書き込んでください。

**1. FuguMT（翻訳モデル）を、業務で使ってよいか。**（いちばん大事な確認です）

根拠は、[FuguMT](#翻訳-fugumt)の節にあります。社内の法務・知財部門へ、次を確認してください。

- (a) 作者の「本モデルは研究用を目的に公開しています。」は、CC BY-SA 4.0 に加えた使い方の制限か、公開の目的の説明にとどまるか。必要なら、作者へ問い合わせます（作者のページ: https://github.com/s-taka/fugumt 、ブログ: https://staka.jp/wordpress/ 。AI は、作者へ連絡しません）。
- (b) このアプリの使い方は、CC BY-SA 4.0 の条件（出典・ライセンスの表示・改変の表示・同じライセンスでの共有）が働く「共有（Share）」に当たらない、という理解でよいか。このアプリは、モデルを配布せず、利用者の PC の中で、変換して使うだけです。変換後のモデルや、モデルを入れたイメージを、同僚へ渡す・共有フォルダーに置く場合は、当たるか。
- (c) モデルの変換（CTranslate2 の形式への変換と、8 ビット整数への量子化）は、条文の「技術的な改変」（第 2 条 (a)(4)）か、改変物（Adapted Material）か。
- (d) 翻訳の出力（字幕。要約の元になる日本語）には、CC BY-SA 4.0 が及ぶか。
- (e) 作者が挙げる学習データの CC BY-SA などのライセンス（JESC・JSNLI・京都フリー翻訳タスク・WikiMatrix）や、作者が参照を促す zip の中の readme に、使う側への追加の条件があるか。アプリが入手する配布物が、作者の言う ver.202011.1 なのか ver.202101.1 以降なのか（上の「確認していないこと」）を、作者へ確かめる必要があるか。

使えないと分かった場合は、[translation_alternatives.md](../config/translation_alternatives.md) の候補から選び、`config/models.toml` を書き替えます。

**2. Whisper small.en（文字起こしモデル）を、業務で使ってよいか。**

- (a) 配布元の表示が分かれています。SYSTRAN の配布は MIT、OpenAI の GitHub の README は MIT、OpenAI の Hugging Face のモデルカードは Apache 2.0 です。どちらの種類でも、業務で使えるか。
- (b) 文字起こしモデルの CTranslate2 形式は、OpenAI ではなく、faster-whisper の開発元の SYSTRAN が変換して配布しています。これを、要件の「公式の配布元」として扱ってよいか（`config/models.toml` の冒頭に書いた、従来からの確認事項です。別の案は、OpenAI の配布物から自前で変換することです）。

**3. Qwen3-4B（要約と質問のモデル）を、業務で使ってよいか。** 配布元の表示は Apache 2.0 です。LICENSE の文面に、非商用に限る条件の記述はありません。社内の規程に沿うか、確認してください。

**4. 「配布しない」という前提で、よいか。** このアプリは、利用者が自分の業務で、自分の PC だけで使い、自分以外へ配布しない前提です。次の場合が、配布に当たるかを確認してください。同僚の PC へ入れる、イメージや変換後のモデルを共有フォルダーに置く、社外へ渡す。配布に当たる場合は、[注意の要る部品](#注意の要る部品)の再評価が要ります（FFmpeg と libx264・libx265 の GPL・LGPL、libgomp、MPL-2.0 の tqdm、Ubuntu の GPL・LGPL の部品、FuguMT の CC BY-SA 4.0）。

**5. Docker Desktop が入っていないか。** バックログ作成時は、利用者の PC の Docker は、WSL2 上の Ubuntu で動く Docker Engine（Apache 2.0）でした（記録による）。現在も Docker Desktop が入っていないかを確認してください。Docker 社は、大きな企業が Docker Desktop 経由で Docker Engine を商用に使う場合に、有償の契約を求めています（根拠は[注意の要る部品](#注意の要る部品)の表）。

## 確認の結果

利用者が書き込みます。確認が済むまで、「（未記入）」のままにします。

| 番号 | 確認事項 | 確認した人 | 確認日 | 結果（使える／条件つきで使える／使えない） | 条件・メモ |
|---|---|---|---|---|---|
| 1 | FuguMT（翻訳モデル）の業務での利用 | （未記入） | （未記入） | （未記入） | （未記入） |
| 2 | Whisper small.en（文字起こしモデル）の業務での利用と、SYSTRAN の配布の扱い | （未記入） | （未記入） | （未記入） | （未記入） |
| 3 | Qwen3-4B（要約と質問のモデル）の業務での利用 | （未記入） | （未記入） | （未記入） | （未記入） |
| 4 | 「配布しない」という前提と、配布に当たる場合 | （未記入） | （未記入） | （未記入） | （未記入） |
| 5 | Docker Desktop を使っていないこと | （未記入） | （未記入） | （未記入） | （未記入） |

## 一覧の更新

依存の版や AI モデルを変えたとき、イメージを作り直したときに、次を行います。

1. イメージを作り直します（[operations.md](operations.md)の「更新」）。ビルドの `bundle --strict` が、ライセンス文の無い部品を見つけたら失敗します。失敗したら、その部品のライセンス文を配布元の同じ版から取得して、`licenses/supplement/<部品の名前>/` に置き、同じフォルダーの `SOURCE.txt` に取得元の URL・取得日・SHA-256 を書きます（既存の `SOURCE.txt` の形に合わせます）。
2. 全件の一覧を作り直します。`output_system/` で、次を実行します。作り直したイメージの中の部品を読みます。道具は、記録と AI モデルの名前付きボリュームをつなぎません（`docker compose run` に、置き場ごとの空の匿名ボリュームを重ねます。匿名ボリュームは、終了とともに消えます）。

   ```bash
   scripts/collect-licenses.sh           # docs/licenses-components.md を作り直す
   scripts/collect-licenses.sh --check   # 書き換えずに、非商用に限る部品と、確認できない部品が無いかだけを調べる
   ```

   | 終了コード | 意味 |
   |---|---|
   | 0 | 非商用に限るライセンスの部品も、確認できない部品も、要確認の部品も無い |
   | 1 | どれかがある。出力に、種類（非商用に限る・未確認・要確認）と、部品の名前とライセンスの表記が出る。「非商用に限る」は、配布元の表示を確かめて、利用者へ報告します。「未確認」は、ライセンスの名前を配布元で確かめ、業務で使える種類なら、`scripts/license_inventory.py` の `_KNOWN_FREE` に足します。「要確認」は、copyright の本文で、非商用に類する語を含む行の前後を読み、結果をこの文書の[部品のライセンス](#部品のライセンス)と、道具の `REVIEWED_NONCOMMERCIAL_LINES` に足します |
   | 2 | 集められなかった（イメージが無い・docker の失敗）。または、`uv.lock` の部品が、マーカー（環境の条件）以外の理由でイメージに入っていない（一覧がイメージの中身を映していない。一覧は作りません） |

3. AI モデルの定義（`config/models.toml`）を変えたときは、この文書の「AI モデル 3 つ」と、`NOTICE` と、`licenses/models/` も直します。テストが、定義とこの文書の食い違いを見つけます。
4. テストを流します。

   ```bash
   cd backend && uv run pytest test/deployment/test_licenses_doc.py test/operations_tools/test_license_inventory.py --no-cov
   ```

   一覧が `uv.lock`・`package-lock.json` と食い違うと、`test_licenses_doc.py` が失敗します（依存を上げたのに、一覧を作り直していない状態）。copyright に非商用に類する語がある部品が増えたときは、この文書の[部品のライセンス](#部品のライセンス)に、行を読んだ結果を足します。

既知の脆弱性の確認は、別の手順です（[operations.md](operations.md)の「部品と AI モデルの版の固定と、脆弱性の確認」）。

## 確かめたこと

2026-12-04 に、次を確かめました。

- ライセンスの一覧の道具のテスト（`test/operations_tools/test_license_inventory.py`）と、一覧と帰属表示のテスト（`test/deployment/test_licenses_doc.py`・`test/deployment/test_license_files_served.py`）が通ること。
- 作り直したイメージで、`scripts/collect-licenses.sh` が終了コード 0 で終わること（非商用に限る 0 件・確認できない 0 件・要確認 0 件。`uv.lock` の部品が、マーカー以外の理由でイメージに無いものも 0 件）。
- イメージのビルドで、ライセンス文を集める段（`bundle --strict`）が成功し、Python の部品 52 件のライセンス文（補う文 5 件を含む）を集めること。
- 起動したコンテナが、`/licenses/` の下のファイルを、`text/plain; charset=utf-8` で配ること（セキュリティのヘッダーも付く）。
- 集める道具が、`docker compose run` に空の匿名ボリュームを重ねて、記録と AI モデルの名前付きボリュームをつながないこと（中身が空になることと、名前付きボリュームが増減しないことを、実行して確かめた）。

確かめていないこと:

- ライセンスの本文は、部品ごとに読んでいません（名前で判定しました）。
- 共有ライブラリのライセンスは、判定していません。拾う範囲の外にある共有ライブラリは、拾えていません。
- Hugging Face と GitHub の記載は、2026-12-04 の時点のものです。配布元が後で変えた場合は、反映されません。
- 利用者の PC（Windows）での確認は、していません。
