# tools

開発と運用で使う補助の道具の置き場です。アプリ本体の実行には使いません。

| 道具 | 用途 |
|---|---|
| `with-pinned-node.sh` | 固定した版の Node.js 24 系（npm 11.10 以上を同梱）で、渡されたコマンドを実行します。画面の依存を足すときに使います。使い方と理由は、スクリプトの先頭のコメントと、`../README.md` の「公開から 7 日未満の版を使わない設定」にあります |
| `summarize_processing_log.py` | コンテナのログを読み、実際に使う状態の性能測定の報告書（Markdown）を作ります。結論（要対応か）を先に書き、目標と測った値の対応表・字幕の遅れの判定から除く区間ごとの最大の遅れと戻るまでの時間・質問と要約の作成時間（順番を待った時間を分けて）・会議開始時の待ち時間・メモリの使用量・2 時間連続の動作の判定を出します。標準ライブラリだけで動きます。部品は `measure_report/` にあります。使い方・判定の規則・数え方は、`../docs/measurement.md` にあります |

```bash
# output_system/ で実行する
docker logs toshiakimamada-blip-mmd-output-system 2>&1 | python3 -I tools/summarize_processing_log.py
python3 -I tools/summarize_processing_log.py app.log --meeting <会議番号> -o report.md
```

| 道具 | 用途 |
|---|---|
| `update_backup.py` | 更新前の控え（`records.before-update.sqlite3`）と記録データベースの状態を調べ（`inspect`。`--previous-version` で、前の版のイメージが知る構造の版と比べ、戻す場面も出す）、控えへ戻すと失われる会議を数え、利用者が了承した件数のときだけ、記録データベースを排他で握って控えを戻します（`restore`）。確定の途中で止まった `-journal` は、`recover` で元へ戻します。標準ライブラリだけで動き、コンテナの Python で実行します。使い方と手順は、`../docs/operations.md` の「前の版へ戻す」にあります |

```bash
# output_system/ で実行する。restore の前に、アプリのコンテナを止めておく
docker compose run --rm --no-deps -T --entrypoint python3 app -I - inspect < tools/update_backup.py
```

## 測定ハーネス

通訳ワーカーと生成ワーカーの性能を、開発環境で測る道具は、`tools/` ではなく `backend/test/measure/` にあります。ワーカーのクライアントを直接使い、`backend/` の Python の環境（faster-whisper と llama-cpp-python が入っている `uv run`）で動かすためです。標準ライブラリだけで動く、この `tools/` の道具とは、動かす環境が違います。使い方は `../backend/test/measure/README.md` にあります。
