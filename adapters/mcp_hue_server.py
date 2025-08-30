#!/usr/bin/env python3
# adapters/mcp_hue_server.py
import os
import sys
import yaml
import traceback
from typing import Any, Dict, List, Optional
# --- add these 4 lines near the top ---
import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
# --- end additions ---

# MCP helper lib (official SDK)
# pip install mcp
from mcp.server.fastmcp import FastMCP

# Your Hue v2 core
from hue_core.hue_v2 import HueV2Client

# ------------------------------------------------------------------------------
# Config / Client
# ------------------------------------------------------------------------------

def _cfg() -> Dict[str, Any]:
    """
    Load Hue config. Set HUE_CONFIG=/path/to/hue.yaml if not in default.
    """
    path = os.getenv("HUE_CONFIG", "config/hue.yaml")
    with open(path, "r") as f:
        return yaml.safe_load(f)

def _cli() -> HueV2Client:
    cfg = _cfg()
    return HueV2Client(
        bridge_ip=cfg["bridge_ip"],
        app_key=cfg["app_key"],
        verify_tls=cfg.get("verify_tls", False),
        timeout=cfg.get("timeout_seconds", 6),
    )

# ------------------------------------------------------------------------------
# MCP Server & Tools
# ------------------------------------------------------------------------------

mcp = FastMCP("hue-mcp")

@mcp.tool(name="hue.rooms", description="List Hue rooms with light counts and whether any light is color-capable.")
def t_rooms() -> Dict[str, Any]:
    try:
        rooms = _cli().room_summary()
        return {"ok": True, "rooms": rooms}
    except Exception as e:
        return {"ok": False, "error": str(e), "trace": traceback.format_exc()}

@mcp.tool(name="hue.lights", description="List lights. Optional: room filter by id or name.")
def t_lights(room: Optional[str] = None) -> Dict[str, Any]:
    try:
        lights = _cli().lights_summary(room_identifier=room)
        if room and not lights:
            return {"ok": False, "error": f"room '{room}' not found or has no lights"}
        return {"ok": True, "lights": lights}
    except Exception as e:
        return {"ok": False, "error": str(e), "trace": traceback.format_exc()}

@mcp.tool(name="hue.room_state", description="Get aggregated state for a room (on, brightness, xy, mirek).")
def t_room_state(room: str) -> Dict[str, Any]:
    try:
        st = _cli().room_state(room)
        if not st:
            return {"ok": False, "error": f"room '{room}' not found"}
        return {"ok": True, "state": st}
    except Exception as e:
        return {"ok": False, "error": str(e), "trace": traceback.format_exc()}

@mcp.tool(name="hue.set_room", description="Set room on/off and/or brightness percent 0-100.")
def t_set_room(room: str, on: Optional[bool] = None, brightness_pct: Optional[float] = None) -> Dict[str, Any]:
    try:
        cli = _cli()
        rm = cli.find_room(room)
        if not rm:
            return {"ok": False, "error": f"room '{room}' not found"}
        gl = cli.grouped_light_for_room(cli.rid(rm))
        if not gl:
            return {"ok": False, "error": f"no grouped_light for room '{room}'"}
        resp = cli.set_grouped_light(gl["id"], on=on, brightness_pct=brightness_pct)
        return {"ok": True, "response": resp}
    except Exception as e:
        return {"ok": False, "error": str(e), "trace": traceback.format_exc()}

@mcp.tool(name="hue.set_room_color", description="Set room color. mode: 'xy' -> [x,y], 'ct' -> kelvin.")
def t_set_room_color(room: str, mode: str, value: Any) -> Dict[str, Any]:
    try:
        cli = _cli()
        rm = cli.find_room(room)
        if not rm:
            return {"ok": False, "error": f"room '{room}' not found"}
        gl = cli.grouped_light_for_room(cli.rid(rm))
        if not gl:
            return {"ok": False, "error": f"no grouped_light for room '{room}'"}

        mode_l = (mode or "").lower().strip()
        if mode_l == "xy":
            x, y = float(value[0]), float(value[1])
            resp = cli.set_grouped_light(gl["id"], xy=(x, y))
        elif mode_l == "ct":
            kelvin = int(value)
            resp = cli.set_grouped_light(gl["id"], kelvin=kelvin)
        else:
            return {"ok": False, "error": f"unsupported mode '{mode}' (use 'xy' or 'ct')"}
        return {"ok": True, "response": resp}
    except (TypeError, ValueError) as e:
        return {"ok": False, "error": f"bad value for mode '{mode}': {e}"}
    except Exception as e:
        return {"ok": False, "error": str(e), "trace": traceback.format_exc()}

@mcp.tool(name="hue.light_state", description="Get state for an individual light by id or name.")
def t_light_state(light: str) -> Dict[str, Any]:
    try:
        cli = _cli()
        lt = cli.find_light(light)
        if not lt:
            return {"ok": False, "error": f"light '{light}' not found"}
        return {"ok": True, "state": cli.light_state_view(lt)}
    except Exception as e:
        return {"ok": False, "error": str(e), "trace": traceback.format_exc()}

@mcp.tool(name="hue.set_light", description="Set individual light on/off and/or brightness percent 0-100.")
def t_set_light(light: str, on: Optional[bool] = None, brightness_pct: Optional[float] = None) -> Dict[str, Any]:
    try:
        cli = _cli()
        lt = cli.find_light(light)
        if not lt:
            return {"ok": False, "error": f"light '{light}' not found"}
        resp = cli.set_light(lt["id"], on=on, brightness_pct=brightness_pct)
        return {"ok": True, "response": resp}
    except Exception as e:
        return {"ok": False, "error": str(e), "trace": traceback.format_exc()}

@mcp.tool(name="hue.set_light_color", description="Set light color. mode: 'xy' -> [x,y], 'ct' -> kelvin.")
def t_set_light_color(light: str, mode: str, value: Any) -> Dict[str, Any]:
    try:
        cli = _cli()
        lt = cli.find_light(light)
        if not lt:
            return {"ok": False, "error": f"light '{light}' not found"}

        mode_l = (mode or "").lower().strip()
        if mode_l == "xy":
            x, y = float(value[0]), float(value[1])
            resp = cli.set_light(lt["id"], xy=(x, y))
        elif mode_l == "ct":
            kelvin = int(value)
            resp = cli.set_light(lt["id"], kelvin=kelvin)
        else:
            return {"ok": False, "error": f"unsupported mode '{mode}' (use 'xy' or 'ct')"}
        return {"ok": True, "response": resp}
    except (TypeError, ValueError) as e:
        return {"ok": False, "error": f"bad value for mode '{mode}': {e}"}
    except Exception as e:
        return {"ok": False, "error": str(e), "trace": traceback.format_exc()}

# ------------------------------------------------------------------------------
# CLI Debug Helpers
# ------------------------------------------------------------------------------

def _print_rooms() -> int:
    try:
        cli = _cli()
        rooms = cli.room_summary()
        print("Discovered rooms:")
        for r in rooms:
            print(f"- {r['name']} (id={r['id']}, lights={r['light_count']}, color={r['has_color']})")
        return 0
    except Exception as e:
        print("❌ Error while querying rooms:", e)
        print(traceback.format_exc())
        return 1

def _print_lights(room: Optional[str]) -> int:
    try:
        cli = _cli()
        lights = cli.lights_summary(room_identifier=room) if room else cli.lights_summary()
        if room and not lights:
            print(f"⚠️  No lights found (room '{room}' not found or empty).")
            return 2
        title = f"All lights in room '{room}':" if room else "All lights:"
        print(title)
        for lt in lights:
            name = lt.get("name")
            on = lt.get("on")
            bri = lt.get("brightness")
            xy = lt.get("xy")
            mirek = lt.get("mirek")
            color_cap = lt.get("color_capable")
            supports_ct = lt.get("supports_ct")
            print(f"- {name} | on={on} bri={bri} color_capable={color_cap} supports_ct={supports_ct} xy={xy} mirek={mirek}")
        return 0
    except Exception as e:
        print("❌ Error while querying lights:", e)
        print(traceback.format_exc())
        return 1

# ------------------------------------------------------------------------------
# Main
# ------------------------------------------------------------------------------

if __name__ == "__main__":
    # Modes:
    #   --test              -> quick room discovery (stdout)
    #   --lights [room]     -> list lights (optionally limited to a room)
    #   (no args)           -> run MCP over stdio for your AI client
    if len(sys.argv) > 1:
        cmd = sys.argv[1]
        if cmd == "--test":
            sys.exit(_print_rooms())
        elif cmd == "--lights":
            room = sys.argv[2] if len(sys.argv) > 2 else None
            sys.exit(_print_lights(room))
        else:
            print(f"Unknown flag: {cmd}")
            print("Usage: mcp_hue_server.py [--test] [--lights [room]]")
            sys.exit(2)
    else:
        print("▶️ Running Hue MCP server (stdio). Waiting for MCP client...")
        mcp.run()
