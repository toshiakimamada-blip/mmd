import { useId } from 'react';

import { RegionError } from '../../components/notices';
import { QuestionSetList } from '../../components/questions/QuestionSetList';
import { type DisplayError } from '../../errors/errorMessages';
import { jobStatusLabel, WAITING_NOTE } from '../../records/jobTexts';
import { NO_QUESTIONS_TEXT } from '../../records/recordText';
import { type MeetingRecord } from '../../records/recordTypes';
import { isActiveJob, type RecordView } from '../../records/recordView';

/**
 * 質問の領域。上から、「質問を作る」ボタン・質問の作成状況（待機中・作成中）・作成の失敗・質問のまとまり
 * （新しい順）を並べる。
 *
 * - 「質問を作る」を押せる条件は、状態別の表示と操作（records/recordView.ts の questionCreatable。字幕が
 *   1 件以上あり、この会議の質問の作成ジョブが待機中でも作成中でもない）。依頼の応答を待つ間（requesting）も
 *   押せない。押せない間も、ボタンは押せない見た目で残す（操作の場所を見失わないため）
 * - 質問のジョブには、ブロックの数がない。進み具合は、状況（待機中・作成中）で示す
 * - 作成の失敗は、領域の中のエラーとして出す（何が起きたか・次に行う操作・エラーコード）。ボタンは領域の
 *   別の場所に常に置くため、エラーにはボタンを添えない。作成ジョブが残っている間は出さない
 * - まとまりが無いときは、無いことを表示する。まとまりごとに、コピーのボタンを置く（QuestionSetList）
 *
 * @param record 会議の記録
 * @param view 状態別の表示と操作
 * @param requesting 質問の依頼の応答を待っているか
 * @param failure 質問の作成の失敗。無ければ null
 * @param onRequest 「質問を作る」を押したときの処理
 */
export function QuestionRegion({
  record,
  view,
  requesting,
  failure,
  onRequest,
}: {
  readonly record: MeetingRecord;
  readonly view: RecordView;
  readonly requesting: boolean;
  readonly failure: DisplayError | null;
  readonly onRequest: () => void;
}) {
  const headingId = useId();
  const job = record.jobs.find((item) => item.jobType === 'questions' && isActiveJob(item));
  return (
    <section className="record__region" aria-labelledby={headingId}>
      <h3 className="record__region-title" id={headingId}>
        質問
      </h3>
      <div className="record__actions">
        <button
          type="button"
          className="record__button"
          disabled={!view.questionCreatable || requesting}
          onClick={onRequest}
        >
          質問を作る
        </button>
      </div>
      {job === undefined ? null : (
        <div className="summary-progress" role="status">
          <p className="summary-progress__status">
            作成状況: <strong>{jobStatusLabel(job.status)}</strong>
          </p>
          <p>{job.status === 'queued' ? WAITING_NOTE : '質問を作っています。'}</p>
        </div>
      )}
      {failure === null || job !== undefined ? null : <RegionError error={failure} />}
      {record.questionSets.length === 0 ? (
        job === undefined ? (
          <p>{NO_QUESTIONS_TEXT}</p>
        ) : null
      ) : (
        <QuestionSetList sets={record.questionSets} showPhase copyable />
      )}
    </section>
  );
}
