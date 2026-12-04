このフォルダー（イメージの /licenses/）は、会議通訳アプリが使う部品と AI モデルの、
著作権の表示とライセンス文です。アプリを起動して、ブラウザーで次の場所を開くと読めます。

  http://localhost:3001/licenses/NOTICE.txt
  http://localhost:3001/licenses/frontend.txt
  http://localhost:3001/licenses/python/INDEX.txt
  http://localhost:3001/licenses/models/SOURCES.txt

中身
  NOTICE.txt           AI モデルと主な部品の、著作権・ライセンス・出典の表示
  frontend.txt         画面のビルドに取り込んだ部品（react など）のライセンス文（Markdown の書き方）
  python/              Python の部品（アプリサーバー・ワーカー・翻訳モデルの変換）のライセンス文。
                       ブラウザーで開けるよう、ファイル名の最後に .txt を足している（LICENSE → LICENSE.txt）
    INDEX.txt          部品ごとに、ライセンスの表記と、ライセンス文のファイルの場所を並べた一覧
  models/              AI モデルと、同梱の音声の区切りのモデル（Silero VAD）のライセンス文。
                       SOURCES.txt に、出どころと取得日がある
  README.txt           この案内

土台の OS（Ubuntu 24.04）の部品のライセンスは、イメージの /usr/share/doc/<部品の名前>/copyright にあります。

部品の名前・版・ライセンス・入手先の一覧と、業務で使えるかどうかの確認事項は、
ソースのリポジトリの output_system/docs/licenses.md と docs/licenses-components.md にあります。
