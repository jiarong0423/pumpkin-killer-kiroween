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


if __name__ == "__main__":
    unittest.main()
