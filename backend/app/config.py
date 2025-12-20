# Copyright 2025 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

import logging
import os

logger = logging.getLogger(__name__)


class Config:
    @property
    def project_id(self):
        return os.getenv("GOOGLE_CLOUD_PROJECT")

    @property
    def region(self):
        return os.getenv("GOOGLE_CLOUD_LOCATION", "us-central1")

    @property
    def staging_bucket(self):
        default_bucket = f"gs://{self.project_id}-adk-staging" if self.project_id else ""
        return os.getenv("STAGING_BUCKET", default_bucket)

    @property
    def bq_table(self):
        return os.getenv("BQ_TABLE", "application_history")

    @property
    def bq_log_dataset(self):
        return os.getenv("BQ_LOG_DATASET", "agent_logs")

    @property
    def bq_log_table(self):
        return os.getenv("BQ_LOG_TABLE", "iam_agent_sessions")
