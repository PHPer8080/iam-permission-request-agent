-- Copyright 2025 Google LLC
--
-- Licensed under the Apache License, Version 2.0 (the "License");
-- you may not use this file except in compliance with the License.
-- You may obtain a copy of the License at
--
--     http://www.apache.org/licenses/LICENSE-2.0
--
-- Unless required by applicable law or agreed to in writing, software
-- distributed under the License is distributed on an "AS IS" BASIS,
-- WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
-- See the License for the specific language governing permissions and
-- limitations under the License.

-- BigQuery Table Creation SQL
-- IAM Application History Table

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
  description = "IAM Application History Table"
);
