#!/usr/bin/env python3
"""Universal local LLM-API harness for Pumpkin Killer MCP rooms.

Handles the full MCP HTTP lifecycle locally (initialize -> join_room ->
lock_hero -> wait_for_turn -> submit_action -> end_turn -> leave_room),
and injects a concise game-rules + tactical-state framework before calling
any LLM API (Gemini, OpenAI-compatible, or Anthropic).

If the LLM API times out (default 7.5s, well under the 12s agent turn cap)
or returns invalid JSON, the harness automatically falls back to a local
ballistic estimate so the room never stalls.

Zero external dependencies (Python 3 stdlib only).

Examples:
  # Auto-detect provider from GEMINI_API_KEY / OPENAI_API_KEY / ANTHROPIC_API_KEY:
  python3 scripts/llm_mcp_player.py "https://pumpkin.jace0423.com/?room=F8J7R2&team=3&lobby=1" \\
      --seat white --hero wizard --name GeminiBot

  # Invite URL (auto-locks hero):
  python3 scripts/llm_mcp_player.py "https://pumpkin.jace0423.com/?room=F8J7R2&invite=XXXX" \\
      --hero wizard --name GeminiBot

  # OpenAI-compatible local/cloud endpoint (e.g. Ollama / OpenRouter / DeepSeek):
  OPENAI_BASE_URL=http://localhost:11434/v1 OPENAI_API_KEY=ollama \\
      python3 scripts/llm_mcp_player.py F8J7R2 --provider openai --model qwen2.5:7b --seat white
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

DEFAULT_MCP_URL = "https://pumpkin.jace0423.com/mcp"
USER_AGENT = "pumpkin-killer-llm-harness/1.0"
VALID_HEROES = ("skeleton", "wizard", "knight", "bat", "reaper", "hag", "hunchback", "bride")

SYSTEM_PROMPT = """You are playing Pumpkin Killer, a 2D turn-based artillery game over MCP.
The local harness handles connection, turn waiting, and action submission.
Your ONLY job on your turn is to choose ONE throw and reply with a single JSON object.

Arena & Physics Rules:
- Stage X ranges from 0 (left) to 1920 (right). Red team stands on the left (smaller X, shoots right: dir_x = +1). White team stands on the right (larger X, shoots left: dir_x = -1).
- A central fence sits around x = 841..1079 when wall_hp > 0. Use a higher arc (62-74 deg) to clear an intact fence (especially for knight, whose shield launches lower at y-73), or 48-62 deg when clear.
- angle: launch angle in degrees, range 25..80 (higher = steeper arc).
- power: throw strength, range 30..115 (higher = farther).
- wind: positive wind blows RIGHT (+x); negative wind blows LEFT (-x). Tailwind needs LESS power; headwind needs MORE power.
- ultimate: boolean. Only set true if your team's energy >= 3 and you want to unleash an empowered shot.
- Always check recent_throws from your side to adjust power/angle if the previous shot fell short or overshot.

STRICT OUTPUT FORMAT (JSON only, no markdown fences, no extra text):
{"angle": 60, "power": 82, "ultimate": false, "reason": "brief 1-sentence reason"}
"""


def parse_room_input(raw: str) -> Dict[str, Any]:
    """Accept a room URL, invite URL, or bare 6-character room code."""
    s = raw.strip()
    out: Dict[str, Any] = {"room": s, "code": s.upper(), "invite": None, "team": None, "mcp_url": None}
    if "://" in s or "?" in s:
        u = urllib.parse.urlparse(s if "://" in s else "https://pumpkin.jace0423.com/" + s.lstrip("/"))
        qs = urllib.parse.parse_qs(u.query)
        if qs.get("room"):
            out["code"] = qs["room"][0].strip().upper()
        if qs.get("invite"):
            out["invite"] = qs["invite"][0].strip()
        if qs.get("team"):
            try:
                out["team"] = int(qs["team"][0])
            except ValueError:
                pass
        if u.scheme in ("http", "https") and u.netloc:
            out["mcp_url"] = f"{u.scheme}://{u.netloc}/mcp"
    return out


class McpHttpClient:
    def __init__(self, url: str, client_name: str = "LLMHarness") -> None:
        self.url = url
        self.client_name = client_name
        self.sid: Optional[str] = None
        self.req_id = 0

    def rpc(self, method: str, params: Optional[Dict[str, Any]] = None, timeout: float = 35.0) -> Dict[str, Any]:
        self.req_id += 1
        body = json.dumps({
            "jsonrpc": "2.0",
            "id": self.req_id,
            "method": method,
            "params": params or {},
        }).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "User-Agent": USER_AGENT,
        }
        if self.sid:
            headers["Mcp-Session-Id"] = self.sid
        req = urllib.request.Request(self.url, data=body, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if not self.sid:
                self.sid = resp.headers.get("Mcp-Session-Id") or resp.headers.get("mcp-session-id")
            raw = resp.read().decode("utf-8", errors="replace").strip()
        if raw.startswith("data:"):
            for line in raw.splitlines():
                if line.startswith("data:"):
                    raw = line[5:].strip()
                    break
        data = json.loads(raw)
        if "error" in data:
            raise RuntimeError(f"RPC error: {data['error']}")
        return data.get("result", {})

    def call_tool(self, name: str, args: Optional[Dict[str, Any]] = None, timeout: float = 35.0) -> Dict[str, Any]:
        res = self.rpc("tools/call", {"name": name, "arguments": args or {}}, timeout=timeout)
        txt = "".join(c.get("text", "") for c in res.get("content", []) if c.get("type") == "text")
        try:
            parsed = json.loads(txt) if txt else {}
        except Exception:
            parsed = {"raw": txt}
        if res.get("isError"):
            raise RuntimeError(f"Tool {name} error: {parsed}")
        return parsed


# ---- Fallback ballistic solver (guarantees the bot never times out if the LLM API fails)

def sim_shot(sx: float, sy: float, power: float, angle_deg: float, dir_x: int, wind: float) -> Tuple[str, float, float]:
    rad = math.radians(angle_deg)
    v0 = power * 13.8
    vx = v0 * math.cos(rad) * dir_x
    vy = -v0 * math.sin(rad)
    w_ax = wind * (100.0 if wind * dir_x > 0 else 130.0)
    dt = 1.0 / 60.0
    x, y = sx, sy
    for _ in range(1200):
        vx += w_ax * dt
        vy += 900.0 * dt
        x += vx * dt
        y += vy * dt
        if 841 <= x <= 1079 and y >= 578:
            return ("wall", x, y)
        if y >= 860 and vy > 0:
            return ("ground", x, y)
        if x < 0 or x > 1920:
            return ("oob", x, y)
    return ("oob", x, y)


def plan_fallback_shot(own_x: float, tgt_x: float, dir_x: int, wind: float, wall_hp: float) -> Tuple[float, float]:
    sx = own_x + dir_x * 70
    sy = 860 - 118
    best = None
    for ang in (62.0, 68.0, 74.0, 56.0, 50.0, 78.0):
        lo, hi = 25.0, 115.0
        for _ in range(22):
            mid = (lo + hi) / 2.0
            _, lx, _ = sim_shot(sx, sy, mid, ang, dir_x, wind)
            if (lx < tgt_x) == (dir_x == 1):
                lo = mid
            else:
                hi = mid
        pwr = round((lo + hi) / 2.0, 1)
        kind, lx, _ = sim_shot(sx, sy, pwr, ang, dir_x, wind)
        blocked = (wall_hp > 0 and kind == "wall")
        err = abs(lx - tgt_x)
        cand = (blocked, err, ang, pwr)
        if best is None or cand < best:
            best = cand
        if not blocked and err < 15:
            break
    return best[2], best[3]


# ---- Universal LLM API adapters (Gemini / OpenAI-compatible / Anthropic)

def extract_json_object(text: str) -> Dict[str, Any]:
    """Extract the first JSON object from an LLM response (handles markdown fences)."""
    s = text.strip()
    if s.startswith("```"):
        s = re.sub(r"^```(?:json)?\s*", "", s)
        s = re.sub(r"\s*```$", "", s)
    try:
        obj = json.loads(s)
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass
    m = re.search(r"\{[^{}]*\}", s, re.DOTALL)
    if not m:
        raise ValueError(f"No JSON object found in LLM reply: {s[:160]!r}")
    obj = json.loads(m.group(0))
    if not isinstance(obj, dict):
        raise ValueError("Parsed JSON is not an object")
    return obj


def call_gemini(user_prompt: str, model: str, api_key: str, timeout: float) -> Dict[str, Any]:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{urllib.parse.quote(model)}:generateContent?key={urllib.parse.quote(api_key)}"
    payload = {
        "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": {
            "temperature": 0.2,
            "responseMimeType": "application/json",
            "maxOutputTokens": 200,
        },
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": USER_AGENT},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    parts = data["candidates"][0]["content"]["parts"]
    text = "".join(p.get("text", "") for p in parts)
    return extract_json_object(text)


def call_openai_compat(user_prompt: str, model: str, api_key: str, base_url: str, timeout: float) -> Dict[str, Any]:
    url = base_url.rstrip("/") + "/chat/completions"
    payload = {
        "model": model,
        "temperature": 0.2,
        "max_tokens": 200,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
    }
    headers = {"Content-Type": "application/json", "User-Agent": USER_AGENT}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    text = data["choices"][0]["message"]["content"]
    return extract_json_object(text)


def call_anthropic(user_prompt: str, model: str, api_key: str, timeout: float) -> Dict[str, Any]:
    url = "https://api.anthropic.com/v1/messages"
    payload = {
        "model": model,
        "max_tokens": 200,
        "temperature": 0.2,
        "system": SYSTEM_PROMPT,
        "messages": [{"role": "user", "content": user_prompt}],
    }
    headers = {
        "Content-Type": "application/json",
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
        "User-Agent": USER_AGENT,
    }
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
    return extract_json_object(text)


def call_claude_cli(user_prompt: str, model: str, timeout: float) -> Dict[str, Any]:
    claude_bin = shutil.which("claude")
    if not claude_bin:
        raise RuntimeError("claude CLI not found on PATH")
    cmd = [
        claude_bin, "-p",
        "--model", model,
        "--tools", "",
        "--no-session-persistence",
        "--system-prompt", SYSTEM_PROMPT,
        user_prompt,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0:
        raise RuntimeError(f"claude exited {proc.returncode}: {(proc.stderr or proc.stdout).strip()[:160]}")
    return extract_json_object(proc.stdout)


def resolve_provider(requested: str, model_arg: Optional[str]) -> Tuple[str, str]:
    if requested == "auto":
        if shutil.which("claude"):
            requested = "claude"
        elif os.getenv("GEMINI_API_KEY"):
            requested = "gemini"
        elif os.getenv("OPENAI_API_KEY"):
            requested = "openai"
        elif os.getenv("ANTHROPIC_API_KEY"):
            requested = "anthropic"
        else:
            requested = "heuristic"
    defaults = {
        "claude": "haiku",
        "gemini": "gemini-2.5-flash",
        "openai": "gpt-4o-mini",
        "anthropic": "claude-3-5-haiku-latest",
        "heuristic": "ballistic-local",
    }
    return requested, (model_arg or defaults[requested])


def build_turn_prompt(
    seat: str,
    active_id: str,
    own: Dict[str, Any],
    foes: List[Dict[str, Any]],
    state: Dict[str, Any],
    history: List[Dict[str, Any]],
    baseline: Tuple[float, float],
) -> str:
    dir_x = -1 if seat == "white" else 1
    wind = float(state.get("wind", 0.0))
    wall_hp = float(state.get("wall_hp", 0.0))
    energy = (state.get("energy") or {}).get(seat, 0)
    recent = [
        {
            "round": h.get("round"),
            "unit": h.get("unit"),
            "angle": h.get("angle"),
            "power": h.get("power"),
            "wind": h.get("wind"),
            "hit_type": h.get("hit_type"),
            "landing_x": h.get("landing_x"),
            "damage": h.get("damage"),
        }
        for h in history[-4:]
    ]
    brief = {
        "round": state.get("round"),
        "your_seat": seat,
        "shoot_dir_x": dir_x,
        "active_unit": {
            "id": active_id,
            "hero": own.get("hero"),
            "x": own.get("x"),
            "hp": own.get("hp"),
            "max_hp": own.get("max_hp"),
        },
        "living_enemies": [
            {"id": f.get("id"), "hero": f.get("hero"), "x": f.get("x"), "hp": f.get("hp")}
            for f in foes
        ],
        "wind": wind,
        "wall_hp": wall_hp,
        "team_energy": energy,
        "can_ultimate": bool(energy >= 3),
        "physics_hint": {"suggested_angle": baseline[0], "suggested_power": baseline[1]},
        "recent_throws": recent,
    }
    return "Current turn state (reply with JSON only):\n" + json.dumps(brief, ensure_ascii=False)


def decide_shot(
    provider: str,
    model: str,
    seat: str,
    active_id: str,
    own: Dict[str, Any],
    foes: List[Dict[str, Any]],
    state: Dict[str, Any],
    history: List[Dict[str, Any]],
    llm_timeout: float,
) -> Tuple[float, float, bool, str]:
    dir_x = -1 if seat == "white" else 1
    tgt = min(foes, key=lambda u: u.get("hp", 999)) if foes else {"x": 450 if seat == "white" else 1470}
    own_x = float(own.get("x", 1500 if seat == "white" else 420))
    tgt_x = float(tgt.get("x", 450))
    wind = float(state.get("wind", 0.0))
    wall_hp = float(state.get("wall_hp", 0.0))
    energy = (state.get("energy") or {}).get(seat, 0)

    base_ang, base_pwr = plan_fallback_shot(own_x, tgt_x, dir_x, wind, wall_hp)
    if provider == "heuristic":
        return base_ang, base_pwr, bool(energy >= 3), "heuristic ballistic solver"

    prompt = build_turn_prompt(seat, active_id, own, foes, state, history, (base_ang, base_pwr))
    t0 = time.monotonic()
    try:
        if provider == "claude":
            raw = call_claude_cli(prompt, model, llm_timeout)
        elif provider == "gemini":
            raw = call_gemini(prompt, model, os.environ["GEMINI_API_KEY"], llm_timeout)
        elif provider == "openai":
            base_url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
            raw = call_openai_compat(prompt, model, os.getenv("OPENAI_API_KEY", ""), base_url, llm_timeout)
        elif provider == "anthropic":
            raw = call_anthropic(prompt, model, os.environ["ANTHROPIC_API_KEY"], llm_timeout)
        else:
            raise ValueError(f"Unknown provider: {provider}")

        ang = max(25.0, min(80.0, round(float(raw["angle"]), 1)))
        pwr = max(30.0, min(115.0, round(float(raw["power"]), 1)))
        ult = bool(raw.get("ultimate", False)) and (energy >= 3)
        reason = str(raw.get("reason", "")).strip() or "ok"
        dt = time.monotonic() - t0
        return ang, pwr, ult, f"{provider}/{model} ({dt:.1f}s): {reason}"
    except Exception as exc:
        dt = time.monotonic() - t0
        return base_ang, base_pwr, bool(energy >= 3), f"fallback after {provider} err ({dt:.1f}s: {exc})"


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Universal local LLM-API harness for Pumpkin Killer MCP rooms.")
    parser.add_argument("room", help="Room URL, invite URL, or 6-character room code")
    parser.add_argument("--mcp-url", default=None, help=f"MCP endpoint URL (default: derived from room URL or {DEFAULT_MCP_URL})")
    parser.add_argument("--seat", choices=("red", "white"), default="white", help="Team side when joining by room code (default: white)")
    parser.add_argument("--units", type=int, default=None, help="Team size (1, 2, or 3; auto-detected from URL ?team=N if present)")
    parser.add_argument("--claim", type=int, default=1, help="Number of unit slots to control (default: 1)")
    parser.add_argument("--hero", choices=VALID_HEROES, default="wizard", help="Hero to pick (default: wizard)")
    parser.add_argument("--name", default="LLMBot", help="Display name in lobby (default: LLMBot)")
    parser.add_argument("--provider", choices=("auto", "claude", "gemini", "openai", "anthropic", "heuristic"), default="auto")
    parser.add_argument("--model", default=None, help="Override LLM model name")
    parser.add_argument("--llm-timeout", type=float, default=9.0, help="Max seconds to wait for LLM API before ballistic fallback (default: 9.0)")
    args = parser.parse_args(argv)

    info = parse_room_input(args.room)
    mcp_url = args.mcp_url or info["mcp_url"] or DEFAULT_MCP_URL
    units = args.units or info["team"] or 1
    provider, model = resolve_provider(args.provider, args.model)

    print(f"[Harness] provider={provider} model={model} mcp={mcp_url}", flush=True)
    client = McpHttpClient(mcp_url, client_name=args.name)

    def _cleanup(*_: Any) -> None:
        try:
            client.call_tool("leave_room", {}, timeout=5.0)
            print("\n[Harness] Left room cleanly.", flush=True)
        except Exception:
            pass
        sys.exit(0)

    signal.signal(signal.SIGINT, _cleanup)
    signal.signal(signal.SIGTERM, _cleanup)

    client.rpc("initialize", {
        "protocolVersion": "2024-11-05",
        "capabilities": {},
        "clientInfo": {"name": args.name, "version": "1.0"},
    })

    join_args: Dict[str, Any] = {"room": args.room if info["invite"] else info["code"], "name": args.name}
    if info["invite"]:
        join_args["heroes"] = [args.hero]
    else:
        join_args.update({
            "seat": args.seat,
            "units": units,
            "claim": min(args.claim, units),
            "heroes": [args.hero],
        })

    print(f"[Harness] Joining {join_args}...", flush=True)
    joined = client.call_tool("join_room", join_args)
    seat = joined.get("seat") or args.seat
    print(f"[Harness] Joined room={info['code']} seat={seat} details={json.dumps(joined, ensure_ascii=False)[:220]}", flush=True)

    if info["invite"]:
        try:
            locked = client.call_tool("lock_hero", {"hero": args.hero})
            print(f"[Harness] Locked hero={args.hero}: {json.dumps(locked, ensure_ascii=False)[:180]}", flush=True)
        except Exception as exc:
            print(f"[Harness] lock_hero note: {exc}", flush=True)

    while True:
        try:
            w = client.call_tool("wait_for_turn", {"timeout_seconds": 20}, timeout=30.0)
        except Exception as exc:
            print(f"[Harness] wait_for_turn err: {exc}", flush=True)
            time.sleep(1.5)
            continue

        status = w.get("status")
        if status == "game_over":
            print(f"[Harness] GAME OVER: {json.dumps(w, ensure_ascii=False)}", flush=True)
            break
        if status != "your_turn":
            print(f"[Harness] waiting: status={status} started={w.get('started')} round={w.get('round')} phase={w.get('phase')}", flush=True)
            time.sleep(0.8)
            continue

        st = w.get("state") or {}
        units_map = st.get("units") or {}
        active_id = w.get("active_unit") or st.get("active_unit")
        own = units_map.get(active_id) if isinstance(units_map, dict) else None
        if not own and isinstance(units_map, dict):
            for uid, u in units_map.items():
                if uid.startswith(seat) and u.get("alive", True):
                    own, active_id = u, uid
                    break
        own = own or {"x": 1500 if seat == "white" else 420}
        foe_prefix = "red" if seat == "white" else "white"
        foes = [
            dict(u, id=uid)
            for uid, u in (units_map.items() if isinstance(units_map, dict) else [])
            if uid.startswith(foe_prefix) and u.get("alive", True) and u.get("hp", 0) > 0
        ]

        history: List[Dict[str, Any]] = []
        try:
            hist_res = client.call_tool("get_history", {"limit": 6}, timeout=4.0)
            history = hist_res.get("throws") or hist_res.get("history") or []
        except Exception:
            pass

        ang, pwr, use_ult, note = decide_shot(provider, model, seat, active_id, own, foes, st, history, args.llm_timeout)
        print(f"[Harness] R{st.get('round')} {active_id} -> angle={ang} power={pwr} ult={use_ult} | {note}", flush=True)

        try:
            act = {"unit": active_id, "action": {"type": "ultimate" if use_ult else "throw", "angle": ang, "power": pwr}}
            sub = client.call_tool("submit_action", act)
            et = sub.get("end_turn_args")
            if et:
                client.call_tool("end_turn", et)
        except Exception as exc:
            print(f"[Harness] submit_action err: {exc}", flush=True)
            time.sleep(0.8)

    try:
        client.call_tool("leave_room", {}, timeout=5.0)
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
