"""Cairn & Korvan Basin world graph, geographically accurate coordinates, and turn-by-turn routing.

Covers Base Game (Acts 1–4), Ashes of Malmouth (Acts 5–6), and Forgotten Gods (Act 7).
"""

from __future__ import annotations

import math
from collections import deque

# Road connections between riftgate hubs.
# Includes Base Game (Acts 1–4), Ashes of Malmouth (Acts 5–6), and Forgotten Gods (Act 7).
ROAD: tuple[tuple[str, str], ...] = (
    # Act 1: Devil's Crossing -> Burrwitch -> Warden's Laboratory
    ("Devil's Crossing", "Lower Crossing"),
    ("Lower Crossing", "Wightmire"),
    ("Wightmire", "Foggy Bank"),
    ("Wightmire", "Burrwitch Outskirts"),
    ("Foggy Bank", "Flooded Passage"),
    ("Flooded Passage", "Burrwitch Outskirts"),
    ("Burrwitch Outskirts", "Burrwitch Village"),
    ("Burrwitch Village", "Warden's Cellar"),
    ("Warden's Cellar", "Underground Transit"),
    ("Underground Transit", "Warden's Laboratory"),
    # Act 2: Arkovian Foothills -> Old Arkovia -> Broken Hills -> Smuggler's Pass
    ("Devil's Crossing", "Arkovian Foothills"),
    ("Arkovian Foothills", "Old Arkovia"),
    ("Old Arkovia", "Cronley's Hideout"),
    ("Old Arkovia", "Twin Falls"),
    ("Twin Falls", "Broken Hills"),
    ("Broken Hills", "Smuggler's Pass"),
    # Act 3: Deadman's Gulch -> Homestead -> Sorrow's Bastion -> Blood Grove -> Darkvale Gate
    ("Smuggler's Pass", "Deadman's Gulch"),
    ("Deadman's Gulch", "Prospector's Trail"),
    ("Prospector's Trail", "Pine Barrens"),
    ("Prospector's Trail", "Homestead"),
    ("Deadman's Gulch", "Homestead"),
    ("Homestead", "Rotting Croplands"),
    ("Homestead", "Sorrow's Bastion"),
    ("Sorrow's Bastion", "Blood Grove"),
    ("Blood Grove", "Darkvale Gate"),
    # Act 4: Asterkarn -> Fort Ikon -> Plains of Strife -> Necropolis
    ("Darkvale Gate", "Asterkarn Road"),
    ("Asterkarn Road", "Asterkarn Mountains"),
    ("Asterkarn Mountains", "Asterkarn Valley"),
    ("Asterkarn Valley", "Fort Ikon"),
    ("Fort Ikon", "Plains of Strife"),
    ("Plains of Strife", "Gates of Necropolis"),
    ("Gates of Necropolis", "Necropolis Interior"),
    # Acts 5–6: Ashes of Malmouth (Gloomwald -> Ugdenbog -> Malmouth)
    ("Burrwitch Village", "Gloomwald"),
    ("Gloomwald", "Gloomwald Crossing"),
    ("Gloomwald Crossing", "Coven's Refuge"),
    ("Coven's Refuge", "Ugdenbog"),
    ("Ugdenbog", "Barrowholm"),
    ("Ugdenbog", "Lone Watch"),
    ("Lone Watch", "Malmouth Outskirts"),
    ("Malmouth Outskirts", "Malmouth Sewers"),
    ("Malmouth Sewers", "Malmouth Steelcap District"),
    ("Malmouth Steelcap District", "Malmouth Crown Hill"),
    # Act 7: Forgotten Gods (Korvan Basin)
    ("Conclave of the Three", "Korvan Plateau"),
    ("Korvan Plateau", "Temple of Osyr"),
    ("Temple of Osyr", "Korvan Sands"),
    ("Korvan Sands", "Cairan Docks"),
    ("Korvan Sands", "Sunbane Oasis"),
    ("Sunbane Oasis", "Lost Oasis"),
    ("Sunbane Oasis", "Vanguard of the Three"),
    ("Vanguard of the Three", "Ruins of Abyd"),
    ("Ruins of Abyd", "Infernal Wastes"),
    ("Infernal Wastes", "Korvan City"),
    ("Korvan City", "Tomb of the Eldritch Sun"),
    ("Tomb of the Eldritch Sun", "Eldritch Gate"),
)

# Canonical tag -> hub name (Base + GDX1 + GDX2 + fallback .dbr names).
CANON: dict[str, str] = {
    # Base game
    "tagRiftDevilsCrossing": "Devil's Crossing",
    "tagRiftLowerCrossing": "Lower Crossing",
    "tagRiftWightmire": "Wightmire",
    "tagRiftBurrwitchRoad": "Foggy Bank",
    "tagRiftBurrwitchOutskirts": "Burrwitch Outskirts",
    "tagRiftFloodedPassage": "Flooded Passage",
    "tagRiftBurrwitchVillage": "Burrwitch Village",
    "tagRiftWardensCellar": "Warden's Cellar",
    "tagRiftWardensLabratory01": "Underground Transit",
    "tagRiftWardensLabratory02": "Warden's Laboratory",
    "tagRiftArkovianFoothills": "Arkovian Foothills",
    "tagRiftOldArkovia": "Old Arkovia",
    "tagRiftCronleysHideout": "Cronley's Hideout",
    "tagRiftTwinFalls": "Twin Falls",
    "tagRiftBrokenHills": "Broken Hills",
    "tagRiftSmugglersPass": "Smuggler's Pass",
    "tagRiftDeadmansGulch": "Deadman's Gulch",
    "tagRiftSmugglersRoad": "Prospector's Trail",
    "tagRiftJaggedWaste": "Pine Barrens",
    "tagRiftHomestead": "Homestead",
    "tagRiftRottedCroplands": "Rotting Croplands",
    "tagRiftBloodGrove": "Blood Grove",
    "tagRiftSorrowsBastion": "Sorrow's Bastion",
    "tagRiftDarkvale": "Darkvale Gate",
    "tagRiftAlpineRoad": "Asterkarn Road",
    "tagRiftAlpineGate": "Asterkarn Mountains",
    "tagRiftAlpineValley": "Asterkarn Valley",
    "tagRiftAlpineFort": "Fort Ikon",
    "tagRiftPlainsofStrife": "Plains of Strife",
    "tagRiftPlaintsofStrife": "Plains of Strife",
    "tagRiftNecropolisGate": "Gates of Necropolis",
    "tagRiftNecropolisInterior": "Necropolis Interior",
    # Ashes of Malmouth (GDX1)
    "tagGDX1RiftGloomwaldEntrance": "Gloomwald",
    "tagGDX1RiftGloomwaldRiverCrossing": "Gloomwald Crossing",
    "tagGDX1RiftUgdenbogCoven": "Coven's Refuge",
    "tagGDX1RiftUgdenbogCenter": "Ugdenbog",
    "tagGDX1RiftUgdenbogVillage": "Barrowholm",
    "tagGDX1RiftMalmouthAetherfire": "Lone Watch",
    "tagGDX1RiftMalmouthOutskirts": "Malmouth Outskirts",
    "tagGDX1RiftMalmouthSewers": "Malmouth Sewers",
    "tagGDX1RiftMalmouthIndustrial": "Malmouth Steelcap District",
    "tagGDX1RiftMalmouthInner": "Malmouth Crown Hill",
    # Forgotten Gods (GDX2)
    "tagGDX2RiftWitchGodBase": "Conclave of the Three",
    "tagGDX2RiftKorvanPlateau": "Korvan Plateau",
    "tagGDX2RiftTempleOfOsyr": "Temple of Osyr",
    "tagGDX2RiftKorvanSands": "Korvan Sands",
    "tagGDX2RiftCairanDocks": "Cairan Docks",
    "tagGDX2RiftOasis": "Sunbane Oasis",
    "tagGDX2RiftLostOasis": "Lost Oasis",
    "tagGDX2RiftVanguard": "Vanguard of the Three",
    "tagGDX2RiftAbyd": "Ruins of Abyd",
    "tagGDX2RiftInfernalWastes": "Infernal Wastes",
    "tagGDX2RiftKorvanCity": "Korvan City",
    "tagGDX2RiftTemple": "Tomb of the Eldritch Sun",
    "tagGDX2RiftEldritch": "Eldritch Gate",
    # Non-tag .dbr fallbacks seen in world.json / spawns.json
    "riftgatemap1_a03a.dbr": "Burrwitch Outskirts",
    "riftgatemap1_a04a.dbr": "Burrwitch Village",
    "riftgatemap1_c01a.dbr": "Warden's Laboratory",
}

# Region/act grouping for UI filtering and map insets.
HUB_REGION: dict[str, str] = {
    # Act 1
    "Devil's Crossing": "cairn",
    "Lower Crossing": "cairn",
    "Wightmire": "cairn",
    "Foggy Bank": "cairn",
    "Flooded Passage": "cairn",
    "Burrwitch Outskirts": "cairn",
    "Burrwitch Village": "cairn",
    "Warden's Cellar": "cairn",
    "Underground Transit": "cairn",
    "Warden's Laboratory": "cairn",
    # Act 2
    "Arkovian Foothills": "cairn",
    "Old Arkovia": "cairn",
    "Cronley's Hideout": "cairn",
    "Twin Falls": "cairn",
    "Broken Hills": "cairn",
    "Smuggler's Pass": "cairn",
    # Act 3
    "Deadman's Gulch": "cairn",
    "Prospector's Trail": "cairn",
    "Pine Barrens": "cairn",
    "Homestead": "cairn",
    "Rotting Croplands": "cairn",
    "Sorrow's Bastion": "cairn",
    "Blood Grove": "cairn",
    "Darkvale Gate": "cairn",
    # Act 4
    "Asterkarn Road": "cairn",
    "Asterkarn Mountains": "cairn",
    "Asterkarn Valley": "cairn",
    "Fort Ikon": "cairn",
    "Plains of Strife": "cairn",
    "Gates of Necropolis": "cairn",
    "Necropolis Interior": "cairn",
    # Acts 5–6 (AoM)
    "Gloomwald": "cairn",
    "Gloomwald Crossing": "cairn",
    "Coven's Refuge": "cairn",
    "Ugdenbog": "cairn",
    "Barrowholm": "cairn",
    "Lone Watch": "cairn",
    "Malmouth Outskirts": "cairn",
    "Malmouth Sewers": "cairn",
    "Malmouth Steelcap District": "cairn",
    "Malmouth Crown Hill": "cairn",
    # Act 7 (Forgotten Gods — Korvan Basin)
    "Conclave of the Three": "korvan",
    "Korvan Plateau": "korvan",
    "Temple of Osyr": "korvan",
    "Korvan Sands": "korvan",
    "Cairan Docks": "korvan",
    "Sunbane Oasis": "korvan",
    "Lost Oasis": "korvan",
    "Vanguard of the Three": "korvan",
    "Ruins of Abyd": "korvan",
    "Infernal Wastes": "korvan",
    "Korvan City": "korvan",
    "Tomb of the Eldritch Sun": "korvan",
    "Eldritch Gate": "korvan",
}

# Geographically calibrated coordinates matching Grim Dawn's World Map (0..100 x, 0..100 y, North = strictly UP).
# Cairn occupies the main map; Korvan Basin uses its own 0..100 coordinate space.
MAP_POS: dict[str, tuple[float, float]] = {
    # Act 1: South-central -> North-East
    "Devil's Crossing": (65, 76),
    "Lower Crossing": (70, 71),
    "Wightmire": (70, 66),
    "Foggy Bank": (75, 63),
    "Flooded Passage": (80, 59),
    "Burrwitch Outskirts": (73, 56),
    "Burrwitch Village": (79, 51),
    "Warden's Cellar": (83, 47),
    "Underground Transit": (87, 44),
    "Warden's Laboratory": (91, 41),
    # Act 2: Calibrated directly to in-game World Map (North strictly UP)
    "Arkovian Foothills": (57, 64),
    "Old Arkovia": (53, 52),
    "Cronley's Hideout": (55, 47),
    "Twin Falls": (48, 51),
    "Broken Hills": (51, 57),
    "Smuggler's Pass": (40, 52),
    # Act 3: Homestead Basin -> Sorrow's Bastion -> Blood Grove -> Darkvale (calibrated to in-game World Map)
    "Deadman's Gulch": (34, 52),
    "Prospector's Trail": (39, 41),
    "Pine Barrens": (44, 45),
    "Rotting Croplands": (30, 39),
    "Homestead": (39, 34),
    "Sorrow's Bastion": (35, 28),
    "Blood Grove": (31, 22),
    "Darkvale Gate": (23, 14),
    # Act 4: Asterkarn -> Fort Ikon -> Necropolis (Far North)
    "Asterkarn Road": (18, 12),
    "Asterkarn Mountains": (26, 9),
    "Asterkarn Valley": (34, 8),
    "Fort Ikon": (42, 7),
    "Plains of Strife": (50, 9),
    "Gates of Necropolis": (58, 10),
    "Necropolis Interior": (66, 10),
    # Acts 5–6: Ashes of Malmouth (North-East)
    "Gloomwald": (73, 37),
    "Gloomwald Crossing": (78, 31),
    "Coven's Refuge": (77, 25),
    "Ugdenbog": (83, 21),
    "Barrowholm": (81, 14),
    "Lone Watch": (89, 23),
    "Malmouth Outskirts": (93, 18),
    "Malmouth Sewers": (94, 13),
    "Malmouth Steelcap District": (89, 9),
    "Malmouth Crown Hill": (94, 5),
    # Act 7: Korvan Basin (separate map space, 0..100)
    "Conclave of the Three": (14, 82),
    "Korvan Plateau": (24, 72),
    "Temple of Osyr": (34, 62),
    "Korvan Sands": (44, 54),
    "Cairan Docks": (28, 44),
    "Sunbane Oasis": (56, 46),
    "Lost Oasis": (68, 56),
    "Vanguard of the Three": (58, 34),
    "Ruins of Abyd": (68, 28),
    "Infernal Wastes": (76, 22),
    "Korvan City": (82, 16),
    "Tomb of the Eldritch Sun": (88, 11),
    "Eldritch Gate": (93, 7),
}

# Landmarks, dungeons, sub-zones, and NPCs that do not have their own riftgate.
# Maps normalized keyword -> (nearest_hub, final_leg_note, optional_map_xy).
LANDMARKS: dict[str, tuple[str, str, tuple[float, float] | None]] = {
    # Act 1
    "warden krieg": (
        "Warden's Laboratory",
        "Push north-east through the laboratory halls to Warden Krieg's chamber.",
        None,
    ),
    "burrwitch riftgate": (
        "Burrwitch Village",
        "Clear the Aetherials surrounding the Burrwitch Village riftgate.",
        None,
    ),
    "burrwitch": (
        "Burrwitch Village",
        "Explore Burrwitch Village and its surrounding cellars.",
        None,
    ),
    "john bourbon": (
        "Devil's Crossing",
        "Captain John Bourbon stands inside the Devil's Crossing prison.",
        None,
    ),
    "prison": (
        "Devil's Crossing",
        "Head inside the Devil's Crossing prison building.",
        None,
    ),
    "east marsh": (
        "Burrwitch Outskirts",
        "Cross the repaired bridge east of Burrwitch Outskirts into the East Marsh.",
        (69, 57),
    ),
    "hallowed hill": (
        "Burrwitch Village",
        "Head north-east along the Burrwitch shoreline toward Hallowed Hill.",
        (72, 53),
    ),
    "depraved sanctuary": (
        "Burrwitch Outskirts",
        "South-east of Burrwitch Outskirts (requires Strange Key from cultists).",
        (64, 62),
    ),
    "sunken reliquary": (
        "Flooded Passage",
        "Inside the Flooded Passage cave, look for the breakable wall / side passage.",
        None,
    ),
    "spined cove": (
        "Arkovian Foothills",
        "Head south-west from Arkovian Foothills toward the rocky coast to enter Spined Cove.",
        (31, 79),
    ),
    "dermapteran hive": (
        "Rotting Croplands",
        "Enter the Dermapteran Hive burrows in the Rotting Croplands north of Homestead.",
        None,
    ),
    "royal hive": (
        "Rotting Croplands",
        "Push north through the Rotting Croplands into the Royal Hive.",
        (38, 19),
    ),
    "amalgamation": (
        "Homestead",
        "Head east from Homestead into the Infested Farms / Conflagration border.",
        None,
    ),
    "darkvale village": (
        "Darkvale Gate",
        "Just south-east of Darkvale Gate along the road from Blood Grove.",
        (25, 15),
    ),
    "tomb of archon barthollem": (
        "Fort Ikon",
        "Inside Fort Ikon, descend into the Tomb of Archon Barthollem.",
        None,
    ),
    "barrowholm mine": (
        "Barrowholm",
        "Enter the Barrowholm Mine right inside Barrowholm village.",
        None,
    ),
    "tomb of the heretic": (
        "Korvan Sands",
        "Rogue-like dungeon in the northern Korvan Sands / Sunbane Oasis border (Skeleton Key).",
        (51, 49),
    ),
    "morgoneth": (
        "Korvan Sands",
        "Grand Magus Morgoneth waits at the end of the Tomb of the Heretic.",
        (51, 49),
    ),
    "sanctuary of horran": (
        "Korvan Plateau",
        "Head north-east from Korvan Plateau into the Sanctuary of Horran.",
        None,
    ),
    # Act 2
    "steps of torment": (
        "Broken Hills",
        "From Broken Hills riftgate, head south-east to the Steps of Torment entrance.",
        (54, 62),
    ),
    "barren highlands": (
        "Broken Hills",
        "Barren Highlands lies just west of Broken Hills.",
        (46, 56),
    ),
    "four hills": (
        "Old Arkovia",
        "Head north-east from Old Arkovia into the Four Hills bandit territory.",
        (55, 47),
    ),
    "hanneffy mine": (
        "Cronley's Hideout",
        "Search the hills around Cronley's Hideout / Four Hills for Hanneffy Mine.",
        None,
    ),
    "cronley": (
        "Cronley's Hideout",
        "Push deeper into Cronley's Hideout.",
        None,
    ),
    "underpass": (
        "Old Arkovia",
        "Head north-west from Old Arkovia toward the Arkovian Undercity.",
        None,
    ),
    "arkovian undercity": (
        "Broken Hills",
        "Enter the Arkovian Undercity south of Broken Hills (via Twin Falls).",
        (24, 54),
    ),
    # Act 3
    "conflagration": (
        "Homestead",
        "From Homestead riftgate, head north-east through the aetherfire road into the Conflagration. The cannons are at the far end by the broken bridge.",
        (45, 28),
    ),
    "immolation": (
        "Deadman's Gulch",
        "Head north from Deadman's Gulch into the Immolation.",
        (34, 48),
    ),
    "port valbury": (
        "Homestead",
        "Head north-east through the Conflagration to reach Port Valbury.",
        (48, 25),
    ),
    "tyrant's hold": (
        "Pine Barrens",
        "From Pine Barrens riftgate, head east-southeast to Tyrant's Hold.",
        (48, 47),
    ),
    "shaded basin": (
        "Pine Barrens",
        "From Pine Barrens riftgate, head south into the Shaded Basin.",
        (44, 49),
    ),
    "jagged waste": (
        "Pine Barrens",
        "Explore the Jagged Waste around the Pine Barrens riftgate.",
        None,
    ),
    "mountain deeps": (
        "Prospector's Trail",
        "From Prospector's Trail, enter the Mountain Deeps cavern.",
        None,
    ),
    "fallow fields": (
        "Homestead",
        "Follow the road north out of Homestead through the Fallow Fields.",
        None,
    ),
    "fort haron": (
        "Blood Grove",
        "From Blood Grove, head north to Fort Haron (east of Darkvale Gate).",
        (30, 16),
    ),
    "darkvale": (
        "Darkvale Gate",
        "Push north-west into Darkvale Village / Darkvale Gate.",
        None,
    ),
    "bolvar": (
        "Blood Grove",
        "Head north-west from Blood Grove along the road toward Darkvale Village to find Bolvar.",
        None,
    ),
    "kymon's sanctuary": (
        "Sorrow's Bastion",
        "At Sorrow's Bastion, go through the door labeled 'Fort Entrance' to enter Kymon's Sanctuary.",
        None,
    ),
    "order of death's vigil": (
        "Sorrow's Bastion",
        "At Sorrow's Bastion, go through the door labeled 'Fort Entrance' to enter the Order of Death's Vigil sanctuary.",
        None,
    ),
    "fort ikon armory": (
        "Fort Ikon",
        "At Fort Ikon, head through the inner gate and enter the door labeled 'Armory'.",
        None,
    ),
    "fort ikon prison": (
        "Fort Ikon",
        "At Fort Ikon, enter the door labeled 'Fort Ikon Prison' right near the riftgate.",
        None,
    ),
    "father kymon": (
        "Sorrow's Bastion",
        "At Sorrow's Bastion, enter the door labeled 'Fort Entrance' to reach Kymon's Sanctuary and speak with Father Kymon.",
        None,
    ),
    "brother elluvius": (
        "Sorrow's Bastion",
        "At Sorrow's Bastion, enter the door labeled 'Fort Entrance' to reach Kymon's Sanctuary; Brother Elluvius is inside.",
        None,
    ),
    "master ravok": (
        "Blood Grove",
        "Head north from Blood Grove riftgate into Fort Haron to eliminate Master Ravok.",
        (30, 16),
    ),
    # Act 4
    "anasteria": (
        "Fort Ikon",
        "Anasteria (The Outcast) is inside the Fort Ikon prison.",
        None,
    ),
    "commander lucius": (
        "Fort Ikon",
        "Commander Lucius is inside the Fort Ikon Armory.",
        None,
    ),
    "lucius": (
        "Fort Ikon",
        "Commander Lucius is inside the Fort Ikon Armory.",
        None,
    ),
    "inner necropolis": (
        "Necropolis Interior",
        "Push east through Gates of Necropolis into the Necropolis Interior to secure the riftgate.",
        None,
    ),
    "seal of the loghorrean": (
        "Necropolis Interior",
        "From Necropolis Interior, descend into the Tomb of the Watchers to reach the Seal of the Loghorrean.",
        (73, 10),
    ),
    "blood wagons": (
        "Necropolis Interior",
        "From Gates of Necropolis / Necropolis Interior, search the northern and eastern courtyards for the Blood Wagons.",
        None,
    ),
    "bastion of chaos": (
        "Necropolis Interior",
        "Head north from Necropolis Interior to the Bastion of Chaos entrance.",
        (69, 6),
    ),
    "obsidian throne": (
        "Plains of Strife",
        "Enter the Chthonic Rift in Plains of Strife to reach the Ashen Waste and Obsidian Throne.",
        None,
    ),
    "necropolis": (
        "Gates of Necropolis",
        "Push east from Fort Ikon through Plains of Strife to Gates of Necropolis.",
        None,
    ),
    # Acts 5–6: Ashes of Malmouth
    "ancient grove": (
        "Ugdenbog",
        "From Ugdenbog riftgate, head south-east into the Ancient Grove.",
        (86, 24),
    ),
    "altar of rattosh": (
        "Barrowholm",
        "Head north from Barrowholm into the Ugdenbog clearing to find the Altar of Rattosh.",
        None,
    ),
    "void's edge": (
        "Barrowholm",
        "Enter the Desolate Wastes rift north of Barrowholm to reach Void's Edge.",
        None,
    ),
    "desolate wastes": (
        "Barrowholm",
        "Enter the Chthonic rift north of Barrowholm to traverse the Desolate Wastes.",
        None,
    ),
    "cinder wastes": (
        "Lone Watch",
        "Enter the Chthonic rift in Mourndale (near Lone Watch) to reach the Cinder Wastes.",
        None,
    ),
    "mourndale": (
        "Lone Watch",
        "Mourndale lies directly around the Lone Watch riftgate.",
        None,
    ),
    "coven of ugdenbog": (
        "Coven's Refuge",
        "Travel to Coven's Refuge in western Ugdenbog.",
        None,
    ),
    "resistance hideout": (
        "Malmouth Steelcap District",
        "Enter the Malmouth Resistance Hideout in Steelcap District (or Sewer Hideout via Malmouth Sewers).",
        None,
    ),
    "sewer hideout": (
        "Malmouth Sewers",
        "Enter the Resistance Sewer Hideout connected to Malmouth Sewers.",
        None,
    ),
    "steelcap district": (
        "Malmouth Steelcap District",
        "Explore Malmouth Steelcap District.",
        None,
    ),
    "candle district": (
        "Malmouth Outskirts",
        "Head north from Malmouth Outskirts into the Candle District.",
        None,
    ),
    "malmouth bridge": (
        "Malmouth Outskirts",
        "Head north from Malmouth Outskirts to the Malmouth city bridge.",
        None,
    ),
    "crown hill": (
        "Malmouth Crown Hill",
        "Push north-east from Steelcap District into Malmouth Crown Hill.",
        None,
    ),
    "fleshworks": (
        "Malmouth Crown Hill",
        "From Malmouth Crown Hill riftgate, enter the Fleshworks.",
        (96, 4),
    ),
    "sanctum of flesh": (
        "Malmouth Crown Hill",
        "Push through the Fleshworks (north of Crown Hill) to reach the Sanctum of Flesh.",
        (96, 4),
    ),
    "the womb": (
        "Malmouth Crown Hill",
        "Inside the Fleshworks (north of Malmouth Crown Hill).",
        None,
    ),
    "malmouth": (
        "Malmouth Outskirts",
        "Head north-east from Lone Watch to Malmouth Outskirts.",
        None,
    ),
    # Act 7: Forgotten Gods
    "korvan basin": (
        "Conclave of the Three",
        "Speak with the Emissary outside Devil's Crossing (or riftgate to Conclave of the Three).",
        None,
    ),
    "shattered realm": (
        "Conclave of the Three",
        "Use the Shattered Realm portal inside the Conclave of the Three.",
        None,
    ),
    # Bounty Tables
    "black legion bounty table": (
        "Fort Ikon",
        "Turn in at the Black Legion Bounty Table (Fort Ikon, Homestead, or Devil's Crossing).",
        None,
    ),
    "kymon's chosen bounty table": (
        "Sorrow's Bastion",
        "Turn in at the Kymon's Chosen Bounty Table in Sorrow's Bastion.",
        None,
    ),
    "order of death's vigil bounty table": (
        "Sorrow's Bastion",
        "Turn in at the Order of Death's Vigil Bounty Table in Sorrow's Bastion.",
        None,
    ),
    "rover bounty table": (
        "Old Arkovia",
        "Turn in at the Rover Bounty Table in the Old Arkovia camp.",
        None,
    ),
    "devil's crossing bounty table": (
        "Devil's Crossing",
        "Turn in at the Devil's Crossing Bounty Table.",
        None,
    ),
    "homestead bounty table": (
        "Homestead",
        "Turn in at the Homestead Bounty Table.",
        None,
    ),
    "outcast's bounty table": (
        "Fort Ikon",
        "Turn in at Anasteria's Bounty Table inside Fort Ikon prison.",
        None,
    ),
    "coven of ugdenbog bounty table": (
        "Coven's Refuge",
        "Turn in at the Coven of Ugdenbog Bounty Table in Coven's Refuge.",
        None,
    ),
    "barrowholm bounty table": (
        "Barrowholm",
        "Turn in at the Barrowholm Bounty Table.",
        None,
    ),
    "malmouth bounty table": (
        "Malmouth Steelcap District",
        "Turn in at the Malmouth Resistance Bounty Table in Steelcap District.",
        None,
    ),
    "witch god bounty table": (
        "Conclave of the Three",
        "Turn in at the Witch God Bounty Table in the Conclave of the Three.",
        None,
    ),
}

# Quest journal area header fallbacks when no specific hub/landmark appears in text.
AREA_FALLBACK: dict[str, tuple[str, str]] = {
    "the resistance": ("Devil's Crossing", "Check Devil's Crossing or the Act 1 road north-east."),
    "devil's crossing": ("Devil's Crossing", ""),
    "the outlaw threat": ("Cronley's Hideout", "Check Old Arkovia and Cronley's Hideout."),
    "the search for food": ("Homestead", "Check Homestead and the surrounding farmlands."),
    "the trials of homestead": ("Homestead", ""),
    "the chthonic menace": ("Gates of Necropolis", "Push east from Fort Ikon toward the Necropolis."),
    "the outcast": ("Fort Ikon", "Anasteria is in the Fort Ikon prison."),
    "kymon's chosen": ("Sorrow's Bastion", ""),
    "order of death's vigil": ("Sorrow's Bastion", ""),
    "jagged waste": ("Pine Barrens", ""),
    "the march to malmouth": ("Ugdenbog", ""),
    "the search for ulgrim": ("Ugdenbog", ""),
    "coven of ugdenbog": ("Coven's Refuge", ""),
    "barrowholm": ("Barrowholm", ""),
    "void's edge": ("Barrowholm", ""),
    "the liberation of malmouth": ("Malmouth Steelcap District", ""),
    "malmouth": ("Malmouth Steelcap District", ""),
    "korvan basin": ("Conclave of the Three", ""),
    "the eldritch sun": ("Conclave of the Three", ""),
    "witch gods": ("Conclave of the Three", ""),
    "the shattered realm": ("Conclave of the Three", ""),
}


def build_graph() -> dict[str, list[str]]:
    graph: dict[str, list[str]] = {}
    for left, right in ROAD:
        graph.setdefault(left, []).append(right)
        graph.setdefault(right, []).append(left)
    return graph


GRAPH: dict[str, list[str]] = build_graph()
HUB_BY_NORM: dict[str, str] = {name.lower(): name for name in GRAPH}

# Sorted longest-first so "inner necropolis" always beats "necropolis".
_LANDMARKS_ORDERED = sorted(LANDMARKS.items(), key=lambda item: len(item[0]), reverse=True)
_HUBS_ORDERED = sorted(HUB_BY_NORM.items(), key=lambda item: len(item[0]), reverse=True)


def normalize_place(name: str) -> str:
    name = name.replace("\u2019", "'").replace("\u2018", "'")
    name = " ".join(name.split()).lower()
    if name.startswith("the "):
        name = name[4:]
    if name.endswith(" rift"):
        name = name[:-5].strip()
    return name


def resolve_hub(tag: str, names: dict[str, str]) -> str:
    """Resolve an internal game tag or .dbr string to a canonical hub name in GRAPH."""
    if not tag:
        return ""
    if tag in CANON:
        return CANON[tag]
    if tag.startswith("tag"):
        written = names.get(tag, "")
        if written:
            found = HUB_BY_NORM.get(normalize_place(written))
            if found:
                return found
    return ""


def compass_bearing(start: str, end: str) -> str:
    """Return an 8-point compass direction (e.g. 'north-east') from start hub to end hub."""
    if start not in MAP_POS or end not in MAP_POS:
        return ""
    if HUB_REGION.get(start) != HUB_REGION.get(end):
        return ""
    ax, ay = MAP_POS[start]
    bx, by = MAP_POS[end]
    dx = bx - ax
    dy = by - ay  # screen y grows south
    if math.hypot(dx, dy) < 1e-6:
        return ""
    # atan2(-dy, dx): 0 = East, 90 = North, 180 = West, -90 = South
    deg = math.degrees(math.atan2(-dy, dx))
    if deg < 0:
        deg += 360.0
    dirs = (
        "east",
        "north-east",
        "north",
        "north-west",
        "west",
        "south-west",
        "south",
        "south-east",
    )
    index = int((deg + 22.5) // 45) % 8
    return dirs[index]


def match_label(text: str) -> tuple[str, str, tuple[float, float] | None] | None:
    """Match a text snippet against known landmarks and riftgate hubs."""
    key = normalize_place(text)
    if not key:
        return None
    # Strip basic punctuation around words for cleaner boundary matching.
    cleaned = key.replace(",", " ").replace(".", " ").replace(";", " ").replace(":", " ")
    padded = f" {' '.join(cleaned.split())} "
    for landmark, (hub, note, xy) in _LANDMARKS_ORDERED:
        if f" {landmark} " in padded:
            return hub, note, xy
    for norm, hub in _HUBS_ORDERED:
        if f" {norm} " in padded:
            return hub, "", None
    return None


def destination_for(step: dict) -> tuple[str, str, str, tuple[float, float] | None]:
    """Determine (goal_hub, final_leg_note, display_label, optional_xy) for a quest step."""
    place = step.get("place") or ""
    # Check active objective lines first so specific phrases like "Inner Necropolis Riftgate"
    # beat generic regex-extracted place snippets like "Necropolis".
    fields = list(step.get("lines") or [])
    fields.append(place)
    fields.append(step.get("name") or "")
    fields.append(step.get("detail") or "")
    fields.append(step.get("area") or "")

    goal = ""
    note = ""
    landmark_xy: tuple[float, float] | None = None
    for field in fields:
        if not field:
            continue
        found = match_label(field)
        if found:
            goal, note, landmark_xy = found
            break

    if not goal:
        area_key = normalize_place(step.get("area") or "")
        if area_key in AREA_FALLBACK:
            goal, note = AREA_FALLBACK[area_key]

    label = place or goal or step.get("area") or "this quest"
    return goal, note, label, landmark_xy


def bfs(start: str, goal: str) -> list[str] | None:
    """Shortest path (by hop count) between two hubs on the road graph."""
    if start not in GRAPH or goal not in GRAPH:
        return None
    if start == goal:
        return [start]
    previous: dict[str, str | None] = {start: None}
    queue = deque([start])
    while queue:
        node = queue.popleft()
        for nxt in GRAPH[node]:
            if nxt in previous:
                continue
            previous[nxt] = node
            if nxt == goal:
                path = [goal]
                while path[-1] != start:
                    prev = previous[path[-1]]
                    if prev is None:
                        break
                    path.append(prev)
                path.reverse()
                return path
            queue.append(nxt)
    return None


def choose_path(current: str | None, unlocked: set[str], goal: str) -> tuple[list[str], bool] | None:
    """Pick the fastest route to goal: walking from current or rifting to an unlocked gate first."""
    if goal not in GRAPH:
        return None
    starts: list[str] = []
    if current and current in GRAPH:
        starts.append(current)
    for hub in sorted(unlocked):
        if hub in GRAPH and hub not in starts:
            starts.append(hub)
    # Cross-realm fallback: if goal is in Korvan Basin and no Korvan gate is unlocked yet,
    # route via Conclave of the Three (Emissary portal).
    if not starts and HUB_REGION.get(goal) == "korvan":
        starts.append("Conclave of the Three")

    best = None
    for start in starts:
        path = bfs(start, goal)
        if not path:
            continue
        walks = len(path) - 1
        rift = not (current and start == current)
        # Prefer fewest walking hops; tie-break by no riftgate needed.
        rank = (walks, 1 if rift else 0, start.lower())
        if best is None or rank < best[0]:
            best = (rank, path, rift)
    if best is None:
        return None
    return best[1], best[2]


def _english_list(items: list[str]) -> str:
    if len(items) == 1:
        return items[0]
    if len(items) == 2:
        return f"{items[0]} and {items[1]}"
    return ", ".join(items[:-1]) + f", and {items[-1]}"


def build_turn_by_turn(path: list[str], rift: bool, current: str | None) -> list[dict]:
    """Produce structured step-by-step legs with compass bearings for UI rendering."""
    legs: list[dict] = []
    if not path:
        return legs
    if rift:
        legs.append(
            {
                "type": "rift",
                "from": current or "",
                "to": path[0],
                "bearing": "",
                "text": f"Open a riftgate to {path[0]}",
            }
        )
    for idx in range(len(path) - 1):
        a, b = path[idx], path[idx + 1]
        bearing = compass_bearing(a, b)
        dir_phrase = f"head {bearing}" if bearing else "walk"
        legs.append(
            {
                "type": "walk",
                "from": a,
                "to": b,
                "bearing": bearing,
                "text": f"From {a}, {dir_phrase} to {b}",
            }
        )
    return legs


def phrase_path(path: list[str], rift: bool, goal: str) -> str:
    """Turn a path into concise, compass-aware plain-English wayfinding directions."""
    if not path:
        return ""
    if not rift and len(path) == 1:
        return f"You are already in {goal}."
    first_bearing = compass_bearing(path[0], path[1]) if len(path) >= 2 else ""
    walk_verb = f"head {first_bearing}" if first_bearing else "walk"
    if not rift and len(path) == 2:
        return f"From {path[0]}, {walk_verb} to {goal}."
    if not rift:
        return f"From {path[0]}, {walk_verb} through {_english_list(path[1:-1])} to {goal}."
    if len(path) == 1:
        return f"Open a riftgate to {goal}."
    if len(path) == 2:
        return f"Open a riftgate to {path[0]}, then {walk_verb} to {goal}."
    return f"Open a riftgate to {path[0]}, then {walk_verb} through {_english_list(path[1:-1])} to {goal}."


def route_plan(step: dict, where: dict) -> dict:
    """Compute full structured route plan for a quest step."""
    goal, note, label, landmark_xy = destination_for(step)
    current = where["area"] if where["known"] and not where["crucible"] else None
    chosen = choose_path(current, where["unlocked"], goal) if goal else None
    path, rift = chosen if chosen else ([], False)
    legs = build_turn_by_turn(path, rift, current) if chosen else []
    region = HUB_REGION.get(goal, HUB_REGION.get(current or "", "cairn"))
    return {
        "goal": goal,
        "note": note,
        "label": label,
        "landmark_xy": list(landmark_xy) if landmark_xy else None,
        "region": region,
        "current": current,
        "path": path,
        "rift": bool(rift) if chosen else False,
        "legs": legs,
        "known": where["known"],
        "crucible": where["crucible"],
        "reachable": chosen is not None,
    }


def route_text(step: dict, where: dict) -> str:
    """Format a human-readable route summary including final-leg landmark hints."""
    plan = step.get("plan") or route_plan(step, where)
    if not plan["reachable"]:
        if plan["goal"] and HUB_REGION.get(plan["goal"]) == "korvan":
            text = f"Use the Emissary portal outside Devil's Crossing to enter Korvan Basin, then head to {plan['goal']}."
        else:
            text = f"Head to {plan['label']} (no unlocked riftgate route found)."
    else:
        text = phrase_path(plan["path"], plan["rift"], plan["goal"])
    if plan["crucible"]:
        text = "You are in the Crucible. " + text
    elif not plan["known"]:
        text = "Last save did not name your area. " + text
    if plan["note"]:
        if not text.endswith("."):
            text += "."
        text += " " + plan["note"]
    return text
