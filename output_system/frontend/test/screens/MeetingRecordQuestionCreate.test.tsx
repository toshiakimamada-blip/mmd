import { act, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it } from 'vitest';

import { FakeEventSocket } from '../events/fakeWebSocket';
import {
  answers,
  jsonResponse,
  openRecord,
  questionAccepted,
  setUpRecordTest,
  wireJob,
  wireQuestionJob,
  wireRecord,
} from './record/recordTestKit';

beforeEach(setUpRecordTest);

/** 質問のまとまり 1 つ（アプリサーバーが返す形）。 */
function wireQuestionSet(setNumber: number) {
  return {
    set_number: setNumber,
    created_at: `2026-11-05T0${setNumber}:40:00.000Z`,
    created_phase: 'after_meeting',
    questions: [1, 2, 3, 4, 5].map((sequence) => ({
      sequence,
      question_en: `Question ${setNumber}-${sequence}?`,
      question_ja: `質問 ${setNumber}-${sequence}`,
    })),
  };
}

/** 業務エラーの応答（共通の形）。 */
function refusal(code: string): Response {
  return jsonResponse({ category: 'business_error', code, message: 'm', action: 'a' }, 409);
}

/** 質問の領域。 */
async function questionRegion(): Promise<HTMLElement> {
  return screen.findByRole('region', { name: '質問' });
}

/** 質問の領域の「質問を作る」ボタン。 */
async function createButton(): Promise<HTMLElement> {
  return within(await questionRegion()).findByRole('button', { name: '質問を作る' });
}

/** お知らせ帯。 */
function noticeArea(): HTMLElement {
  const area = document.querySelector<HTMLElement>('[data-notice-area]');
  if (area === null) {
    throw new Error('お知らせ帯がありません');
  }
  return area;
}

/** 指定の記録で「会議の記録」を開き、質問の領域を返す。 */
async function openWith(record: Record<string, unknown>): Promise<HTMLElement> {
  answers.record = () => Promise.resolve(jsonResponse(record));
  openRecord();
  await screen.findByRole('heading', { name: '週次の定例' });
  return questionRegion();
}

/**
 * 記録を開いて、通知の接続を開通させる。開通で記録を 1 回読み直すので、それが済むまで待ち、
 * 取得の回数を 0 に戻す（以降の回数は、操作と通知がきっかけの読み直しだけになる）。
 */
async function openAndConnect(record: Record<string, unknown>): Promise<HTMLElement> {
  const region = await openWith(record);
  await act(async () => FakeEventSocket.last.open());
  await waitFor(() => expect(answers.recordRequests).toBe(2));
  answers.recordRequests = 0;
  return region;
}

/** サーバーからの通知を届ける。 */
function receive(payload: Record<string, unknown>): void {
  act(() => FakeEventSocket.last.receive(payload));
}

/** 質問の作成ジョブの状況の通知。 */
function questionJobNotice(status: string): Record<string, unknown> {
  return { type: 'job.status_changed', meeting_id: 'abc123', ...wireQuestionJob({ status }) };
}

/** エラーの通知。サーバーが書いた文面（message・action）は、画面に出さないことを確かめるため、目印を入れる。 */
function errorNotice(code: string, meetingId = 'abc123'): Record<string, unknown> {
  return {
    type: 'error.occurred',
    meeting_id: meetingId,
    category: 'system_error',
    code,
    message: 'サーバーが書いた文面',
    action: 'サーバーが書いた次の操作',
  };
}

/**
 * 【モジュール】src/screens/record/QuestionRegion（質問を作るボタン、F-08）
 * 「会議の記録」の質問の領域の「質問を作る」: 押せる条件（状態別の表示と操作）、依頼、作成状況、
 * 作成の失敗の表示、作成が終わったあとの表示、画面を離れたときの後始末を、画面を通して確かめる。
 */
describe('QuestionRegion: the button to make questions', () => {
  /**
   * 【テスト対象】押せる条件（状態別の表示と操作の表）
   * 【テスト内容】字幕が 2 件あり、質問の作成ジョブが無い会議を、会議の状態ごとに開く
   *            （通訳中は、会議を進めている画面とは別の画面で開いた場合）
   * 【期待結果】どの状態でも、質問の領域に「質問を作る」が押せる状態で表示される。
   *            要約作成中（要約のジョブが作成中）でも押せる
   */
  it.each([
    ['interpreting', { meeting: { status: 'interpreting', ended_at: null } }],
    ['interrupted', { meeting: { status: 'interrupted' } }],
    ['summarizing', { meeting: { status: 'summarizing' }, jobs: [wireJob({ status: 'running' })] }],
    ['completed', {}],
    ['summary_failed', { meeting: { status: 'summary_failed', summary_failure_reason: 'SUMMARY_GENERATION_FAILED' } }],
  ])('should offer the button for a %s meeting with subtitles', async (_status, overrides) => {
    const region = await openWith(wireRecord(overrides));

    expect(within(region).getByRole('button', { name: '質問を作る' })).toBeEnabled();
  });

  /**
   * 【テスト対象】字幕が 0 件の会議
   * 【期待結果】「質問を作る」は、押せない見た目で表示したまま残す（操作の場所を見失わないため）
   */
  it.each(['interrupted', 'completed'])(
    'should keep the button visible but disabled for a %s meeting without subtitles',
    async (status) => {
      const region = await openWith(wireRecord({ meeting: { status }, subtitles: [] }));

      expect(within(region).getByRole('button', { name: '質問を作る' })).toBeDisabled();
    },
  );

  /**
   * 【テスト対象】この会議の質問の作成ジョブが残っているとき
   * 【テスト内容】質問のジョブが待機中の会議と、作成中の会議
   * 【期待結果】「質問を作る」は押せない（表示は残す）。作成状況が表示される
   */
  it.each([
    ['queued', '待機中'],
    ['running', '作成中'],
  ])('should disable the button while the questions job is %s', async (status, label) => {
    const region = await openWith(wireRecord({ jobs: [wireQuestionJob({ status })] }));

    expect(within(region).getByRole('button', { name: '質問を作る' })).toBeDisabled();
    expect(within(region).getByText(label)).toBeInTheDocument();
  });

  /**
   * 【テスト対象】ボタンの置き場所
   * 【期待結果】ボタンは、質問の領域の見出しの直後、質問のまとまりより前にある
   */
  it('should place the button before the question sets', async () => {
    const region = await openWith(wireRecord({ question_sets: [wireQuestionSet(1)] }));

    const button = within(region).getByRole('button', { name: '質問を作る' });
    const sets = within(region).getByRole('list', { name: '質問のまとまり' });
    expect(button.compareDocumentPosition(sets) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
});

describe('QuestionRegion: asking for questions', () => {
  /**
   * 【ユーザーストーリー】
   * 会議のあとに「会議の記録」で「質問を作る」を押すと、依頼が 1 回だけ送られ、応答が返るまでボタンは押せない。
   * 受け付けられると、会議の記録を読み直して、質問の作成状況（待機中）が表示される
   *
   * 【期待結果】
   * - POST /api/meetings/{会議番号}/question-sets が 1 回だけ送られる（二度押しでも 1 回）
   * - 応答を待つ間、ボタンは押せない
   * - 応答のあと、記録を読み直し、作成状況「待機中」が出る。ジョブがある間、ボタンは押せないまま
   */
  it('should send one request, disable the button until the answer, then show the status', async () => {
    let accept: () => void = () => undefined;
    answers.questionRequest = () =>
      new Promise<Response>((resolve) => {
        accept = () => resolve(questionAccepted());
      });
    const user = userEvent.setup();
    await openWith(wireRecord());
    const button = await createButton();

    await user.click(button);
    await user.click(button);

    expect(answers.questionRequests).toBe(1);
    expect(button).toBeDisabled();

    answers.record = () => Promise.resolve(jsonResponse(wireRecord({ jobs: [wireQuestionJob()] })));
    accept();

    const region = await questionRegion();
    await waitFor(() => expect(within(region).getByText('待機中')).toBeInTheDocument());
    expect(answers.recordRequests).toBe(2);
    expect(within(region).getByRole('button', { name: '質問を作る' })).toBeDisabled();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  /**
   * 【テスト対象】依頼のあとの読み直しが、通知による読み直しに追い越されたとき
   * 【テスト内容】押したあとの読み直し（1 回目）の応答を待つ間に、質問の作成ジョブが待機中になった通知が届き、
   *            2 回目の読み直しが始まる。1 回目の応答（ジョブの無い古い記録）が先に返り、捨てられる
   * 【期待結果】2 回目の応答が画面に入るまで、「質問を作る」は押せないまま（押せる状態が一瞬も見えない）
   */
  it('should keep the button disabled until the newest reload reaches the screen', async () => {
    const user = userEvent.setup();
    const region = await openAndConnect(wireRecord());
    const pending: ((record: Record<string, unknown>) => void)[] = [];
    answers.record = () =>
      new Promise<Response>((resolve) => {
        pending.push((record) => resolve(jsonResponse(record)));
      });
    const button = within(region).getByRole('button', { name: '質問を作る' });

    await user.click(button);
    await waitFor(() => expect(pending).toHaveLength(1));
    receive(questionJobNotice('queued'));
    await waitFor(() => expect(pending).toHaveLength(2));

    await act(async () => pending[0](wireRecord()));
    expect(button).toBeDisabled();

    await act(async () => pending[1](wireRecord({ jobs: [wireQuestionJob()] })));
    await waitFor(() => expect(within(region).getByText('待機中')).toBeInTheDocument());
    expect(button).toBeDisabled();
  });

  /**
   * 【テスト対象】キーボードだけでの依頼
   * 【テスト内容】Tab だけで「質問を作る」へ移り、Enter で押す。別の記録で、Space でも押す
   * 【期待結果】Tab でたどり着ける。Enter でも Space でも依頼が送られる
   */
  it.each([
    ['Enter', '{Enter}'],
    ['Space', ' '],
  ])('should send the request when the button is pressed with %s', async (_key, keys) => {
    const user = userEvent.setup();
    await openWith(wireRecord());
    const button = await createButton();

    for (let count = 0; count < 10 && document.activeElement !== button; count += 1) {
      await user.tab();
    }
    expect(button).toHaveFocus();
    await user.keyboard(keys);

    await waitFor(() => expect(answers.questionRequests).toBe(1));
  });

  /**
   * 【テスト対象】依頼が断られたとき
   * 【テスト内容】字幕が 0 件だった（QUESTION_NO_CONTENT、409）。画面の記録は字幕があるつもりでいた
   * 【期待結果】お知らせ帯に、何が起きたかとエラーコードが出る。記録を読み直す（状態の食い違いを直す）。
   *            ボタンは、読み直した記録のとおりに戻る（字幕があれば押せる）
   */
  it('should show the refusal in the notice band and reload the record', async () => {
    answers.questionRequest = () => Promise.resolve(refusal('QUESTION_NO_CONTENT'));
    const user = userEvent.setup();
    await openWith(wireRecord());
    const button = await createButton();

    await user.click(button);

    const alert = await within(noticeArea()).findByRole('alert');
    expect(alert).toHaveTextContent('字幕が 1 件も無いため、質問を作れません。');
    expect(alert).toHaveTextContent('QUESTION_NO_CONTENT');
    await waitFor(() => expect(button).toBeEnabled());
    expect(answers.recordRequests).toBe(2);
  });

  /**
   * 【テスト対象】断られたお知らせの消え方
   * 【テスト内容】断られたあと、もう一度押して、受け付けられる
   * 【期待結果】次の依頼を始めた時点で、お知らせ帯の断られたお知らせが消える
   */
  it('should clear the refusal when the user asks again', async () => {
    answers.questionRequest = () => Promise.resolve(refusal('MEETING_NOT_FOUND'));
    const user = userEvent.setup();
    await openWith(wireRecord());
    const button = await createButton();
    await user.click(button);
    await within(noticeArea()).findByRole('alert');
    await waitFor(() => expect(button).toBeEnabled());

    answers.questionRequest = () => Promise.resolve(questionAccepted());
    await user.click(button);

    await waitFor(() => expect(within(noticeArea()).queryByRole('alert')).not.toBeInTheDocument());
  });
});

describe('QuestionRegion: when making questions fails', () => {
  /**
   * 【ユーザーストーリー】
   * 質問の作成に失敗すると、質問の領域の中に、何が起きたかと、次に行う操作（もう一度、質問を作るボタンを
   * 押す）が出る。利用者は、もう一度「質問を作る」を押せる
   *
   * 【期待結果】
   * - 質問の領域の中のエラー（role=alert）に、画面側の文言とエラーコードが出る。サーバーが書いた文面は出さない
   * - お知らせ帯には出さない（領域の中のパターン）
   * - 「質問を作る」は押せる
   */
  it('should show what happened and what to do inside the region', async () => {
    const region = await openAndConnect(wireRecord({ jobs: [wireQuestionJob({ status: 'running' })] }));
    answers.record = () => Promise.resolve(jsonResponse(wireRecord()));

    receive(questionJobNotice('failed'));
    receive(errorNotice('QUESTION_WORKER_STOPPED'));

    const alert = await within(region).findByRole('alert');
    expect(alert).toHaveTextContent('質問を作る処理が止まったため、質問を作れませんでした。');
    expect(alert).toHaveTextContent('もう一度、質問を作るボタンを押してください。');
    expect(alert).toHaveTextContent('QUESTION_WORKER_STOPPED');
    expect(region).not.toHaveTextContent('サーバーが書いた');
    expect(within(noticeArea()).queryByRole('alert')).not.toBeInTheDocument();
    await waitFor(() => expect(within(region).getByRole('button', { name: '質問を作る' })).toBeEnabled());
  });

  /**
   * 【テスト対象】やり直し
   * 【テスト内容】失敗の表示が出ているときに、「質問を作る」を押す
   * 【期待結果】押した時点で、失敗の表示が消える（やり直しが始まると消える）。依頼が送られる
   */
  it('should clear the failure when the user asks again', async () => {
    let accept: () => void = () => undefined;
    answers.questionRequest = () =>
      new Promise<Response>((resolve) => {
        accept = () => resolve(questionAccepted());
      });
    const user = userEvent.setup();
    const region = await openAndConnect(wireRecord());
    receive(errorNotice('QUESTION_GENERATION_FAILED'));
    await within(region).findByRole('alert');

    await user.click(within(region).getByRole('button', { name: '質問を作る' }));

    expect(within(region).queryByRole('alert')).not.toBeInTheDocument();
    expect(answers.questionRequests).toBe(1);
    accept();
    await waitFor(() => expect(answers.recordRequests).toBe(1));
  });

  /**
   * 【テスト対象】ほかの画面で押された、やり直し
   * 【テスト内容】失敗の表示が出ているときに、この会議の質問の作成ジョブが待機中になった通知が届く
   * 【期待結果】失敗の表示が消える
   */
  it('should clear the failure when questions are being made again', async () => {
    const region = await openAndConnect(wireRecord());
    receive(errorNotice('QUESTION_SAVE_FAILED'));
    await within(region).findByRole('alert');
    answers.record = () => Promise.resolve(jsonResponse(wireRecord({ jobs: [wireQuestionJob()] })));

    receive(questionJobNotice('queued'));

    await waitFor(() => expect(within(region).queryByRole('alert')).not.toBeInTheDocument());
    await waitFor(() => expect(within(region).getByText('待機中')).toBeInTheDocument());
  });

  /**
   * 【テスト対象】失敗の表示を消さない通知
   * 【テスト内容】失敗の表示が出ているときに、別の会議の質問の作成ジョブが待機中になった通知と、
   *            この会議の要約の作成ジョブが作成中になった通知が届く
   * 【期待結果】どちらでも、失敗の表示は残る（この会議の質問のやり直しではないため）
   */
  it.each([
    ['questions of another meeting', { meeting_id: 'other', ...wireQuestionJob({ status: 'queued' }) }],
    ['the summary of this meeting', { meeting_id: 'abc123', ...wireJob({ job_type: 'summary', status: 'running' }) }],
  ])('should keep the failure when a job of %s starts', async (_what, job) => {
    const region = await openAndConnect(wireRecord());
    receive(errorNotice('QUESTION_GENERATION_FAILED'));
    await within(region).findByRole('alert');

    receive({ type: 'job.status_changed', ...job });

    // 通知のあとの読み直し（この会議の通知のとき）が済むのを待つ
    await act(async () => Promise.resolve());
    await waitFor(() => expect(answers.recordRequests).toBe(job.meeting_id === 'abc123' ? 1 : 0));
    expect(within(region).getByRole('alert')).toHaveTextContent('QUESTION_GENERATION_FAILED');
  });

  /**
   * 【テスト対象】作成ジョブが残っている間の失敗の通知
   * 【テスト内容】画面の記録が、まだ作成中の質問の作成ジョブを持つ間に、失敗の通知が届く。
   *            そのあと、ジョブが失敗になった通知で記録を読み直す（ジョブは無くなる）
   * 【期待結果】記録がジョブを持つ間は、失敗を出さず、作成状況を出す。読み直しが済むと、失敗を出す
   */
  it('should hold back the failure while the record still has the questions job', async () => {
    const region = await openAndConnect(wireRecord({ jobs: [wireQuestionJob({ status: 'running' })] }));

    receive(errorNotice('QUESTION_WORKER_STOPPED'));
    await act(async () => Promise.resolve());

    expect(within(region).queryByRole('alert')).not.toBeInTheDocument();
    expect(within(region).getByText('作成中')).toBeInTheDocument();

    answers.record = () => Promise.resolve(jsonResponse(wireRecord()));
    receive(questionJobNotice('failed'));

    expect(await within(region).findByRole('alert')).toHaveTextContent('QUESTION_WORKER_STOPPED');
    expect(within(region).queryByText('作成中')).not.toBeInTheDocument();
  });

  /**
   * 【テスト対象】一覧に無い、質問のエラーコード
   * 【期待結果】システムエラーの汎用の文言と、エラーコードを、質問の領域の中に出す
   */
  it('should fall back to a generic wording for an unknown question error code', async () => {
    const region = await openAndConnect(wireRecord());

    receive(errorNotice('QUESTION_FUTURE_FAILURE'));

    const alert = await within(region).findByRole('alert');
    expect(alert).toHaveTextContent('問題が起きました。');
    expect(alert).toHaveTextContent('QUESTION_FUTURE_FAILURE');
  });

  /**
   * 【テスト対象】関係の無いエラーの通知
   * 【テスト内容】別の会議の質問の失敗と、この会議の字幕の処理のエラー・要約の失敗
   * 【期待結果】質問の領域には、エラーを出さない
   */
  it('should ignore failures of other meetings and errors that are not about questions', async () => {
    const region = await openAndConnect(wireRecord());

    receive(errorNotice('QUESTION_WORKER_STOPPED', 'other'));
    receive(errorNotice('SUBTITLE_SAVE_FAILED'));
    receive(errorNotice('SUMMARY_WORKER_STOPPED'));

    // 通知の処理が済むのを待つ（無視した通知は、表示を変えない）
    await act(async () => Promise.resolve());
    expect(within(region).queryByRole('alert')).not.toBeInTheDocument();
  });
});

describe('QuestionRegion: when the questions are ready', () => {
  /**
   * 【ユーザーストーリー】
   * 利用者が「質問を作る」を押し、画面を開いたまま待つと、作成状況（作成中）が出て、作成が終わると、
   * 新しい質問のまとまりが表示され、「質問を作る」をまた押せるようになる
   *
   * 【期待結果】
   * - 作成中の通知で「作成中」が出る
   * - 完了の通知で記録を読み直し、新しいまとまり（英語と日本語）が、前のまとまりより先に並ぶ
   * - 「質問を作る」が押せる状態へ戻る
   */
  it('should show the new set and enable the button again after the job finishes', async () => {
    const user = userEvent.setup();
    const region = await openAndConnect(wireRecord({ question_sets: [wireQuestionSet(1)] }));
    answers.record = () =>
      Promise.resolve(
        jsonResponse(wireRecord({ question_sets: [wireQuestionSet(1)], jobs: [wireQuestionJob()] })),
      );

    await user.click(within(region).getByRole('button', { name: '質問を作る' }));
    await waitFor(() => expect(within(region).getByText('待機中')).toBeInTheDocument());

    answers.record = () =>
      Promise.resolve(
        jsonResponse(
          wireRecord({ question_sets: [wireQuestionSet(1)], jobs: [wireQuestionJob({ status: 'running' })] }),
        ),
      );
    receive(questionJobNotice('running'));
    await waitFor(() => expect(within(region).getByText('作成中')).toBeInTheDocument());

    answers.record = () =>
      Promise.resolve(jsonResponse(wireRecord({ question_sets: [wireQuestionSet(2), wireQuestionSet(1)] })));
    receive(questionJobNotice('succeeded'));

    expect(await within(region).findByText('Question 2-1?')).toBeInTheDocument();
    const sets = within(region).getAllByRole('listitem', { name: /^質問のまとまり/ });
    expect(sets.map((item) => item.getAttribute('data-set-number'))).toEqual(['2', '1']);
    expect(within(region).queryByText('作成中')).not.toBeInTheDocument();
    expect(within(region).getByRole('button', { name: '質問を作る' })).toBeEnabled();
  });
});

describe('QuestionRegion: leaving the screen', () => {
  /**
   * 【テスト対象】応答を待つ間に、画面を離れたとき
   * 【テスト内容】「質問を作る」を押し、応答が返る前に「一覧へ戻る」で「会議の一覧」へ移る。そのあとで、依頼が断られる
   * 【期待結果】移った先の画面のお知らせ帯に、断られたお知らせを出さない（離れた画面の出来事を、ほかの画面へ持ち込まない）
   */
  it('should not post the refusal on the next screen after leaving', async () => {
    let refuse: () => void = () => undefined;
    answers.questionRequest = () =>
      new Promise<Response>((resolve) => {
        refuse = () => resolve(refusal('QUESTION_NO_CONTENT'));
      });
    const user = userEvent.setup();
    await openWith(wireRecord());
    await user.click(await createButton());

    await user.click(screen.getByRole('link', { name: '一覧へ戻る' }));
    await screen.findByRole('heading', { level: 2, name: '会議の一覧' });
    await act(async () => refuse());
    await act(async () => Promise.resolve());

    expect(within(noticeArea()).queryByRole('alert')).not.toBeInTheDocument();
  });

  /**
   * 【テスト対象】断られたお知らせが出ているときに、画面を離れたとき
   * 【期待結果】「会議の一覧」へ移ると、お知らせ帯の断られたお知らせが消える
   */
  it('should clear the refusal when the user leaves the screen', async () => {
    answers.questionRequest = () => Promise.resolve(refusal('QUESTION_NO_CONTENT'));
    const user = userEvent.setup();
    await openWith(wireRecord());
    const button = await createButton();
    await user.click(button);
    await within(noticeArea()).findByRole('alert');
    await waitFor(() => expect(button).toBeEnabled());

    await user.click(screen.getByRole('link', { name: '一覧へ戻る' }));

    await screen.findByRole('heading', { level: 2, name: '会議の一覧' });
    expect(within(noticeArea()).queryByRole('alert')).not.toBeInTheDocument();
  });
});
