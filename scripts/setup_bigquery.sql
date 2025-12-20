-- BigQueryテーブル作成SQL
-- IAM申請履歴テーブル

CREATE TABLE IF NOT EXISTS `agent_logs.application_history` (
  application_id STRING NOT NULL,
  project_id STRING NOT NULL,
  user_email STRING NOT NULL,
  role STRING NOT NULL,
  status STRING NOT NULL,  -- pending, approved, rejected
  reason STRING,
  requested_at TIMESTAMP NOT NULL,
  approved_at TIMESTAMP,
  approved_by STRING,
  created_at TIMESTAMP NOT NULL,
  updated_at TIMESTAMP NOT NULL
)
PARTITION BY DATE(created_at)
CLUSTER BY project_id, user_email
OPTIONS (
  description = "IAM申請履歴テーブル"
);
