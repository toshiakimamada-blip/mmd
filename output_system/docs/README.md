# docs

実装に付ける文書の置き場です。要件と基本設計は、リポジトリ直下の `ai_generated/requirements/` と `ai_generated/basic_design/` にあります。ここには、実装で決めた内容（経路の名前、エラーコードの一覧など）を書きます。

中身は、決めた内容が出た時点で追加します。

## 利用者が実機で確かめる手順書

利用者が、自分の PC で、画面の操作だけで確かめる手順書です。コマンドの入力やコンテナの操作は要りません。結果を書く欄が、手順書ごとにあります。

| 手順書 | 確かめること | 所要時間の目安 |
|---|---|---|
| [check-real-audio.md](check-real-audio.md) | Windows の Edge で、動画・Teams や Zoom の会議・マイクの音声が字幕になること | 約 40 分 |
| [check-usability.md](check-usability.md) | 説明書を読まずに、会議の開始から要約の表示まで、自分で操作できること（先にこの確認を行う） | 約 40 分 |
| [check-autostart.md](check-autostart.md) | PC を再起動したあと、何も操作しなくても、アプリが立ち上がること。立ち上がらないときの設定の案内もある | 約 15 分 |
| [measure-early.md](measure-early.md) | 字幕の遅れ・最初の字幕までの時間・メモリを、自分の PC で先に測ること（参考の測定） | 約 30 分 |
