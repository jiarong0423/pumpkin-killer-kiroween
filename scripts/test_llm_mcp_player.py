#!/usr/bin/env python3
"""Unit tests for scripts/llm_mcp_player.py and default 12s agent turn cap."""

import os
import sys
import unittest
from unittest import mock

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import llm_mcp_player as harness
import mcp_stdio_server as mcp_srv


class TestLlmMcpPlayer(unittest.TestCase):
    def test_parse_room_input_variants(self) -> None:
        u1 = harness.parse_room_input("https://pumpkin.jace0423.com/?room=f8j7r2&team=3&lobby=1")
        self.assertEqual(u1["code"], "F8J7R2")
        self.assertEqual(u1["team"], 3)
        self.assertIsNone(u1["invite"])
        self.assertEqual(u1["mcp_url"], "https://pumpkin.jace0423.com/mcp")

        u2 = harness.parse_room_input("https://pumpkin.jace0423.com/?room=ABCD12&invite=INV99")
        self.assertEqual(u2["code"], "ABCD12")
        self.assertEqual(u2["invite"], "INV99")

        u3 = harness.parse_room_input("c67xg6")
        self.assertEqual(u3["code"], "C67XG6")
        self.assertIsNone(u3["mcp_url"])

    def test_extract_json_object_formats(self) -> None:
        self.assertEqual(harness.extract_json_object('{"angle":55,"power":80}')["angle"], 55)
        self.assertEqual(
            harness.extract_json_object('```json\n{"angle": 62, "power": 85, "ultimate": false}\n```')["power"],
            85,
        )
        self.assertEqual(
            harness.extract_json_object('Sure! Here is my shot: {"angle": 70, "power": 92} good luck')["angle"],
            70,
        )

    def test_plan_fallback_shot_in_bounds(self) -> None:
        ang, pwr = harness.plan_fallback_shot(1500, 450, -1, 1.5, 100)
        self.assertGreaterEqual(ang, 25.0)
        self.assertLessEqual(ang, 80.0)
        self.assertGreaterEqual(pwr, 30.0)
        self.assertLessEqual(pwr, 115.0)

    def test_decide_shot_clamps_and_gates_ultimate(self) -> None:
        with mock.patch.object(
            harness,
            "call_claude_cli",
            return_value={"angle": 999, "power": 5, "ultimate": True, "reason": "clamped"},
        ):
            ang, pwr, ult, note = harness.decide_shot(
                "claude", "haiku", "white", "white_1",
                {"x": 1500, "hp": 100, "max_hp": 100, "hero": "wizard"},
                [{"id": "red_1", "hero": "skeleton", "x": 450, "hp": 100}],
                {"round": 1, "wind": 0.0, "wall_hp": 100, "energy": {"white": 1, "red": 0}},
                [], 9.0,
            )
            self.assertEqual(ang, 80.0)
            self.assertEqual(pwr, 30.0)
            self.assertFalse(ult)
            self.assertIn("clamped", note)

    def test_decide_shot_falls_back_on_error(self) -> None:
        with mock.patch.object(harness, "call_claude_cli", side_effect=TimeoutError("too slow")):
            ang, pwr, ult, note = harness.decide_shot(
                "claude", "haiku", "white", "white_1",
                {"x": 1500, "hp": 100, "max_hp": 100, "hero": "wizard"},
                [{"id": "red_1", "hero": "skeleton", "x": 450, "hp": 100}],
                {"round": 1, "wind": 0.0, "wall_hp": 100, "energy": {"white": 3, "red": 0}},
                [], 9.0,
            )
            self.assertTrue(25.0 <= ang <= 80.0)
            self.assertTrue(30.0 <= pwr <= 115.0)
            self.assertTrue(ult)
            self.assertIn("fallback", note)

    def test_mcp_server_defaults_to_12s_agent_turn_cap(self) -> None:
        sess = mcp_srv.Session(seed=1, seat="white", units=1)
        srv = mcp_srv.McpServer(sess, enable_room_tools=True)
        self.assertEqual(srv.agent_turn_cap_seconds, 12.0)

        captured = {}

        def fake_popen(cmd, **kwargs):
            captured["cmd"] = list(cmd)
            raise RuntimeError("stop-before-spawn")

        relay = mcp_srv.PageJudgeRelay(
            sess, "https://pumpkin.jace0423.com/ws", "ABCDEF", "white",
            turn_cap_seconds=12.0,
        )
        with mock.patch.object(mcp_srv.subprocess, "Popen", side_effect=fake_popen):
            relay.start()
        self.assertIn("--turn-cap", captured["cmd"])
        idx = captured["cmd"].index("--turn-cap")
        self.assertEqual(captured["cmd"][idx + 1], "12.0")

    def test_wait_for_turn_exposes_turn_cap_and_ended_by_host(self) -> None:
        import time as _t
        sess = mcp_srv.Session(seed=1, seat="white", units=1)
        srv = mcp_srv.McpServer(sess, enable_room_tools=True)
        relay = mcp_srv.PageJudgeRelay(
            sess, "https://pumpkin.jace0423.com/ws", "ABCDEF", "white",
            turn_cap_seconds=12.0,
        )
        relay.started = True
        relay.page_my_turn = True
        relay._turn_started_at = _t.monotonic() - 2.0
        sess.phase = "agent"
        srv.relay = relay
        res = srv._tool_wait_for_turn({"timeout_seconds": 0.2})
        self.assertEqual(res["status"], "your_turn")
        self.assertEqual(res["turn_seconds"], 12.0)
        self.assertTrue(0.0 <= res["turn_seconds_left"] <= 10.5)
        self.assertIn("12s", res["next"])

        # Host ends match -> gameOver == "none" -> game_over with ended_by_host & no winner
        sess.winner = None
        sess.winner_reason = "ended_by_host"
        sess.phase = "over"
        over = srv._tool_wait_for_turn({"timeout_seconds": 0.2})
        self.assertEqual(over["status"], "game_over")
        self.assertIsNone(over["winner"])
        self.assertEqual(over["reason"], "ended_by_host")

    def test_relay_briefing_and_end_match_host_only(self) -> None:
        import asyncio
        import pk_relay

        async def run():
            server = pk_relay.RelayServer()
            sent_host, sent_guest = [], []

            class FakeWS:
                def __init__(self, bucket):
                    self.bucket = bucket
                    self.remote_address = ("127.0.0.1", 12345)

                async def send(self, raw):
                    import json
                    self.bucket.append(json.loads(raw))

            ws_h, ws_g = FakeWS(sent_host), FakeWS(sent_guest)
            room = pk_relay.Room(code="TEST01")
            room.lobby = True
            room.started = True
            host = {"seat_id": "s1", "seat_token": "t1", "team": "red", "ready": True, "units": ["skeleton"]}
            guest = {"seat_id": "s2", "seat_token": "t2", "team": "white", "ready": True, "units": ["wizard"]}
            room.host_seat_id = "s1"
            room.sessions = {"t1": host, "t2": guest}
            room.clients = {ws_h: host, ws_g: guest}
            server.rooms["TEST01"] = room

            # Briefing reports 12s turn_seconds
            br = server._briefing(room, guest, host, {"by": "s1", "note": ""})
            self.assertEqual(br["turn_seconds"], 12)

            # Non-host end_match rejected with host_only
            await server._dispatch(ws_g, room, guest, {"type": "end_match"}, [])
            self.assertTrue(any(m.get("type") == "error" and m.get("code") == "host_only" for m in sent_guest))

            # Host end_match broadcasts match_ended to both
            await server._dispatch(ws_h, room, host, {"type": "end_match"}, [])
            self.assertTrue(any(m.get("type") == "match_ended" and m.get("reason") == "ended_by_host" for m in sent_host))
            self.assertTrue(any(m.get("type") == "match_ended" and m.get("reason") == "ended_by_host" for m in sent_guest))

            # G8: knight_wall broadcasts points to both on active turn
            room.phase = "red"
            await server._dispatch(ws_h, room, host, {"type": "knight_wall", "points": [{"x": 520, "y": 480}, {"x": 600, "y": 440}]}, [])
            self.assertTrue(any(m.get("type") == "knight_wall" and len(m.get("points", [])) == 2 for m in sent_guest))

        asyncio.run(run())

    def test_g6_room_code_agent_full_team_single_and_allow_mcp_off(self) -> None:
        import asyncio
        import pk_relay

        async def run():
            server = pk_relay.RelayServer()

            class FakeWS:
                def __init__(self):
                    self.sent = []
                    self.closed = False
                    self.remote_address = ("127.0.0.1", 23456)

                async def send(self, raw):
                    import json
                    self.sent.append(json.loads(raw))

                async def close(self, *args, **kwargs):
                    self.closed = True

            # Case 1: room-code agent claiming full 3v3 team (3 units) succeeds
            room1 = pk_relay.Room(code="G6FULL", team_size=3)
            room1.lobby = True
            ws_h1, ws_a1 = FakeWS(), FakeWS()
            host1 = {"seat_id": "red-1", "seat_token": "th1", "team": "red", "ready": False, "units": [], "claim": 1, "connected": True}
            room1.host_seat_id = "red-1"
            room1.sessions = {"th1": host1}
            room1.clients = {ws_h1: host1}
            server.rooms["G6FULL"] = room1
            entry_full = await server._join(room1, ws_a1, {"type": "join", "code": "G6FULL", "seat": "white", "name": "FullBot", "claim": 3, "agent": True})
            self.assertIsNotNone(entry_full)
            self.assertTrue(entry_full["agent"])
            server._check_team_units(room1, entry_full, ["wizard", "reaper", "bat"])

            # Case 2: room-code agent claiming 1 slot + turning off allow_mcp evicts it
            room2 = pk_relay.Room(code="G6ONE1", team_size=3)
            room2.lobby = True
            ws_h2, ws_a2 = FakeWS(), FakeWS()
            host2 = {"seat_id": "red-1", "seat_token": "th2", "team": "red", "ready": False, "units": [], "claim": 1, "connected": True}
            room2.host_seat_id = "red-1"
            room2.sessions = {"th2": host2}
            room2.clients = {ws_h2: host2}
            server.rooms["G6ONE1"] = room2
            entry_one = await server._join(room2, ws_a2, {"type": "join", "code": "G6ONE1", "seat": "white", "name": "OneBot", "claim": 1, "agent": True})
            self.assertIsNotNone(entry_one)
            self.assertTrue(entry_one["agent"])
            self.assertEqual(entry_one["claim"], 1)
            await server._dispatch(ws_h2, room2, host2, {"type": "room_options", "allow_mcp": False}, [])
            self.assertNotIn(entry_one["seat_token"], room2.sessions)
            self.assertTrue(any(m.get("type") == "kicked" and m.get("reason") == "agents_off" for m in ws_a2.sent))

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
