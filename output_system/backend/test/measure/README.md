# 測定ハーネス

開発環境で、通訳エンジン（通訳ワーカー）と生成エンジン（生成ワーカー）の性能を、画面・アプリサーバー・会議管理部を通さずに測る道具です。英語の音声ファイルと字幕のファイルを入力にして、字幕の遅れ・作成時間・メモリを出します。

開発環境の値は参考値です。目標に届いたかの判定は、実際に使う状態の測定（基本設計書の非機能要件設計書「実際に使う状態での測定」）で行います。

## 置き場所と、動かす場所

この道具は `backend/test/measure/` にあります。通訳ワーカーと生成ワーカーのクライアントを直接使うため、`backend/` の Python の環境（`uv run`。faster-whisper と llama-cpp-python が入っている）で動かします。標準ライブラリだけで動く `tools/` の道具（`python3 -I` で動かすもの）とは、動かす環境が違うため、ここに置いています。pytest は集めません（`test_*.py` ではないため）。

`backend/test/measure/` の中身は、次のとおりです。

| ファイル | 役割 |
|---|---|
| `measure_interpreter.py` | 通訳エンジンの測定。音声ファイルを、実時間か最速で流す |
| `measure_generation.py` | 生成エンジンの測定。字幕のファイルから、要約と質問を作る |
| `measure_concurrent.py` | 通訳と生成を同時に動かす測定。会議中に質問を作る場面など |
| `harness_stats.py` | 集計と表の組み立て（純粋な計算。単体テストあり） |
| `harness_run.py` | ワーカーを動かす部分（音声を流す・メモリを控える・生成を依頼する） |
| `measure_question_during_meeting.py` | 出荷するコンテナへ HTTP と WebSocket でつなぎ、会議中に質問を作る（アプリを通す測定） |
| `sample_process_cpu.py` | コンテナの中のプロセスごとの CPU を記録する（上の測定と並べて使う） |
| `probe_generation_worker.py` | 生成ワーカーだけを動かして、割り当ての効き方を調べる |

単体テストは `backend/test/measurement_tools/`（`test_harness_stats.py`・`test_harness_run.py`）にあります。偽のエンジンで、集計の計算と、ワーカーを動かす部分を確かめています。

## 準備

1. 開発用コンテナへ、AI モデルを取り出します（約 3.1GB）。出荷するコンテナが動いていて、モデルが `ready` のとき。

   ```bash
   mkdir -p /tmp/mmd-models
   for m in whisper-small-en fugumt-en-ja qwen3-4b-q4-k-m; do
     docker cp toshiakimamada-blip-mmd-output-system:/var/lib/mmd/models/$m /tmp/mmd-models/
   done
   ```

2. 英語の音声を用意します。見本は `output_system/samples/` にあります（出典とライセンスは `samples/README.md`）。2 時間分の音声と字幕は、`samples/` の道具で作ります。
3. 測っている間は、ほかの重い処理（pytest 全体・ビルドなど）を動かしません。CPU を使い切る測定のためです。文章生成の速さは、CPU とメモリの空きに強く左右されます。

この道具は、出荷するコンテナの記録データベースに触れません（アプリを通さず、ワーカーを直接動かすため）。

## 通訳エンジンの測定（measure_interpreter.py）

`backend/` で実行します。

```bash
# 見本の全体を、実時間で流す（6 分 2 秒 + 起動）。字幕の JSON 行をファイルへ書く
uv run python test/measure/measure_interpreter.py \
    --models-dir /tmp/mmd-models --speech ../samples/nasa-podcast-ep180-excerpt.wav \
    --repeat 1 --subtitles-out /tmp/subtitles.jsonl --report-out /tmp/interpreter-report.md

# 最速で流す（待たずに送る。処理の速さを測る）
uv run python test/measure/measure_interpreter.py \
    --models-dir /tmp/mmd-models --speech ../samples/nasa-podcast-ep180-excerpt.wav \
    --repeat 1 --fast

# 2 時間分の音声を、実時間で流す（約 2 時間）
python3 -I ../samples/make_long_audio.py ../samples/nasa-podcast-ep180-excerpt.wav /tmp/long-7200s.wav
uv run python test/measure/measure_interpreter.py \
    --models-dir /tmp/mmd-models --speech /tmp/long-7200s.wav --repeat 1 \
    --subtitles-out /tmp/long-subtitles.jsonl
```

| 引数 | 意味 |
|---|---|
| `--models-dir` | 取り出した AI モデルの置き場（必須） |
| `--speech` | 英語の音声ファイル（WAV・FLAC・MP3 など PyAV が読めるもの。必須） |
| `--repeat` | 音声をくり返す回数（既定 6。見本は `1`） |
| `--gap` | くり返しの間の無音（秒、既定 1.5） |
| `--seconds` | 先頭の何秒だけ流すか（動作の確認用） |
| `--speed` | 実時間の何倍で送るか（既定 1。3 にすると、処理が追いつかない場面を作れる） |
| `--fast` | 待たずに送る（最速） |
| `--subtitles-out` | 字幕の JSON 行の書き出し先。省略すると、標準出力の表の前に出す |
| `--report-out` | 集計の報告（Markdown）の書き出し先 |
| `--utterance-max` `--end-silence` `--transcription-beam` `--translation-beam` `--threads` | 調整値を、この実行の間だけ変える |

出力は 2 つです。

**字幕の JSON 行**（1 行 1 件）。`index`・`start_seconds`（音声の中の位置）・`audio_seconds`（区切りの長さ）・`english`・`japanese`・`wait_seconds`・`transcribe_seconds`・`translate_seconds`・`sent_seconds`（先頭の音声を送った時刻）・`arrived_seconds`（字幕を受け取った時刻）・`delay_seconds`（字幕の遅れ）。生成エンジンの測定の入力にもなります。

**集計の表**。

| 項目 | 内容 |
|---|---|
| 段ごとの時間 | 区切りができるまで・待ち・文字起こし・翻訳・字幕の遅れの、件数・中央値・95 パーセンタイル・最大。配分（区切り 5 秒・文字起こし 3 秒・翻訳 1 秒・保存と通知 0.5 秒・余裕 0.5 秒）と、配分を超えた件数を並べる |
| 10 秒を超えた字幕 | 遅れが 10 秒より長い字幕の件数（実時間のときだけ） |
| 待つ音声の長さの最大 | 処理が追いつかず、たまった音声の長さ。通訳ワーカーが 1 秒ごとに知らせる値 |
| メモリ | ワーカーの常駐メモリの最大（0.5 秒ごとに `/proc` を読む）と、配分との比べ方 |
| 外へ通信しようとした回数 | ワーカーが数えた値。0 でなければならない |

読み方の注意です。

- 字幕の遅れは、先頭の音声を送った時刻から、字幕を受け取った時刻までです。同じ単調増加時計で測ります（壁時計は、WSL2 で毎分約 2 秒ずれることがあるため）
- 「区切りができるまで」は、遅れから、待ち・文字起こし・翻訳を引いた残りです。声が終わって区切りが確定するまでの時間と、段の間の受け渡しの時間を含みます
- 保存と通知（配分 0.5 秒）は、含まれません。アプリサーバーを通さないためです。表にも、そう書きます
- 最速では、音声を実時間より速く送るため、遅れと区切りは目標と比べません。代わりに、処理の速さ（音声の長さ ÷ 処理にかかった時間）を出します
- 外へ通信できない状態でも動くことを確かめるには、コマンドの先頭に `unshare -n` を付けます
