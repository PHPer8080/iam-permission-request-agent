# IAM Permission Request Agent

AI agent system to automate and support the GCP IAM permission design and request process.
It understands user intent, proposes permission designs based on the principle of least privilege, and automates recording of request history and Slack notifications.

## 📖 Overview

This system consists of the following three main components:

1.  **IAM Agent Service (Backend)**: An AI agent running on Vertex AI Agent Engine. It handles core logic such as permission design, history search, and log recording.
2.  **IAM Agent Chat UI (Frontend)**: A chat interface using Chainlit. Users interact with the agent from here. It runs on Cloud Run.
3.  **Slack Webhook (Utility)**: A Cloud Functions service for notifying request results to Slack.

### Key Features

*   **Permission Design Support**: Proposes appropriate IAM roles based on the principle of least privilege from user requests in natural language.
*   **Request History Management**: Automated recording to BigQuery and history search.
*   **Notification Integration**: Notification of request details to Slack (with approval button).
*   **Security**: Input validation and guardrails using Model Armor.
*   **Context Maintenance**: Context maintenance between sessions using Memory Bank.

## 🛠️ Tech Stack

*   **Language**: Python 3.12+
*   **Agent Framework**: [Google ADK (Agent Development Kit)](https://google.github.io/adk-docs/) v1.19.0
*   **AI Platform**: Vertex AI Agent Engine, Vertex AI Memory Bank
*   **Frontend**: Chainlit (on Cloud Run)
*   **Serverless**: Cloud Functions Gen2
*   **Data Warehouse**: BigQuery
*   **Security**: Model Armor
*   **Package Manager**: uv

## 📁 Directory Structure

The main file structure of the project is as follows:

```
.
├── deploy.sh                        # Integrated deployment script for the entire system
│
├── agent_logs/               # [Data] DDL for BigQuery
│   └── application_history.sql      # Request history table definition
│
├── iam-agent-service/               # [Backend] IAM Agent Service (Vertex AI Agent Engine)
│   ├── app/
│   │   ├── agent.py                 # Agent entry point
│   │   ├── config.py                # Environment variables and constant settings
│   │   ├── agents/                  # Definitions of each specialized agent
│   │   │   ├── reception_agent.py   # In charge of reception and search
│   │   │   ├── architect_agent.py   # In charge of permission design
│   │   │   └── ops_agent.py         # In charge of application and notification
│   │   ├── tools/                   # Tools used by agents
│   │   │   ├── bigquery_tools.py    # BigQuery operations
│   │   │   ├── iam_tools.py         # IAM information search
│   │   │   └── slack_tools.py       # Slack notification
│   │   └── guards/                  # Guardrail definitions
│   │       └── iam_guardrail.py     # Model Armor integration
│   ├── eval/                        # Evaluation dataset and scripts
│   │   ├── evaluation.py            # Evaluation execution script
│   │   └── iam.evalset.json         # Evaluation dataset
│   ├── deploy.py                    # Agent Engine deployment script
│   ├── pyproject.toml               # Python dependency definition
│   └── uv.lock
│
├── iam-agent-chatui/                # [Frontend] Chat UI (Chainlit on Cloud Run)
│   ├── app.py                       # Chainlit application main body
│   ├── Dockerfile                   # Container definition
│   └── deploy.sh                    # (Old) Individual deployment script *Currently use root deploy.sh
│
└── slack-webhook/                   # [Utility] Webhook for Slack notification (Cloud Functions)
    ├── main.py                      # Webhook processing logic
    └── requirements.txt             # Dependency definition
```

## 🚀 Deployment Steps

You can deploy the entire system at once using `deploy.sh` in the repository root.

### Prerequisites

1.  **Prepare GCP Project**: Create a project and enable billing.
2.  **Create Service Account and Grant Permissions**:
    The service account used for deployment requires the following roles:

    *   Vertex AI User (`roles/aiplatform.user`)
    *   Model Armor User (`roles/modelarmor.user`)
    *   BigQuery Data Editor (`roles/bigquery.dataEditor`)
    *   BigQuery Job User (`roles/bigquery.jobUser`)
    *   Cloud Run Developer (`roles/run.developer`)
    *   Cloud Functions Developer (`roles/cloudfunctions.developer`)
    *   Storage Admin (`roles/storage.admin`)
    *   Service Account User (`roles/iam.serviceAccountUser`)
    *   Service Usage Consumer (`roles/serviceusage.serviceUsageConsumer`)
    *   Secret Manager Secret Accessor (`roles/secretmanager.secretAccessor`)

3.  **Register Webhook URL to Secret Manager (Manual)**:
    Please register the Webhook URL for Slack notifications to Secret Manager with the name `ai_agent_notify_webhook`.
    (Cloud Functions retrieves the URL from here)

    **[Steps to Get Webhook URL]**
    1.  Access [Slack App Management](https://api.slack.com/apps) and select **Create New App** > **From scratch**.
    2.  Enter App Name, select the Workspace to install, and click **Create App**.
    3.  Select **Incoming Webhooks** from the left menu and turn **Activate Incoming Webhooks** to On.
    4.  Click **Add New Webhook to Workspace**, select the notification channel, and allow it.
    5.  Copy the generated Webhook URL.

    ```bash
    # Enable Secret Manager API (Required before creating secrets)
    gcloud services enable secretmanager.googleapis.com

    # Create secret
    echo -n "https://hooks.slack.com/services/..." | gcloud secrets create ai_agent_notify_webhook --data-file=-
    ```

4.  **Set Application Default Credentials (ADC)**:
    ADC configuration is required for the Python SDK to access GCP resources.
    Execute the following command in the environment where deployment is performed to log in.

    ```bash
    gcloud config set account <YOUR_EMAIL>
    gcloud config set project <PROJECT_ID>
    gcloud config set api_endpoint_overrides/modelarmor "https://modelarmor.us-central1.rep.googleapis.com/"
    gcloud auth application-default login
    ```

### Execute Deployment

```bash
# Grant execution permission
chmod +x deploy.sh

# Execute deployment
./deploy.sh <PROJECT_ID> <SERVICE_ACCOUNT_EMAIL>
```

#### About Authentication Settings and Identity-Aware Proxy (IAP)

By default, `iam-agent-chatui` is deployed with **authentication required (`--no-allow-unauthenticated`)** for security.

**1. For Safe Use (Recommended: Enable IAP)**
1.  Configure [API & Services] > [OAuth Consent Screen] in the GCP Console (Required).
2.  After executing `deploy.sh`, enable IAP for `iam-agent-chatui` from the Cloud Run console or IAP management screen.
    *   *If the checkbox is not displayed, please create an IAP service account with the following command and check again.*
        ```bash
        gcloud beta services identity create --service=iap.googleapis.com --project=<PROJECT_ID>
        ```
3.  Grant the `IAP-secured Web App User` role to users in the IAP management screen.

**2. For Temporary Operation Check (Public without Authentication)**
If IAP settings do not work well or if you want to check the operation quickly, change the following line in `deploy.sh` and redeploy.
Since this makes it accessible to anyone on the internet, **please be sure to revert it after testing.**

```bash
# Around line 183 of deploy.sh
--no-allow-unauthenticated \
  ↓
--allow-unauthenticated \
```

The script deploys in the following order:

1.  **Enable APIs**: Enable necessary GCP APIs at once.
2.  **Slack Webhook**: Deploy to Cloud Functions.
3.  **BigQuery**: Automatically create datasets and tables.
4.  **IAM Agent Service**: Deploy to Vertex AI Agent Engine (automatically link Webhook URL).
5.  **IAM Agent Chat UI**: Deploy to Cloud Run (automatically link the created Agent Engine ID).

### Operation Check

After deployment is complete, access the displayed Chat UI URL (Cloud Run Service URL) and enter the following prompt to check the operation.

```text
email：test@sample.com
GCP ProjectID：{Deployed Project ID}
reasn：I want to view sales materials on GCS
```

## 💻 Local Environment Setup Steps

### Prerequisites

*   Python 3.12 or higher
*   [uv](https://github.com/astral-sh/uv) (Package manager)
*   Google Cloud SDK (`gcloud` command)
*   Docker (For Chat UI build confirmation)

### 1. Common Settings

Authenticate to GCP.

```bash
gcloud auth application-default login
```

### 2. Local Execution of IAM Agent Service (Backend)

Start Agent Engine locally and check operation with Visual Builder.

```bash
cd iam-agent-service
uv sync
```

**Environment Variable Settings:**

Create a `.env` file or set with the export command.

| Variable Name | Required | Default Value | Description |
| :--- | :--: | :--- | :--- |
| `GOOGLE_CLOUD_PROJECT` | ✅ | - | GCP Project ID |
| `GOOGLE_CLOUD_REGION` | - | `us-central1` | Region |
| `SLACK_WEBHOOK_URL` | ✅ | - | Slack Webhook URL for notification |
| `BQ_TABLE` | - | `application_history` | Table for application history |
| `BQ_LOG_DATASET` | - | `agent_logs` | Dataset for agent logs |
| `BQ_LOG_TABLE` | - | `iam_agent_sessions` | Table for agent logs |
| `STAGING_BUCKET` | - | `gs://{PROJECT_ID}-adk-staging` | Bucket for temporary files |

```bash
export GOOGLE_CLOUD_PROJECT="your-project-id"
export SLACK_WEBHOOK_URL="https://hooks.slack.com/services/..."
```

**Start Agent:**

```bash
cd iam-agent-service
uv run adk web --reload_agents
```

### 3. Local Execution of IAM Agent Chat UI (Frontend)

Connect from the local Chat UI to the deployed Agent Engine.

```bash
cd iam-agent-chatui
uv sync
```

**Environment Variable Settings:**

| Variable Name | Required | Default Value | Description |
| :--- | :--: | :--- | :--- |
| `GOOGLE_CLOUD_PROJECT` | ✅ | - | GCP Project ID |
| `GOOGLE_CLOUD_REGION` | - | `us-central1` | Region |
| `AGENT_NAME` | ✅ | - | Resource name of the Agent Engine to connect to |

*   Format of `AGENT_NAME`: `projects/<PROJECT_NUMBER>/locations/<REGION>/reasoningEngines/<AGENT_ID>`
(Can be obtained from deployment logs or GCP Console)

```bash
export GOOGLE_CLOUD_PROJECT="your-project-id"
export AGENT_NAME="projects/123456789012/locations/us-central1/reasoningEngines/12345678-1234-1234-1234-123456789012"
```

**Start Application:**

```bash
chainlit run app.py --port 8080
```
