from typing import Dict, List, Optional
from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException, Request

from src.infrastructure.mcp.client_manager import MCPServerConfig
import json
import os
import logging

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/servers", tags=["Servers"])

class AddServerRequest(BaseModel):
    server_id: str
    command: str
    args: List[str]
    env: Dict[str, str] = {}

def get_mcp_manager(request: Request):
    return request.app.state.mcp_manager

def get_tool_registry(request: Request):
    return request.app.state.tool_registry

@router.post("")
async def add_server(
    body: AddServerRequest,
    mcp_manager = Depends(get_mcp_manager),
    tool_registry = Depends(get_tool_registry)
):
    try:
        # Create config
        config = MCPServerConfig(
            server_id=body.server_id,
            display_name=body.server_id.replace("_", " ").title(),
            transport="stdio",
            command=body.command,
            args=body.args,
            env=body.env,
        )
        
        # Add to manager and connect
        await mcp_manager.add_server(config)
        
        # Refresh registry
        tool_registry.refresh()
        
        # Persist to mcp_servers.json
        servers_file = "mcp_servers.json"
        data = {"mcpServers": {}}
        if os.path.exists(servers_file):
            try:
                with open(servers_file, "r") as f:
                    data = json.load(f)
            except:
                pass
                
        if "mcpServers" not in data:
            data["mcpServers"] = {}
            
        data["mcpServers"][body.server_id] = {
            "command": body.command,
            "args": body.args,
            "env": body.env
        }
        
        with open(servers_file, "w") as f:
            json.dump(data, f, indent=2)
            
        return {"status": "success", "message": f"Server {body.server_id} added successfully."}
    except Exception as e:
        logger.exception(e)
        raise HTTPException(status_code=400, detail=str(e))
