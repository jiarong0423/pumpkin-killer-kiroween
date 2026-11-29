#!/usr/bin/env python3
"""Aim bounds on forwarded throws (external security review 2026-11-29, item 3; ledger redteam/docs_parity_20261129 row 6).

A modified page could send any angle or power and every receiving page simulated it as sent. The relay now refuses a throw or
thrown ultimate whose angle is not a finite number in AIM_ANGLE_MIN..AIM_ANGLE_MAX or whose power is not in AIM_POWER_MIN..AIM_POWER_MAX,
before the action counts as the turn's attack, and forwards nothing. Socket-free (FakeSocket, as in scripts/test_pk_relay_limits.py).
Exit code 1 on any failure.
"""
import asyncio
import json
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pk_relay  # noqa: E402
from pk_relay import RelayServer, Room, aim_error  # noqa: E402


class FakeSocket:
    def __init__(self):
        self.sent = []
        self.remote_address = ("203.0.113.7", 5000)
        self.request_headers = {}

    async def send(self, raw):
        self.sent.append(json.loads(raw))

    async def close(self, code=1000, reason=""):
        pass


def started_room():
    room = Room("AIMTST")
    room.started = True
    room.round = 1
    room.phase = "red"
    return room


def throw(**fields):
    message = {"type": "action", "round": 1, "phase": "red", "unit": "left", "kind": "throw", "angle": 45, "power": 60, "dirX": 1}
    message.update(fields)
    return message


class AimErrorTest(unittest.TestCase):
    def test_bounds_match_the_page(self):
        page = (Path(__file__).resolve().parent.parent / "index.html").read_text(encoding="utf-8")
        self.assertIn("Math.max(25, Math.min(80, Math.round(deg)))", page, "setActiveAngle range changed: update AIM_ANGLE_MIN/MAX")
        self.assertIn("const MAX_POWER = 115;", page, "MAX_POWER changed: update AIM_POWER_MAX")
        self.assertIn("const AI_ANGLE_MIN = 25, AI_ANGLE_MAX = 80;", page, "computer angle range changed: update AIM_ANGLE_MIN/MAX")
        self.assertIn("Number.isFinite(m.angle) ? Math.max(25, Math.min(80, m.angle)) : 25", page, "the receiving page's angle clamp changed (relayApplyAction)")
        self.assertIn("Number.isFinite(m.power) ? Math.max(0, Math.min(MAX_POWER, m.power)) : 0", page, "the receiving page's power clamp changed (relayApplyAction)")
        mcp = (Path(__file__).resolve().parent / "mcp_stdio_server.py").read_text(encoding="utf-8")
        self.assertIn("ANGLE_MIN, ANGLE_MAX = 25.0, 80.0", mcp, "MCP angle range changed: the relay would refuse agent throws")
        self.assertIn("POWER_MIN, POWER_MAX = 0.0, 115.0", mcp, "MCP power range changed: the relay would refuse agent throws")
        self.assertEqual((pk_relay.AIM_ANGLE_MIN, pk_relay.AIM_ANGLE_MAX, pk_relay.AIM_POWER_MIN, pk_relay.AIM_POWER_MAX), (25, 80, 0, 115))

    def test_valid_aims_pass(self):
        for angle, power in ((25, 0), (80, 115), (45, 60), (52.5, 114.4)):
            for kind in ("throw", "ultimate"):
                self.assertIsNone(aim_error({"kind": kind, "angle": angle, "power": power}), (kind, angle, power))

    def test_moves_and_defends_carry_no_aim(self):
        self.assertIsNone(aim_error({"kind": "move", "die": 3}))
        self.assertIsNone(aim_error({"kind": "defend"}))

    def test_bad_aims_are_named(self):
        cases = [
            ({"angle": 24.9}, "angle"), ({"angle": 80.1}, "angle"), ({"angle": -10}, "angle"), ({"angle": 200}, "angle"),
            ({"angle": "45"}, "angle"), ({"angle": None}, "angle"), ({"angle": True}, "angle"), ({"angle": math.inf}, "angle"),
            ({"power": -0.1}, "power"), ({"power": 115.01}, "power"), ({"power": 999}, "power"), ({"power": "60"}, "power"),
            ({"power": False}, "power"), ({"power": math.nan}, "power"), ({"power": [60]}, "power"),
        ]
        for patch, field in cases:
            message = {"kind": "throw", "angle": 45, "power": 60}
            message.update(patch)
            self.assertEqual(aim_error(message), field, patch)
        self.assertEqual(aim_error({"kind": "throw"}), "angle")            # missing angle
        self.assertEqual(aim_error({"kind": "ultimate", "angle": 45}), "power")   # missing power


class RelayActionTest(unittest.TestCase):
    def run_action(self, room, message):
        relay = RelayServer("127.0.0.1", 0)
        sender, receiver = FakeSocket(), FakeSocket()
        entry = {"team": "red", "seat_id": "seat-red"}
        room.clients = {sender: entry, receiver: {"team": "white", "seat_id": "seat-white"}}
        asyncio.run(relay._action(room, sender, entry, message))
        return sender, receiver

    def test_out_of_range_power_is_refused_and_not_forwarded(self):
        room = started_room()
        sender, receiver = self.run_action(room, throw(power=999))
        self.assertEqual([m.get("code") for m in sender.sent if m.get("type") == "error"], ["invalid_power"])
        self.assertFalse([m for m in receiver.sent if m.get("type") == "action"], "an out-of-range throw reached the other page")
        self.assertEqual(room.action_by_turn, set(), "a refused throw must not use up the turn's attack")

    def test_bad_angle_is_refused(self):
        room = started_room()
        sender, receiver = self.run_action(room, throw(angle="80; drop"))
        self.assertEqual([m.get("code") for m in sender.sent if m.get("type") == "error"], ["invalid_angle"])
        self.assertFalse([m for m in receiver.sent if m.get("type") == "action"])

    def test_corrected_resend_is_forwarded(self):
        room = started_room()
        relay = RelayServer("127.0.0.1", 0)
        sender, receiver = FakeSocket(), FakeSocket()
        entry = {"team": "red", "seat_id": "seat-red"}
        room.clients = {sender: entry, receiver: {"team": "white", "seat_id": "seat-white"}}

        async def both():
            await relay._action(room, sender, entry, throw(angle=10))
            await relay._action(room, sender, entry, throw(angle=45, power=115))
        asyncio.run(both())
        forwarded = [m for m in receiver.sent if m.get("type") == "action"]
        self.assertEqual(len(forwarded), 1)
        self.assertEqual((forwarded[0]["angle"], forwarded[0]["power"]), (45, 115))


    def test_second_attack_still_answers_already_submitted(self):
        """The aim check sits after the one-attack-per-turn check (red team R2A-F1): a second throw, even one without aim, is a duplicate."""
        room = started_room()
        relay = RelayServer("127.0.0.1", 0)
        sender, receiver = FakeSocket(), FakeSocket()
        entry = {"team": "red", "seat_id": "seat-red"}
        room.clients = {sender: entry, receiver: {"team": "white", "seat_id": "seat-white"}}

        async def both():
            await relay._action(room, sender, entry, throw(angle=45, power=60))
            bare = throw(); del bare["angle"]; del bare["power"]
            await relay._action(room, sender, entry, bare)
        asyncio.run(both())
        self.assertEqual([m.get("code") for m in sender.sent if m.get("type") == "error"], ["action_already_submitted"])
        self.assertEqual(len([m for m in receiver.sent if m.get("type") == "action"]), 1)

    def test_huge_integer_is_refused_without_raising(self):
        """An int too large for a float is refused, not an OverflowError that drops the connection (red team R3A)."""
        self.assertEqual(aim_error({"kind": "throw", "angle": 10 ** 400, "power": 60}), "angle")
        self.assertEqual(aim_error({"kind": "throw", "angle": 45, "power": -(10 ** 400)}), "power")
        self.assertFalse(pk_relay.finite_number(10 ** 400))

    def test_refused_aim_does_not_lock_the_team_unit(self):
        """In a team room the first attacking unit is recorded for the turn; a refused throw must not record it (red team R3B)."""
        room = Room("AIMTM2", team_size=2)
        room.started = True
        room.round = 1
        room.phase = "red"
        relay = RelayServer("127.0.0.1", 0)
        sender, receiver = FakeSocket(), FakeSocket()
        entry = {"team": "red", "seat_id": "seat-red"}
        room.clients = {sender: entry, receiver: {"team": "white", "seat_id": "seat-white"}}

        async def both():
            await relay._action(room, sender, entry, throw(unit="left_0", angle=10))
            await relay._action(room, sender, entry, throw(unit="left_1", angle=45))
        asyncio.run(both())
        self.assertEqual([m.get("code") for m in sender.sent if m.get("type") == "error"], ["invalid_angle"])
        forwarded = [m for m in receiver.sent if m.get("type") == "action"]
        self.assertEqual([m["unit"] for m in forwarded], ["left_1"])

if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=1).result
    sys.exit(0 if result.wasSuccessful() else 1)
