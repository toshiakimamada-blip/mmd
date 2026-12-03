# 見本の音声

性能の測定（字幕の遅れ・作成時間・メモリ）と、要約・質問の見本に使う、英語の音声の置き場です。

**このリポジトリは公開されているため、見本の音声（WAV）は置きません。** 取得と切り出しの手順だけを置きます（「[見本の作り方](#見本の作り方取得と切り出しの手順)」）。作った WAV は、`.gitignore` で追跡から外しています。

| ファイル | 内容 |
|---|---|
| `nasa-podcast-ep180-excerpt.wav` | 見本の音声。NASA のポッドキャストの一部（6 分 2 秒）。**リポジトリには置きません。** 「見本の作り方」の手順で、各自が手元に作ります |
| `convert_sample.py` | 元の音声から見本を切り出して、16kHz・モノラルの WAV にする変換の手順 |
| `make_long_audio.py` | 見本をつないで、2 時間分などの長い音声を作る |
| `make_long_subtitles.py` | 見本の字幕をくり返して、2 時間分などの長い字幕を作る |
| `nasa-podcast-ep180-excerpt.subtitles.jsonl` | 見本の音声から、通訳エンジンが作った字幕 116 件（英語の原文・日本語訳・段ごとの時間）。実時間で流した測定の出力そのもの。生成エンジンの測定の入力になる |

## 見本の音声

### 中身

| 項目 | 値 |
|---|---|
| 題名 | Houston We Have a Podcast, Episode 180 "Artemis Mission Management" |
| 話者 | 2 人。聞き手が Gary Jordan（NASA ジョンソン宇宙センターのポッドキャストの司会）、答える人が Mike Sarafin（Artemis の計画の責任者） |
| 話題 | 月へ向かう Artemis 計画の、運用の進め方と、リスクの考え方。専門用語（mission、flight test、risk profile など）が出る |
| 切り出した範囲 | 元の音声の 93.8 秒から 456.0 秒まで（362.2 秒 = 6 分 2 秒）。導入のあいさつと音楽を含まない |
| 形式 | 16kHz・モノラル・16 ビットの PCM の WAV。11,590,444 バイト |
| SHA-256 | `dc4e2db4086f67f3745fce793cdaac2ea5393eeb5a5022dbb421be30eb09feb8`（「見本の作り方」の手順で、PyAV 19.0.2 で作ったときの値） |

選んだ理由は、会議の話し方に近いためです。2 人が質問と答えをやり取りし、専門用語が出ます。権利の面で、使える音声であることも確かめました（次の節）。

実際の会議とは、次の点が違います。見本の値は、実際に使う状態の測定（利用者が PC で流す音声）の代わりにはなりません。

- 話者は 2 人で、声が重なる場面がほとんどありません
- Teams を通した音質ではありません
- 社内の専門用語や、固有名詞（人名・製品名）は含みません

実際の会議に近い音声（複数の話者・社内の専門用語・Teams を通した音質）を用意できる場合は、この見本の代わりに使って、測り直してください。

### 出典とライセンス

| 項目 | 内容 |
|---|---|
| 取得元 | Wikimedia Commons のファイル `NASA podcast Episode 180 Artemis Mission Management.mp3` |
| 取得元の URL | https://commons.wikimedia.org/wiki/File:NASA_podcast_Episode_180_Artemis_Mission_Management.mp3 |
| ファイルの URL | https://upload.wikimedia.org/wikipedia/commons/f/f5/NASA_podcast_Episode_180_Artemis_Mission_Management.mp3 |
| 元の配布元 | NASA の画像・映像ライブラリ https://images.nasa.gov/details-Ep180_Artemis%20Mission%20Management |
| 作者 | NASA（ジョンソン宇宙センター）。Commons の作者欄は「NASA/Gary Jordan (Host)」 |
| 収録・公開 | 2020 年 12 月 15 日に収録、2021 年 1 月 29 日に公開 |
| 取得日 | 2026 年 12 月 1 日 |
| 取得したファイル | 65,649,712 バイト、69 分 25 秒。SHA-256 `fcf02e19bd80fdcc0f809d9232292ac5fa048f338d78058c485d176621026302`（リポジトリには入れていない） |
| ライセンス | パブリックドメイン（米国）。Commons のライセンス欄は「This file is in the public domain in the United States because it was solely created by NASA.」（ライセンスの名前は `PD-USGov`） |
| 根拠 | NASA の画像・映像の利用指針は、NASA の内容は「generally are not subject to copyright in the United States」と書いています。https://www.nasa.gov/nasa-brand-center/images-and-media/ |

### 使い方の範囲

- **米国では、パブリックドメインです。** 根拠は 2 つです。Commons のライセンス欄が、この音声を「NASA だけが作った」著作物として、米国のパブリックドメインにしています。NASA の利用指針も、NASA の内容は米国で著作権の対象に「generally are not」としています（上の表）
- **日本での扱いは、確かめていません。** 法務の確認も受けていません
- このため、**公開のリポジトリには音声を置かず、取得と切り出しの手順だけを置きます。** 手元で作った音声は、社内の性能の測定と、要約・質問の見本の確認にだけ使います。社外へ配るときは、先に法務へ確認してください
- 宣伝や販売には使いません。NASA が、製品やサービスを推奨しているように見せません。NASA のロゴ・名前の使用の制限（NASA の指針）にも従います。この音声に、ロゴはありません
- 元の音声の導入にある音楽と、ジングルは、権利を確かめていないため、切り出した範囲から外しています
- 見本の字幕（`nasa-podcast-ep180-excerpt.subtitles.jsonl`）は、この音声から通訳エンジンが作った英語の原文と日本語訳です。リポジトリに置いています

### 既存の確認で使ってきた音声（jfk.flac）

これまでの測定と動作確認（`docs/interpreter.md`・`docs/meetings.md` など）は、英語の演説 `jfk.flac`（11 秒。faster-whisper と openai/whisper の `tests/` にある。SHA-256 の先頭 `63a4b1e4`）を使ってきました。

出典とライセンスを確かめましたが、確認できませんでした。

- openai/whisper のリポジトリへは、最初のコミット（2022 年 9 月 21 日）で入っています。ファイルの由来と、音声の権利の説明は、リポジトリにありません
- 1961 年の就任演説の音声は、収録した放送局や図書館ごとに権利の扱いが違います。ジョン・F・ケネディ大統領図書館の記録でも、著作権の状況が「不明」のものがあります（https://www.jfklibrary.org/asset-viewer/archives/USIAAU-080.aspx など）
- 手元のファイルが、どの収録に当たるかを、確かめられていません

このため、`jfk.flac` は見本にしません。リポジトリへ入れず、これまでどおり、開発環境の参考値の測定にだけ使います。

## 見本の作り方（取得と切り出しの手順）

元の音声（MP3）を Wikimedia Commons から取得し、SHA-256 を照合してから、切り出して WAV にします。出来上がった WAV の SHA-256 も照合します。

```bash
# 1. 元の音声を、リポジトリの外へ取得する（約 63MB）
curl -fSL -o /tmp/ep180.mp3 \
  "https://upload.wikimedia.org/wikipedia/commons/f/f5/NASA_podcast_Episode_180_Artemis_Mission_Management.mp3"

# 2. 取得したファイルの SHA-256 を照合する。「/tmp/ep180.mp3: OK」と出なければ、先へ進まない
echo "fcf02e19bd80fdcc0f809d9232292ac5fa048f338d78058c485d176621026302  /tmp/ep180.mp3" | sha256sum -c -

# 3. 切り出して、16kHz・モノラル・16 ビットの WAV にする（output_system/backend/ で実行する）
#    範囲は、元の音声の 93.8 秒から 362.2 秒間（456.0 秒まで）。PyAV は uv.lock の版（19.0.2）
uv run --frozen python ../samples/convert_sample.py /tmp/ep180.mp3 \
  ../samples/nasa-podcast-ep180-excerpt.wav --start 93.8 --duration 362.2

# 4. 出来上がった WAV の SHA-256 を照合する（output_system/backend/ で実行する）
echo "dc4e2db4086f67f3745fce793cdaac2ea5393eeb5a5022dbb421be30eb09feb8  ../samples/nasa-podcast-ep180-excerpt.wav" | sha256sum -c -
```

- 開始位置と長さは、話の切れ目（0.4 秒以上の無音）に合わせて決めました。音量の調整・雑音の除去・圧縮はしていません
- 手順 4 の値は、PyAV 19.0.2（`backend/uv.lock` の版）で作ったときの値です。同じ元の音声と引数から、同じ値になることを確かめました。PyAV（と、同梱の FFmpeg）の版が違うと、値が変わることがあります。一致しないときは、`uv sync --frozen` で版をそろえてから作り直してください
- 測定の道具は、見本の音声が無いと、この節の場所を示して止まります

## 2 時間分の音声と字幕

2 時間分のファイルは大きい（音声は約 220MB）ため、リポジトリには入れません。次の道具で作ります。2 時間分の音声は、先に「見本の作り方」で見本の音声を作ってから作ります。

```bash
# 2 時間分の音声。見本を 20 回つなぐ（7,263 秒）。標準ライブラリだけで動く
python3 -I output_system/samples/make_long_audio.py \
  output_system/samples/nasa-podcast-ep180-excerpt.wav /tmp/long-7200s.wav --seconds 7200

# 2 時間分の字幕。見本の字幕（116 件）をくり返す。2,320 件で、見本の音声を 20 回つないだ長さ（約 7,269 秒）
python3 -I output_system/samples/make_long_subtitles.py \
  output_system/samples/nasa-podcast-ep180-excerpt.subtitles.jsonl /tmp/long-2320.jsonl --lines 2320
```

見本の字幕は、1 件が約 39 文字、1 件あたり約 3.1 秒の発言です（連続して話す会話のため）。2 時間分は、約 2,300 件、約 9 万文字になります。基本設計書が見積もる「約 1,500 件」（1 件 4.8 秒）より、件数も文字数も多い量です。`--lines 1500` を渡せば、1,500 件の字幕も作れます。

字幕をくり返した 2 時間分は、内容がくり返しのため、要約の質の判断には使いません。作成時間とメモリを測るための入力です。

どちらも、書き出し先にファイルがあるときは、`--force` を付けないと上書きしません。測定の使い方は、`../docs/measurement.md` の「測定ハーネス」にあります。

## 自動テストのブラウザーが入力に流す音声として使えること

自動テストのブラウザーは、起動の設定 `--use-file-for-fake-audio-capture=<WAV>` で、音声ファイルを入力にします（基本設計書 ADR-13）。この見本を、その入力に使えることを確かめました。

| 項目 | 内容 |
|---|---|
| 日時と環境 | 2026 年 12 月 1 日、開発用コンテナの Google Chrome 157.0.8103.78（`--headless=new`、playwright-cli） |
| 起動の設定 | ADR-13 と同じ。`--use-fake-ui-for-media-stream`・`--use-fake-device-for-media-stream`・`--use-file-for-fake-audio-capture=<この WAV>`・`--unsafely-treat-insecure-origin-as-secure=http://<開発用コンテナ名>:3110`。コンテナ名で開いた |
| 確かめ方 | `getUserMedia({ audio: true })` で 25 秒取り込み、0.5 秒ごとの音量（RMS）を、見本の先頭 20 秒の音量と比べた |
| 結果 | 音声のトラックが 1 本。AudioContext のサンプリング周波数は 44,100Hz（ブラウザー側で変換される）。取り込んだ音量の推移は、見本と一致した（相関 0.79。ずれ 0 秒）。取り込んだ音量は見本の 1.5〜2 倍で、ブラウザーの自動音量調整の影響と考えられる（推測。確かめていない） |

確かめていないこと: アプリの画面を通して、この見本の字幕を作る流れ（自動テストの作業で行います）。
