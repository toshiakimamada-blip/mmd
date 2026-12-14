import { useCallback, useState } from 'react';

import { toDisplayErrorFromCode, type DisplayError } from '../errors/errorMessages';
import { useEvent } from '../events/EventsProvider';

/** 質問の作成の失敗のエラーコードの領域。作成ジョブ管理部が、失敗を QUESTION_ のコードで通知する。 */
const QUESTION_CODE_PREFIX = 'QUESTION_';

/** 質問の作成の失敗を持つ部品が返す値。 */
export interface UseQuestionFailure {
  /** 質問の領域に出す失敗。無ければ null。 */
  readonly failure: DisplayError | null;
  /** 失敗の表示を消す。利用者が「質問を作る」を押して、やり直しを始めたときに呼ぶ。 */
  readonly dismiss: () => void;
}

/**
 * 質問の作成の失敗（画面設計書のエラー表示パターン「領域の中」）を、質問の領域に出すために持つ。
 *
 * - 失敗は、通知 error.occurred で届く（QUESTION_GENERATION_FAILED・QUESTION_WORKER_STOPPED・
 *   QUESTION_WORKER_START_FAILED・QUESTION_SAVE_FAILED）。表示している会議の、QUESTION_ のコードだけを使う。
 *   一覧に無いコードも、汎用の文言とコードで出す（質問の失敗を黙って捨てない）
 * - 文言は、エラーコードから画面側の一覧で引く。サーバーが書いた文面は、通知の読み替えの時点で捨てている
 * - やり直しが始まると消す: 利用者が「質問を作る」を押したとき（dismiss）と、この会議の質問の作成ジョブが
 *   待機中・作成中・完了になった通知が届いたとき（ほかの画面で押した場合を含む）。失敗の通知は、ジョブが
 *   失敗になった通知のあとに届くため、失敗になった通知では消さない
 * - 質問の失敗は、保存しない（会議の状態も変えない）。画面を開き直すと、表示は消える
 *
 * @param meetingId 表示している会議の番号
 */
export function useQuestionFailure(meetingId: string): UseQuestionFailure {
  const [failure, setFailure] = useState<DisplayError | null>(null);

  useEvent('error.occurred', (event) => {
    if (event.meetingId === meetingId && event.code.startsWith(QUESTION_CODE_PREFIX)) {
      setFailure(toDisplayErrorFromCode(event.category, event.code));
    }
  });
  useEvent('job.status_changed', (event) => {
    if (event.meetingId === meetingId && event.job.jobType === 'questions' && event.job.status !== 'failed') {
      setFailure(null);
    }
  });

  const dismiss = useCallback(() => setFailure(null), []);
  return { failure, dismiss };
}
