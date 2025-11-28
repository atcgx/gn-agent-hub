# 🎫 End-to-End Fault-Tolerant GenAI Agent System

This repository contains the solution for the take-home assessment, which demonstrates skills in API development, GenAI agent construction (using Azure OpenAI), fault tolerance, CI/CD pipelines, and infrastructure as code.

***

## 📂 Project Structure

The project is organized into distinct components. Based on your setup, the structure includes:

```
├── infra/
│   ├── main.tf          # Terraform: Azure resource definitions
│   ├── variables.tf     # Terraform: Input variables
│   └── outputs.tf       # Terraform: Output definitions
├── pr-review-bot/
│   ├── .github/
│   │   └── workflows/
│   │       └── ai-pr-reviewer.yml # GitHub Action: CI/CD pipeline
│   ├── analyze_pr.py    # Part 3: AI PR Reviewer Script
│   └── test_ai_reviewer.py # Part 3: Unit Test Suite
├── .env                  # Environment variables (API Keys & Config)
├── requirements.txt      # All Python dependencies (API & Agent)
├── server.py             # Part 1: Mock Ticketing API (FastAPI)
└── agent.py              # Part 2: GenAI Agent Client (Azure Backend)
```

***

## 🌎 Global Project Setup

The following steps are required to set up the necessary Python environment for all code components.

### ⚙️ Prerequisites

* **Python 3.10+**
* **Git**

### 🛠️ Installation

1. **Clone the Repository:**
   ```
   git clone https://github.com/atcgx/gn-agent-hub
   cd gn-agent-hub
   ```

2. **Create and Activate a Virtual Environment (Recommended):**
   ```
   python -m venv venv
   source venv/bin/activate  # On Linux/macOS
   # .\venv\Scripts\activate # On Windows (PowerShell)
   ```

3. **Install Dependencies:**
   All required packages are listed in the **`requirements.txt`** file.
   ```
   pip install -r requirements.txt
   ```

4. **Configure Environment Variables (.env):**
   Create a file named `.env` in the project root. This is **critical** for the Agent to function.

   ```
   # --- Server Configuration ---
   TICKET_API_URL=http://localhost:8000

   # --- Azure OpenAI Configuration ---
   AZURE_OPENAI_API_KEY=your_azure_api_key_here
   AZURE_OPENAI_ENDPOINT=https://your-resource-name.openai.azure.com/
   AZURE_OPENAI_API_VERSION=2024-12-01-preview
   AZURE_DEPLOYMENT_NAME=gpt-4o-mini
   ```

***

## Part 1: Mock Ticketing API (FastAPI Server)

This component (`server.py`) is an in-memory HTTP API that simulates a support ticketing system. It correctly implements **CRUD operations** and strictly enforces required business logic errors (**404 Not Found** and **422 Unprocessable Entity**).

### 🚀 How to Run the Server

1. **Ensure your virtual environment is active.**
2. **Execute the following command from the project root:**

   ```
   uvicorn server:app --reload --port 8000
   ```

The server will be available at: **`http://127.0.0.1:8000`**

### 🔬 Testing and Verification

The recommended way to verify the API is using the built-in **Interactive API Docs (Swagger UI)**.

*   **Access:** Navigate to **`http://127.0.0.1:8000/docs`** in your browser.
*   **Pre-loaded Data:** The server starts with **3 dummy tickets** to facilitate immediate testing.
*   **Business Logic Verification:** The Swagger UI allows you to verify key constraints interactively:
    *   **Validation (422):** Confirm that setting a status to `RESOLVED` is rejected if the `comments` field is missing.
    *   **Security (422):** Confirm that invalid status updates (e.g., "DONE") are rejected.
    *   **Reliability (404):** Confirm that operations on non-existent ticket IDs return the correct error response.

**Note on IDs:**
The system generates **UUIDs** (e.g., `a1b2c3d4...`). You must copy the actual UUID from the `GET /tickets` response list to test updates or deletions.

***

## Part 2: GenAI Agent (Client)

This section implements the fault-tolerant GenAI agent (`agent.py`). Its core focus is the demonstration of **Intelligent Business Logic Error Handling** and integration with **Azure OpenAI**.

### 🔑 Configuration

The agent requires the **Azure OpenAI** credentials defined in your `.env` file (see Global Project Setup). It specifically uses the **Agents SDK** pattern adapted for Azure backends.

### 🚀 How to Run the Agent

1.  **Ensure the Mock API server is running** on `http://127.0.0.1:8000`.

   > **⚠️ Important:** Run the server **without** the `--reload` flag (`uvicorn server:app --port 8000`) if possible. Using `--reload` causes the server to restart (and wipe memory) whenever the agent script runs, which might break the demo flow if concurrent.

2.  **Run the agent script:**
   ```
   python agent.py
   ```
   
   **This launches the Interactive CLI.** You will see a prompt (`You:`) where you can type requests freely.

   *   **Interactive Mode:** Type natural language commands like *"Create a ticket for a broken printer"* or *"Show me all open tickets"*.
   *   **Demo Mode:** Type `demo` to automatically run a pre-scripted suite of scenarios that verify all fault-tolerance capabilities in sequence.

### 🤖 Agent Orchestration Scenarios

The agent successfully handles complex requests and recovers from errors:

| Scenario | Agent Goal | Key Demonstration |
| :--- | :--- | :--- |
| **Success:** "Create a new ticket about a noisy fan." | Call `create_ticket` tool. | Correct tool selection and execution. |
| **Intelligent 422:** "Update ticket a1b2... to have status 'PROGRESS'." | Call `update_ticket`. API returns **422 Invalid Status**. | Agent interprets the API error detail to clearly explain that 'PROGRESS' is invalid and lists the correct valid options. |
| **Intelligent 404:** "Update ticket f00b00r to CLOSED." | Call `update_ticket`. API returns **404 Not Found**. | Agent reports clearly that **"Ticket f00b00r does not exist."** |

***

## Part 3: PR Review Bot Using LLMs (CI/CD)

This component implements an automated code review agent using **GitHub Actions** and **Azure OpenAI**. It triggers on every Pull Request to analyze diffs and post constructive feedback directly on the PR timeline.

### 📁 Components

*   **`analyze_pr.py`**: The core logic script. It fetches the PR diff, filters out noise (lock files, assets), sends the code to the Azure LLM, and manages comment posting.
*   **`test_ai_reviewer.py`**: A unit test suite using `unittest.mock` to verify the bot's logic (Mocking GitHub & Azure) without needing real API calls.
*   **`.github/workflows/ai-pr-reviewer.yml`**: The CI/CD pipeline configuration. It defines the trigger rules (`on: pull_request`) and passes the Azure secrets to the script.

### ⚙️ Setup & Configuration

1.  **Verify Workflow File:**
    Ensure the workflow file exists at: `.github/workflows/ai-pr-reviewer.yml`

2.  **Configure Secrets:**
    To enable the bot, you must configure the Azure secrets in your repository:
    *   Navigate to **Settings** > **Secrets and variables** > **Actions**.
    *   Click **New repository secret**.
    *   Add the following secrets (matching your `.env` values):
        *   `AZURE_OPENAI_API_KEY`
        *   `AZURE_OPENAI_ENDPOINT`
        *   `AZURE_OPENAI_API_VERSION`
        *   `AZURE_DEPLOYMENT_NAME` (Optional, defaults to `gpt-4o-mini`)

### 🚀 How to Trigger the Bot

1.  **Create a new branch:**
    ```
    git checkout -b feature/test-ai-review
    ```

2.  **Make a code change:**
    Run these commands to create a file with an obvious bug and commit it:
    ```
    echo "def faulty_logic(x): return x / 0" > buggy_code.py
    git add buggy_code.py
    git commit -m "test: add buggy code to trigger AI"
    ```

3.  **Push the branch:**
    ```
    git push -u origin feature/test-ai-review
    ```

4.  **Create the Pull Request (Crucial Step):**
    *   **The bot will NOT run until a PR exists.**
    *   Go to your repository on GitHub.
    *   Click **"Compare & pull request"** on the banner that appears.
    *   Click **"Create pull request"**.

5.  **View Results:**
    *   Go to the **Actions** tab to see the `test` job pass, followed by the `review` job.
    *   Check the **PR Conversation** tab to see the AI's review comment.

### 🛡️ Quality Assurance

The system includes a dedicated test suite to ensure reliability. You can run these tests locally:

```
python test_ai_reviewer.py
```

*(Expected output: `Ran 6 tests in 0.0Xs OK`)*

***

## Part 4: Terraform Skeleton (Azure)

This section provides a production-grade **Infrastructure as Code (IaC)** configuration to deploy the Mock Ticketing API to Microsoft Azure. It leverages **Azure App Service (Linux)** and the **F1 Free Tier**.

### 📁 Components

The configuration is located in the `infra/` directory:

*   **`main.tf`**: Defines the core infrastructure resources. Includes a custom startup command (`gunicorn -w 4 ... server:app`) to ensure the FastAPI application initializes correctly in production.
*   **`variables.tf`**: Customizable inputs (Region, Resource Group).
*   **`outputs.tf`**: Exports the final HTTPS endpoint.

### 🚀 Validation & Usage

1.  **Navigate to the infrastructure directory:** `cd infra`
2.  **Initialize Terraform:** `terraform init`
3.  **Validate Syntax & Logic:** `terraform validate`

***

## Bonus Part 5: Open Question (Authentication)

### How would you add a simple authentication on the API to secure who can access it?

To add simple authentication to the FastAPI service, I would use **Header-Based API Key Authentication**. This is the best fit for internal service-to-service communication because it is stateless, easy to rotate, and avoids the complexity of full OAuth2 flows.

#### Implementation Strategy

1.  **Security Scheme**: Define a dependency using `fastapi.security.APIKeyHeader`. This ensures the requirement is automatically documented in the **Swagger/OpenAPI UI**.
2.  **Configuration**: Leverage the existing `.env` file pattern to store the secret key (`TICKET_API_KEY`).
3.  **Timing Attack Protection**: In the validation function, use `secrets.compare_digest()` instead of standard string comparison (`==`) to prevent side-channel timing attacks.
4.  **Selective Protection**: Apply the dependency to **business routes only**. Critical endpoints like `/health` must remain public for load balancers.

#### Production-Ready Code Example

```
import os
import secrets
from fastapi import FastAPI, Depends, HTTPException, status
from fastapi.security import APIKeyHeader

# 1. Define Security Scheme
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=True)

def verify_api_key(key: str = Depends(api_key_header)):
    """
    Validates the API Key using constant-time comparison.
    """
    correct_key = os.environ.get("TICKET_API_KEY")
    if not correct_key or not secrets.compare_digest(key, correct_key):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API Key"
        )

# 2. Initialize App
app = FastAPI()

# 3. Public Endpoint (Critical for Load Balancers)
@app.get("/health")
def health_check():
    return {"status": "healthy"}

# 4. Protected Routes
@app.get("/tickets", dependencies=[Depends(verify_api_key)])
def get_tickets():
    return {"message": "Secure Data"}
```