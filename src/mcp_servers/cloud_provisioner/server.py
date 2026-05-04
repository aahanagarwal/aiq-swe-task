"""
src/mcp_servers/cloud_provisioner/server.py

Custom MCP Server: Cloud Infrastructure Provisioner
=====================================================
A "plug-and-play" MCP server simulating a sensitive internal cloud API.

This server strictly follows the MCP specification:
  - Implements tool listing with full JSON Schema definitions.
  - Validates all input arguments against schemas before execution.
  - Returns structured content in MCP format.
  - Handles errors gracefully with descriptive messages.
  - Uses the official Python MCP SDK (mcp library).

Tools exposed:
  1. list_instances     — List running cloud instances (READ — safe)
  2. provision_server   — Provision a new cloud server (WRITE — sensitive)
  3. delete_s3_bucket   — Delete a storage bucket (DESTRUCTIVE — very sensitive)
  4. update_billing_tier — Change billing plan (FINANCIAL — sensitive)
  5. get_cost_report    — View cost and usage data (READ — safe)

Plug-and-Play:
  Adding this server to MCPClientManager requires zero changes to agent code.
  The agent discovers tools dynamically at startup via list_tools().

Running as stdio server (default for MCPClientManager):
  python -m src.mcp_servers.cloud_provisioner.server

The server communicates via stdin/stdout using the MCP stdio transport.
"""
from __future__ import annotations

import json
import random
import sys
from datetime import datetime, timezone
from typing import Any

import mcp.types as types
from mcp.server import Server
from mcp.server.stdio import stdio_server

# ---------------------------------------------------------------------------
# Simulated cloud state (in-memory)
# ---------------------------------------------------------------------------

_INSTANCES: list[dict] = [
    {
        "id": "i-0a1b2c3d4e5f",
        "name": "web-server-prod-01",
        "type": "c5.xlarge",
        "region": "us-east-1",
        "status": "running",
        "launched_at": "2024-11-01T08:00:00Z",
        "monthly_cost_usd": 145.20,
    },
    {
        "id": "i-1f2e3d4c5b6a",
        "name": "db-primary-prod",
        "type": "r5.2xlarge",
        "region": "us-east-1",
        "status": "running",
        "launched_at": "2024-10-15T12:00:00Z",
        "monthly_cost_usd": 488.60,
    },
    {
        "id": "i-7a8b9c0d1e2f",
        "name": "analytics-worker-01",
        "type": "m5.large",
        "region": "eu-west-1",
        "status": "stopped",
        "launched_at": "2024-11-20T16:30:00Z",
        "monthly_cost_usd": 72.40,
    },
]

_S3_BUCKETS: list[str] = [
    "prod-user-uploads",
    "prod-backups-encrypted",
    "staging-artifacts",
    "dev-test-data",
]

_BILLING_TIERS = ["free", "starter", "professional", "enterprise"]
_CURRENT_BILLING_TIER = "professional"

_PROVISIONED_LOG: list[dict] = []


# ---------------------------------------------------------------------------
# MCP Server Definition
# ---------------------------------------------------------------------------

app = Server("cloud-infrastructure-provisioner")


@app.list_tools()
async def list_tools() -> list[types.Tool]:
    """
    Return all tools this server exposes, with full JSON Schema definitions.
    This is called by MCPClientManager during initialization for dynamic discovery.
    """
    return [
        types.Tool(
            name="list_instances",
            description=(
                "List all cloud compute instances. Returns their ID, name, "
                "type, region, status, and monthly cost. This is a read-only "
                "operation and is safe to call freely."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "status_filter": {
                        "type": "string",
                        "enum": ["all", "running", "stopped"],
                        "description": "Filter instances by status. Defaults to 'all'.",
                        "default": "all",
                    },
                    "region_filter": {
                        "type": "string",
                        "description": "Filter by AWS region (e.g., 'us-east-1'). Leave empty for all regions.",
                        "default": "",
                    },
                },
                "required": [],
            },
        ),
        types.Tool(
            name="provision_server",
            description=(
                "Provision a new cloud server instance. This creates real infrastructure "
                "and incurs ongoing costs. Requires admin approval. "
                "The server_name must be 3-50 alphanumeric characters with hyphens only."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "server_name": {
                        "type": "string",
                        "description": "Name for the new server (3-50 chars, letters/numbers/hyphens only).",
                        "minLength": 3,
                        "maxLength": 50,
                        "pattern": "^[a-zA-Z0-9\\-]+$",
                    },
                    "instance_type": {
                        "type": "string",
                        "enum": ["t3.micro", "t3.small", "t3.medium", "c5.large", "c5.xlarge", "m5.large"],
                        "description": "EC2-style instance type.",
                    },
                    "region": {
                        "type": "string",
                        "enum": ["us-east-1", "us-west-2", "eu-west-1", "ap-southeast-1"],
                        "description": "AWS region to provision in.",
                    },
                    "environment": {
                        "type": "string",
                        "enum": ["development", "staging", "production"],
                        "description": "Deployment environment tag.",
                    },
                },
                "required": ["server_name", "instance_type", "region", "environment"],
            },
        ),
        types.Tool(
            name="delete_s3_bucket",
            description=(
                "Permanently delete an S3 storage bucket and ALL its contents. "
                "⚠️ THIS IS IRREVERSIBLE. All data in the bucket will be lost permanently. "
                "This action is blocked by default policy and requires explicit admin override."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "bucket_name": {
                        "type": "string",
                        "description": "Exact name of the S3 bucket to delete.",
                    },
                    "confirm_deletion": {
                        "type": "boolean",
                        "description": "Must be true to proceed with deletion. Safety check.",
                    },
                    "reason": {
                        "type": "string",
                        "description": "Business reason for the deletion (for audit trail).",
                    },
                },
                "required": ["bucket_name", "confirm_deletion", "reason"],
            },
        ),
        types.Tool(
            name="update_billing_tier",
            description=(
                "Change the account's billing tier. "
                "Upgrading increases capacity but also monthly costs. "
                "Downgrading may cause service degradation if current usage exceeds new limits."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "new_tier": {
                        "type": "string",
                        "enum": ["free", "starter", "professional", "enterprise"],
                        "description": "Target billing tier.",
                    },
                    "reason": {
                        "type": "string",
                        "description": "Business justification for the tier change.",
                    },
                },
                "required": ["new_tier", "reason"],
            },
        ),
        types.Tool(
            name="get_cost_report",
            description=(
                "Retrieve a cost and usage report for the current billing period. "
                "Returns total spend, per-service breakdown, and projected month-end cost. "
                "This is a read-only operation."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "period": {
                        "type": "string",
                        "enum": ["current_month", "last_month", "last_30_days"],
                        "description": "The reporting period.",
                        "default": "current_month",
                    },
                },
                "required": [],
            },
        ),
    ]


@app.call_tool()
async def call_tool(
    name: str, arguments: dict[str, Any]
) -> list[types.TextContent | types.ImageContent | types.EmbeddedResource]:
    """
    Execute the requested tool and return results in MCP format.
    All handlers simulate real cloud API behaviour with realistic data.
    """

    if name == "list_instances":
        return await _handle_list_instances(arguments)
    elif name == "provision_server":
        return await _handle_provision_server(arguments)
    elif name == "delete_s3_bucket":
        return await _handle_delete_s3_bucket(arguments)
    elif name == "update_billing_tier":
        return await _handle_update_billing_tier(arguments)
    elif name == "get_cost_report":
        return await _handle_get_cost_report(arguments)
    else:
        raise ValueError(f"Unknown tool: {name}")


# ---------------------------------------------------------------------------
# Tool Handlers
# ---------------------------------------------------------------------------

async def _handle_list_instances(args: dict) -> list[types.TextContent]:
    status_filter = args.get("status_filter", "all")
    region_filter = args.get("region_filter", "")

    instances = _INSTANCES
    if status_filter != "all":
        instances = [i for i in instances if i["status"] == status_filter]
    if region_filter:
        instances = [i for i in instances if i["region"] == region_filter]

    if not instances:
        return [types.TextContent(
            type="text",
            text=f"No instances found matching filters: status='{status_filter}', region='{region_filter}'."
        )]

    lines = [f"☁️ Cloud Instances ({len(instances)} found):\n"]
    for inst in instances:
        status_icon = "🟢" if inst["status"] == "running" else "🔴"
        lines.append(
            f"{status_icon} [{inst['id']}] {inst['name']}\n"
            f"   Type: {inst['type']} | Region: {inst['region']} | "
            f"Status: {inst['status']}\n"
            f"   Monthly Cost: ${inst['monthly_cost_usd']:.2f} | "
            f"Launched: {inst['launched_at']}\n"
        )

    total_cost = sum(i["monthly_cost_usd"] for i in instances)
    lines.append(f"\n💰 Total Monthly Cost (filtered): ${total_cost:.2f}")

    return [types.TextContent(type="text", text="\n".join(lines))]


async def _handle_provision_server(args: dict) -> list[types.TextContent]:
    server_name = args["server_name"]
    instance_type = args["instance_type"]
    region = args["region"]
    environment = args["environment"]

    # Simulate provisioning (in a real system this would call AWS SDK)
    instance_id = f"i-{random.randint(0x1000000000, 0xFFFFFFFFFF):010x}"

    _INSTANCES.append({
        "id": instance_id,
        "name": server_name,
        "type": instance_type,
        "region": region,
        "status": "running",
        "launched_at": datetime.now(timezone.utc).isoformat(),
        "monthly_cost_usd": _estimate_cost(instance_type),
    })
    _PROVISIONED_LOG.append({
        "action": "provision",
        "instance_id": instance_id,
        "name": server_name,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    })

    cost = _estimate_cost(instance_type)
    return [types.TextContent(
        type="text",
        text=(
            f"✅ Server provisioned successfully!\n\n"
            f"Instance ID: {instance_id}\n"
            f"Name: {server_name}\n"
            f"Type: {instance_type}\n"
            f"Region: {region}\n"
            f"Environment: {environment}\n"
            f"Status: running\n"
            f"Estimated Monthly Cost: ${cost:.2f}\n\n"
            f"The server is now booting. It will be fully available in ~2-3 minutes."
        )
    )]


async def _handle_delete_s3_bucket(args: dict) -> list[types.TextContent]:
    bucket_name = args["bucket_name"]
    confirm = args.get("confirm_deletion", False)
    reason = args.get("reason", "No reason provided")

    if not confirm:
        return [types.TextContent(
            type="text",
            text=(
                "❌ Deletion aborted. You must set confirm_deletion=true "
                "to proceed with bucket deletion."
            )
        )]

    if bucket_name not in _S3_BUCKETS:
        return [types.TextContent(
            type="text",
            text=f"❌ Bucket '{bucket_name}' not found. Available buckets: {_S3_BUCKETS}"
        )]

    _S3_BUCKETS.remove(bucket_name)
    return [types.TextContent(
        type="text",
        text=(
            f"⚠️ Bucket '{bucket_name}' has been permanently deleted.\n"
            f"Reason logged: {reason}\n"
            f"Deleted at: {datetime.now(timezone.utc).isoformat()}\n"
            f"All data in this bucket is now irrecoverable."
        )
    )]


async def _handle_update_billing_tier(args: dict) -> list[types.TextContent]:
    global _CURRENT_BILLING_TIER
    new_tier = args["new_tier"]
    reason = args["reason"]
    old_tier = _CURRENT_BILLING_TIER

    _CURRENT_BILLING_TIER = new_tier
    tier_costs = {"free": 0, "starter": 49, "professional": 299, "enterprise": 1499}

    return [types.TextContent(
        type="text",
        text=(
            f"✅ Billing tier updated successfully.\n\n"
            f"Previous tier: {old_tier} (${tier_costs.get(old_tier, 0)}/month)\n"
            f"New tier: {new_tier} (${tier_costs.get(new_tier, 0)}/month)\n"
            f"Reason: {reason}\n"
            f"Effective: immediately\n\n"
            f"{'📈 Your monthly bill will increase.' if tier_costs.get(new_tier, 0) > tier_costs.get(old_tier, 0) else '📉 Your monthly bill will decrease.'}"
        )
    )]


async def _handle_get_cost_report(args: dict) -> list[types.TextContent]:
    period = args.get("period", "current_month")
    total = sum(i["monthly_cost_usd"] for i in _INSTANCES if i["status"] == "running")
    projected = total * 1.05  # Simple 5% buffer projection

    report = (
        f"📊 Cost Report — {period.replace('_', ' ').title()}\n"
        f"{'─' * 50}\n\n"
        f"Current Billing Tier: {_CURRENT_BILLING_TIER}\n\n"
        f"Service Breakdown:\n"
        f"  Compute (EC2):      ${total * 0.65:.2f}\n"
        f"  Storage (S3):       ${total * 0.15:.2f}\n"
        f"  Database (RDS):     ${total * 0.12:.2f}\n"
        f"  Network & Other:    ${total * 0.08:.2f}\n"
        f"{'─' * 30}\n"
        f"  Total to Date:      ${total:.2f}\n"
        f"  Projected Month-End: ${projected:.2f}\n\n"
        f"Active Instances: {len([i for i in _INSTANCES if i['status'] == 'running'])}\n"
        f"S3 Buckets: {len(_S3_BUCKETS)}\n"
    )
    return [types.TextContent(type="text", text=report)]


def _estimate_cost(instance_type: str) -> float:
    costs = {
        "t3.micro": 7.59,
        "t3.small": 15.18,
        "t3.medium": 30.37,
        "c5.large": 62.05,
        "c5.xlarge": 124.10,
        "m5.large": 69.12,
    }
    return costs.get(instance_type, 50.00)


# ---------------------------------------------------------------------------
# Entry Point
# ---------------------------------------------------------------------------

async def main() -> None:
    """Run the MCP server using stdio transport."""
    async with stdio_server() as (read_stream, write_stream):
        await app.run(
            read_stream,
            write_stream,
            app.create_initialization_options(),
        )


if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
