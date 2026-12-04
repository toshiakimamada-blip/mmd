import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

/**
 * Vite（ビルド）と Vitest（単体テスト）の設定。
 *
 * - ビルドの成果物は dist/ に出す。Docker イメージの中で、アプリサーバーが配信する。
 * - 画面のファイルは同梱のものだけを使う。外部の CDN やフォントは読み込まない。
 * - テストは src/ と同じ階層の test/ に置く（src/ と同じ構造にする）。
 */
export default defineConfig({
  plugins: [react()],
  build: {
    outDir: 'dist',
    sourcemap: false,
    // 小さな画像やフォントを、data: の URL として CSS やスクリプトへ埋め込まない（既定は 4 KB 未満を埋め込む）。
    // アプリサーバーが付ける応答ヘッダー（CSP）は、画像とフォントをアプリ自身のファイルに限り、
    // data: を止める。埋め込むと、その画像やフォントが表示されなくなる。
    assetsInlineLimit: 0,
    // ビルドに取り込んだ依存（react・react-router など）の、ライセンス文の一覧を書き出す。
    // 取り込んだコードは、ビルドで 1 つのスクリプトにまとまり、ライセンス文のコメントも残らない。
    // MIT などが求める、著作権の表示とライセンス文の同梱を、この一覧が受け持つ。
    // 出力先は dist/licenses/frontend.txt。アプリサーバーは、画面のファイルと同じく /licenses/frontend.txt で配る。
    // 中身は Markdown だが、拡張子を .md にすると、ブラウザーが表示せずに保存を始めることがあるため .txt にする。
    license: { fileName: 'licenses/frontend.txt' },
  },
  server: {
    // 開発サーバーを使うときの接続先。アプリサーバー（3001）へ /api と /ws を中継する。
    proxy: {
      '/api': 'http://127.0.0.1:3001',
      '/ws': { target: 'ws://127.0.0.1:3001', ws: true },
    },
  },
  test: {
    environment: 'jsdom',
    include: ['test/**/*.test.{ts,tsx}'],
    setupFiles: ['test/setup.ts'],
    coverage: {
      provider: 'v8',
      include: ['src/**/*.{ts,tsx}'],
      // main.tsx は、画面を DOM へつなぐ起動の組み立てだけを持つ。画面を通したテストで確かめる。
      exclude: ['src/main.tsx'],
      reporter: ['text', 'text-summary'],
    },
  },
});
