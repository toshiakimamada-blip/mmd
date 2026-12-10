"""複数の部品が使う、判定の語・作成ジョブの種類・既定の値。1 か所に定義する。

部品ごとに同じ値を定義し直すと、片方だけ直す事故が起きる。ここを正とし、各部品が取り込む。
"""

from typing import Final

# 目標への判定の語。字幕の遅れと 2 時間連続の動作は、「測り直し」も取る。
RESULT_OK: Final = "目標に届いた"
RESULT_NG: Final = "目標に届かない"
RESULT_REDO: Final = "測り直し"
RESULT_UNMEASURED: Final = "未測定"
# メモリだけが取る。届いたと言える場面だけを測れて、配分が最も厳しい場面などを測れていない。
RESULT_PARTIAL: Final = "一部だけ測定"

# 作成ジョブの種類（処理ログの job_type）。
QUESTION_JOB: Final = "questions"
SUMMARY_JOB: Final = "summary"

# 字幕の遅れの目標（秒）。要件の性能の目標。
DEFAULT_LIMIT_SECONDS: Final = 10.0
# 字幕の間隔の基準（秒）。設計書に無い、この集計コマンドで決めた仮置きの値。これを超えて字幕が
# 1 件も出ない箇所を数える。
DEFAULT_GAP_SECONDS: Final = 180.0
