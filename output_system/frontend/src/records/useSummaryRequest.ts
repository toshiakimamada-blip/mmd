import { requestSummary } from '../api/meetingsApi';
import { useJobRequest, type UseJobRequest } from './useJobRequest';

/** 要約の依頼が断られたときのお知らせの識別子。次の依頼を始めると消える。 */
const REQUEST_FAILED_NOTICE_ID = 'summary-request-failed';

/** 要約の依頼の部品が返す値。 */
export type UseSummaryRequest = UseJobRequest;

/**
 * 「要約を作る」「要約を作り直す」ボタンの処理。動きは、質問を作る依頼と同じ（records/useJobRequest.ts）。
 *
 * - 依頼（POST /api/meetings/{会議番号}/summary）は、応答が返るまで 1 回だけ送る
 * - 受け付けられたら、記録を読み直す（会議の状態が要約作成中になり、作成状況が表示される）
 * - 断られたら（いまの状態では作れない、字幕が 0 件、保存の失敗など）、お知らせ帯にエラーを出す。
 *   記録も読み直す
 *
 * @param meetingId 会議番号
 * @param reload 会議の記録を読み直す関数
 */
export function useSummaryRequest(
  meetingId: string,
  reload: () => Promise<void>,
): UseSummaryRequest {
  return useJobRequest(meetingId, requestSummary, REQUEST_FAILED_NOTICE_ID, reload);
}
