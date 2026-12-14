import { useCallback, useEffect, useRef, useState } from 'react';

import { ApiError } from '../api/apiClient';
import { useNoticeActions } from '../components/notices';
import { toDisplayError } from '../errors/errorMessages';

/** 作成の依頼の部品が返す値。 */
export interface UseJobRequest {
  /** 依頼を送ってから、記録を読み直し終えるまで true。この間、ボタンを押せなくする。 */
  readonly requesting: boolean;
  /** 依頼を送る。依頼中は、何もしない（二度押しで、二重に依頼しない）。 */
  readonly request: () => Promise<void>;
}

/**
 * 要約や質問を作る依頼のボタンの処理。「要約を作る」「質問を作る」が、同じ動きを共有する。
 *
 * - 依頼は、応答が返るまで 1 回だけ送る
 * - 受け付けられたら、記録を読み直す（作成状況が表示される）
 * - 断られたら、お知らせ帯にエラーを出す。記録も読み直す（画面の状態が、アプリサーバーの状態と
 *   食い違っていたときに直すため）
 * - 読み直しまで終えてから、ボタンを押せる状態へ戻す（読み直しの前に戻すと、押せる状態が一瞬見える）
 * - 断られたお知らせは、次の依頼を始めると消す。画面を離れたときも消す
 * - 応答を待つ間に画面を離れたら、断られても、お知らせを出さない（離れた画面の出来事を、移った先の画面へ
 *   持ち込まない）。依頼が受け付けられた作成は、画面を離れても続く
 *
 * @param meetingId 会議番号
 * @param send 依頼を送る関数（API の呼び出し）。描画のたびに変わらない関数を渡す
 * @param noticeId 断られたときのお知らせの識別子。依頼の種類ごとに分ける
 * @param reload 会議の記録を読み直す関数
 */
export function useJobRequest(
  meetingId: string,
  send: (meetingId: string) => Promise<void>,
  noticeId: string,
  reload: () => Promise<void>,
): UseJobRequest {
  const { post, clear } = useNoticeActions();
  const [requesting, setRequesting] = useState(false);
  // 依頼中か。state の更新を待たずに、同じ描画の中の二度押しも止めるために ref で持つ。
  const busy = useRef(false);
  // この部品が画面にあるか。応答を待つ間に画面を離れたとき、お知らせを出さないために使う。
  const mounted = useRef(false);

  // 画面から離れたら、断られたお知らせを消す。
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      clear(noticeId);
    };
  }, [clear, noticeId]);

  const request = useCallback(async (): Promise<void> => {
    if (busy.current) {
      return;
    }
    busy.current = true;
    setRequesting(true);
    clear(noticeId);
    try {
      await send(meetingId);
    } catch (error) {
      if (!(error instanceof ApiError)) {
        busy.current = false;
        setRequesting(false);
        throw error;
      }
      if (mounted.current) {
        post({ kind: 'error', id: noticeId, error: toDisplayError(error.body) });
      }
    }
    try {
      await reload();
    } finally {
      busy.current = false;
      setRequesting(false);
    }
  }, [meetingId, send, noticeId, post, clear, reload]);

  return { requesting, request };
}
