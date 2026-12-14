# docs

実装に付ける文書の置き場です。要件と基本設計は、リポジトリ直下の `ai_generated/requirements/` と `ai_generated/basic_design/` にあります。ここには、実装で決めた内容（経路の名前、エラーコードの一覧など）を書きます。

中身は、決めた内容が出た時点で追加します。

## 利用者が実機で確かめる手順書

利用者が、自分の PC で、画面の操作だけで確かめる手順書です。コマンドの入力は要りません。

| 順 | 手順書 | 確かめること | 所要時間の目安 |
|---|---|---|---|
| 1 | [check-usability.md](check-usability.md) | 説明書を読まずに、会議の開始から要約の表示まで、自分で操作できること。**ほかの手順書を読む前に、先に行います**（手順を覚えると、説明書なしの確認になりません） | 約 45 分 |
| 2 | [check-real-audio.md](check-real-audio.md) | Windows の Edge で、動画・Teams や Zoom の会議・マイクの音声が字幕になること | 約 40 分 |
| 3 | [check-autostart.md](check-autostart.md) | PC を再起動したあと、何も操作しなくても、アプリが立ち上がること。立ち上がらないときの案内もある | 約 15 分 |
| 4 | [measure-real-use.md](measure-real-use.md) | 会議アプリと一緒にアプリを 2 時間使い、字幕の遅れ・質問と要約の作成時間・メモリが目標に届くかを測ること（完成の判断の 3 つの条件の 1 つ） | 約 3 時間 |

結果は、手順書に書き込みません。開発を担う AI に、チャットで、項目の番号と結果を伝えます。AI が、[check-results.md](check-results.md) に記録します。

### 手順書の開き方

手順書は、GitHub の画面で読むと、表や見出しが整って見えます。次の順に開きます。

1. Edge で、次のアドレスを開きます。`https://github.com/toshiakimamada-blip/mmd/tree/main/output_system/docs`
2. 一覧から、手順書の名前（`check-usability.md` など）を押します。
3. 開かないときは、開発を担う AI に、手順書のアドレスを頼みます。AI が、リンクを渡します。

出力先の作業フォルダを選ぶと、AI が、手順書のコピーをそこへ置くこともできます。
