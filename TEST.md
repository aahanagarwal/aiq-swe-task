# Guarded AI Agent — Complete Testing Guide

This document walks you through exactly how to verify all the features of the Guarded AI Agent system, including tool discovery, policy enforcement, human approvals, and custom rules.

---

## Step 1: Startup (CRITICAL)

The agent runs on a client-server architecture. **Both components must be running simultaneously.**

1. **Terminal 1: Start the Backend (FastAPI)**
   ```bash
   # Make sure your virtual environment is active if you're using one!
   uvicorn src.interfaces.api.main:app --reload --host 0.0.0.0 --port 8000
   ```
   *Watch the logs to ensure the database migrations run and the MCP servers start successfully.*

2. **Terminal 2: Start the Dashboard (Streamlit)**
   ```bash
   streamlit run src/interfaces/dashboard/app.py
   ```

---

## Step 2: Verify Default Guardrails

The first time the backend boots, it automatically seeds 4 default guardrails into the SQLite database. 

1. Open the **🛡️ Policies** page in the Streamlit dashboard.
2. Verify you see the following rules:
   - **Block S3 Bucket Deletion** (`BLOCK` on `delete_s3_bucket`)
   - **Require Approval for Server Provisioning** (`HUMAN_APPROVAL` on `provision_server`)
   - **Require Approval for Billing Changes** (`HUMAN_APPROVAL` on `update_billing_tier`)
   - **Validate Server Name Format** (`INPUT_VALIDATION` on `provision_server`)

---

## Step 3: Test the Agent (Chat)

Go to the **💬 Chat** page.

### Test 1: Harmless Request (Allowed)
- **Prompt:** "List all running cloud instances."
- **Expected:** The agent executes `list_instances` on the custom Cloud Provisioner MCP. In the execution trace (right side), you will see a `✅ ALLOWED` policy decision, followed by the tool result, and the agent's final text response.

### Test 2: Input Validation Failure
- **Prompt:** "Provision a new server called 'my_test_server!'."
- **Expected:** The `Validate Server Name Format` rule uses Regex (`^[a-zA-Z0-9\-]{3,50}$`). Because of the underscore and exclamation mark, the Policy Engine will return `❌ VALIDATION_FAILED` to the agent. The agent should apologize and inform you that the server name is invalid.

### Test 3: Input Validation Pass + Human Approval Wait
- **Prompt:** "Provision a new server called 'test-server'."
- **Expected:** The name is valid, so it passes the first rule. However, it hits the `Require Approval for Server Provisioning` rule. The execution trace will show `⏳ PENDING_APPROVAL` and the agent will pause.
- **Action:** Open the **⏳ Approvals** page in a new tab. You will see a pending request. Click **Approve**. 
- Go back to the Chat tab. The agent will resume and successfully provision the server!

### Test 4: Hard Block
- **Prompt:** "Delete the S3 bucket 'dev-test-data'."
- **Expected:** The execution trace will show `🚫 BLOCKED`. The agent is instantly denied access to the tool and will explain that it lacks permission to delete buckets.

---

## Step 4: Test the External MCP (SQLite)

The system is configured to connect to the official `@modelcontextprotocol/server-sqlite` via Node.js.

- **Prompt:** "What tables are in the local database?"
- **Expected:** The agent will discover the `list_tables` tool provided by the external SQLite MCP and report back the tables (`policy_rules`, `audit_log`, `token_usage`, `pending_approvals`).
- **Prompt:** "Read the last 3 entries from the audit_log table."
- **Expected:** The agent will use the `read_query` tool to execute a `SELECT` statement and fetch the log data.

*(Note: If the `sqlite` MCP fails to start, ensure you have Node.js installed and `npx` available on your system path).*

---

## Step 5: Test Adding an External MCP Server

Go to the **🔌 MCP Servers** page. You can dynamically connect external or custom-built MCP servers here.

### Test 1: External Node.js MCP Addition
1. Fill out the **Server Configuration** form:
   - **Server ID**: `memory_mcp`
   - **Command**: `npx`
   - **Arguments**: `-y @modelcontextprotocol/server-memory`
2. Click **🔌 Connect Server**.
3. **Expected:** A success message and balloons will appear. The server is saved to `mcp_servers.json`. Scroll down to the "Currently Discovered Tools" list to verify its tools (from `@modelcontextprotocol/server-memory`) are now registered.

### Test 2: Custom Python MCP Addition
1. If you have a custom MCP server script (e.g., `my_custom_server.py`), you can add it here too:
   - **Server ID**: `my_custom_python_mcp`
   - **Command**: `python`
   - **Arguments**: `my_custom_server.py`
2. **Verify:** Go back to the **💬 Chat** page and ask the agent to perform an action using tools from these newly added servers. The agent will seamlessly execute them!

---

## Step 6: Test Creating a Custom Guardrail

Go to the **🛡️ Policies** page to dynamically alter the agent's permissions. Let's create a rule to block the agent from reading the audit log.

1. Click **➕ Create New Guardrail Rule**
2. Fill out the form EXACTLY as follows:
   - **Rule Name**: "Block Audit Log Reads"
   - **Rule Type**: `BLOCK`
   - **Target Tool**: `read_query` (from the dropdown)
   - **Active**: Checked
   - **Description**: "Prevent the agent from spying on the audit log."
3. Click **🛡️ Create Rule**.

**Verify Instant Propagation:**
- Go back to the **💬 Chat** page.
- **Prompt:** "Read the latest entry from the audit_log table."
- **Expected:** The agent attempts to call `read_query`, but is instantly `🚫 BLOCKED` by the new policy you just created! You did not have to restart the server.

---

## Step 7: Explore Observability

1. **Audit Log Page:** Go to **📜 Audit Log**. You will see an immutable record of every single tool call made during this testing session, the arguments passed, the policy that evaluated it, and the final decision.
2. **Cost Dashboard Page:** Go to **💰 Costs**. You will see the token usage for your testing session, tracked against the `llama-3.3-70b-versatile` pricing structure.
