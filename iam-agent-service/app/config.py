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
