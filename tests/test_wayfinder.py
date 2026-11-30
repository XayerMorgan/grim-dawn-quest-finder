"""Unit tests for Grim Dawn Quest Finder wayfinding engine."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import world_graph as wg
import wayfinder as wf
from gd_formats import clean_text, lz4_block_decompress
from screen_ocr import match_ocr_detail, match_ocr_zone


class TestWorldGraph(unittest.TestCase):
    def test_all_road_endpoints_have_coordinates_and_region(self) -> None:
        for a, b in wg.ROAD:
            self.assertIn(a, wg.MAP_POS, f"Missing MAP_POS for {a}")
            self.assertIn(b, wg.MAP_POS, f"Missing MAP_POS for {b}")
            self.assertIn(a, wg.HUB_REGION, f"Missing HUB_REGION for {a}")
            self.assertIn(b, wg.HUB_REGION, f"Missing HUB_REGION for {b}")

    def test_expansion_tags_resolve(self) -> None:
        self.assertEqual(wg.resolve_hub("tagGDX1RiftUgdenbogVillage", {}), "Barrowholm")
        self.assertEqual(wg.resolve_hub("tagGDX1RiftMalmouthInner", {}), "Malmouth Crown Hill")
        self.assertEqual(wg.resolve_hub("tagGDX2RiftWitchGodBase", {}), "Conclave of the Three")
        self.assertEqual(wg.resolve_hub("tagGDX2RiftKorvanCity", {}), "Korvan City")
        self.assertEqual(wg.resolve_hub("riftgatemap1_a04a.dbr", {}), "Burrwitch Village")

    def test_necropolis_interior_routing(self) -> None:
        step = {
            "id": 1,
            "area": "The Chthonic Menace",
            "name": "The Necropolis",
            "place": "Necropolis",
            "lines": ["Secure the Inner Necropolis Riftgate"],
            "detail": "Sneak in and secure a riftgate deep inside the Necropolis.",
        }
        where = {
            "area": "Homestead",
            "known": True,
            "crucible": False,
            "unlocked": {"Homestead", "Fort Ikon", "Gates of Necropolis"},
        }
        plan = wg.route_plan(step, where)
        self.assertEqual(plan["goal"], "Necropolis Interior")
        self.assertTrue(plan["reachable"])
        self.assertTrue(plan["rift"])
        self.assertEqual(plan["path"], ["Gates of Necropolis", "Necropolis Interior"])
        text = wg.route_text(step, where)
        self.assertIn("Gates of Necropolis", text)
        self.assertIn("east", text)
        self.assertIn("Necropolis Interior", text)

    def test_conflagration_when_already_in_homestead(self) -> None:
        step = {
            "id": 2,
            "area": "Homestead",
            "name": "Lost Armaments",
            "place": "Conflagration",
            "lines": ["Recover the Lost Cannons in the Conflagration"],
            "detail": "",
        }
        where = {
            "area": "Homestead",
            "known": True,
            "crucible": False,
            "unlocked": {"Homestead"},
        }
        plan = wg.route_plan(step, where)
        self.assertEqual(plan["goal"], "Homestead")
        self.assertFalse(plan["rift"])
        self.assertIsNotNone(plan["landmark_xy"])
        text = wg.route_text(step, where)
        self.assertIn("already in Homestead", text)
        self.assertIn("Conflagration", text)

    def test_compass_bearings_match_cairn_geography(self) -> None:
        self.assertEqual(wg.compass_bearing("Devil's Crossing", "Lower Crossing"), "north-east")
        self.assertEqual(wg.compass_bearing("Devil's Crossing", "Arkovian Foothills"), "north-west")
        self.assertEqual(wg.compass_bearing("Homestead", "Sorrow's Bastion"), "north-west")
        self.assertEqual(wg.compass_bearing("Homestead", "Rotting Croplands"), "south-west")
        self.assertEqual(wg.compass_bearing("Fort Ikon", "Plains of Strife"), "east")
        self.assertEqual(wg.compass_bearing("Gates of Necropolis", "Necropolis Interior"), "east")
        # Conflagration landmark must be true north-east of Homestead (dx > 0, dy < 0)
        hx, hy = wg.MAP_POS["Homestead"]
        cx, cy = wg.LANDMARKS["conflagration"][2]
        self.assertGreater(cx, hx)
        self.assertLess(cy, hy)
        # Steps of Torment must be south-east of Broken Hills (dx > 0, dy > 0)
        bx, by = wg.MAP_POS["Broken Hills"]
        sx, sy = wg.LANDMARKS["steps of torment"][2]
        self.assertGreater(sx, bx)
        self.assertGreater(sy, by)

    def test_landmark_hint_directions_agree_with_coordinates(self) -> None:
        import math, re
        dir_angles = {
            "north": 0, "north-east": 45, "east": 90, "south-east": 135,
            "south": 180, "south-west": 225, "west": 270, "north-west": 315,
        }
        pattern = re.compile(r"\b(north-east|north-west|south-east|south-west|north|south|east|west)\b")
        for name, (hub, note, xy) in wg.LANDMARKS.items():
            if not xy or hub not in wg.MAP_POS:
                continue
            m = pattern.search(note.lower())
            if not m:
                continue
            expected = dir_angles[m.group(1)]
            hx, hy = wg.MAP_POS[hub]
            dx, dy = xy[0] - hx, xy[1] - hy
            actual = (math.degrees(math.atan2(dx, -dy)) + 360) % 360
            diff = abs(actual - expected)
            diff = min(diff, 360 - diff)
            self.assertLessEqual(
                diff, 50,
                f"Landmark '{name}' hint says '{m.group(1)}' ({expected}°) but coord is {actual:.1f}° from {hub}",
            )

    def test_bounty_table_matches(self) -> None:
        step = {
            "id": 3,
            "area": "Bounties",
            "name": "Bounty: Fleshwarped",
            "place": "",
            "lines": ["Return to the Black Legion Bounty Table"],
            "detail": "",
        }
        goal, note, _label, _xy = wg.destination_for(step)
        self.assertEqual(goal, "Fort Ikon")
        self.assertIn("Bounty Table", note)

    def test_clean_text_and_lz4_literals(self) -> None:
        self.assertEqual(clean_text("Hello {^n}  world {^w}!"), "Hello\nworld !")
        # Raw LZ4 block: 5 literals ("hello"), token = (5 << 4) | 0 = 0x50
        self.assertEqual(lz4_block_decompress(b"\x50hello", 5), b"hello")

    def test_ocr_zone_matching_exact_and_fuzzy(self) -> None:
        self.assertEqual(match_ocr_zone("Devil's Crossing"), "Devil's Crossing")
        self.assertEqual(match_ocr_zone("Devil's Crossmg"), "Devil's Crossing")
        self.assertEqual(match_ocr_zone("Local Map | Homestcad"), "Homestead")
        self.assertEqual(match_ocr_zone("Kymon's Sanctuary"), "Sorrow's Bastion")
        self.assertEqual(match_ocr_zone("Kpmon'G Sanctuarp"), "Sorrow's Bastion")
        self.assertEqual(match_ocr_zone("Tomb of the Heretic"), "Korvan Sands")
        conflag = match_ocr_detail("angerous omam Cbe Conflagration")
        self.assertIsNotNone(conflag)
        self.assertEqual(conflag["hub"], "Homestead")
        self.assertEqual(conflag["label"], "Conflagration")
        self.assertIsNotNone(conflag["xy"])
        self.assertIsNone(match_ocr_zone("xyz"))

    def test_active_steps_checklist_marks_completed_subtasks(self) -> None:
        catalog = {
            42: {
                "area": "Barrowholm",
                "name": "Test Multi-Step",
                "file": "mq_test.qst",
                "tasks": [
                    {"title": "Step 1", "description": "", "objectives": ["Find the altar"]},
                    {"title": "Step 2", "description": "", "objectives": ["Enter the void"]},
                    {"title": "Step 3", "description": "", "objectives": ["Report back"]},
                ],
            }
        }
        quests = [{"id": 42, "tasks": [{"id": 1, "state": 3}, {"id": 2, "state": 2}, {"id": 3, "state": 1}]}]
        steps = wf.active_steps(catalog, quests)
        self.assertEqual(len(steps), 1)
        self.assertEqual(steps[0]["progress"], {"done": 1, "total": 3})
        self.assertEqual(
            steps[0]["checklist"],
            [
                {"text": "Find the altar", "done": True},
                {"text": "Enter the void", "done": False},
            ],
        )


if __name__ == "__main__":
    unittest.main()
