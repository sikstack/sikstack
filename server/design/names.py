"""A design build's friendly name: the one label of its address on the user-pages domain.

``<word>-<word>-<6>``: an adjective, a noun and six characters of ``[a-z0-9]``, such as
``quiet-harbor-4k7m2x`` (``https://quiet-harbor-4k7m2x.sikstack.page``). Stored on the build's
row (``design_builds.name``, unique), so the design origin maps a ``Host`` back to its build
by a lookup; the build id stays the key and the viewer's address.

The words are curated: plain, short, lowercase ``a-z`` only, and none that reads as a brand,
a sign-in, an account, security or money (``BANNED``), since a name is the first thing a
browser's phishing check and a reader see. ``tests/test_design_names.py`` holds the lists to
that. About 2^14 word pairs times 36^6 tails: guessing a name opens nothing anyway (the host
admits only a member's ticket, the cookie it trades for, or a share link while on).

A frame session's host (``s-<26 base32>``) has one hyphen and a name two, so the two label
shapes never meet (``is_name``, ``server.design.sessions``).
"""

from __future__ import annotations

import re
import secrets

_TAIL_ALPHABET = "abcdefghijklmnopqrstuvwxyz0123456789"
TAIL_CHARS = 6

ADJECTIVES: tuple[str, ...] = (
    "amber", "ample", "airy", "arched", "autumn", "balmy", "bold", "brave", "breezy", "bright",
    "brisk", "broad", "calm", "candid", "civic", "clear", "clever", "cloudy", "coastal", "cosmic",
    "cozy", "crisp", "curious", "dapper", "daring", "dawn", "deep", "dewy", "distant", "dusky",
    "eager", "early", "earnest", "easy", "elder", "even", "fabled", "fair", "fancy", "fern",
    "fleet", "floral", "fond", "fresh", "frosty", "gentle", "giant", "glad", "glassy", "grand",
    "grassy", "green", "hazel", "hazy", "hearty", "humble", "icy", "indigo", "inland", "ivory",
    "jade", "jolly", "keen", "kind", "lacy", "late", "lavish", "leafy", "lilac", "lively",
    "lofty", "loyal", "lucid", "lunar", "mellow", "merry", "mild", "minty", "misty", "modern",
    "mossy", "nimble", "noble", "north", "oaken", "ocean", "olive", "orange", "pale", "patient",
    "peach", "pebbly", "plain", "plucky", "polar", "polite", "proud", "quick", "quiet", "rainy",
    "rapid", "ready", "regal", "rosy", "round", "royal", "ruby", "rustic", "sandy", "scarlet",
    "serene", "shady", "sharp", "shiny", "silent", "silky", "simple", "sleek", "slow", "smooth",
    "snowy", "soft", "solar", "sonic", "spare", "spry", "steady", "still", "stormy", "sturdy",
    "sunny", "swift", "tall", "tame", "tidal", "tidy", "tiny", "topaz", "tranquil", "trusty",
    "twin", "upbeat", "urban", "velvet", "vivid", "warm", "wavy", "west", "wild", "windy",
    "wise", "witty", "woolly", "young", "zesty",
)

NOUNS: tuple[str, ...] = (
    "acorn", "alder", "anchor", "apricot", "arbor", "aspen", "atlas", "badger", "bamboo", "basin",
    "bay", "beacon", "beech", "berry", "birch", "bison", "bloom", "bluff", "boulder", "brook",
    "canyon", "cape", "cedar", "chalk", "cliff", "clover", "comet", "coral", "cove", "crane",
    "creek", "cricket", "cypress", "daisy", "delta", "dune", "eagle", "ember", "falcon", "fern",
    "field", "finch", "fjord", "flint", "forest", "fox", "garden", "gecko", "glacier", "glade",
    "grove", "gull", "harbor", "hazel", "heath", "heron", "hill", "hollow", "island", "ivy",
    "jasmine", "juniper", "kelp", "kestrel", "lagoon", "lake", "lantern", "lark", "laurel", "ledge",
    "lily", "linden", "lotus", "lynx", "maple", "marsh", "meadow", "mesa", "meteor", "mint",
    "moon", "moss", "moth", "nebula", "nest", "oak", "oasis", "orbit", "orchard", "osprey",
    "otter", "owl", "panda", "pebble", "pelican", "pine", "planet", "plover", "pond", "poppy",
    "prairie", "quail", "quartz", "rain", "raven", "reed", "reef", "ridge", "river", "robin",
    "sage", "sequoia", "shore", "sparrow", "spruce", "star", "stone", "stream", "summit", "swan",
    "thicket", "thistle", "thrush", "tide", "trail", "tulip", "tundra", "valley", "violet", "walnut",
    "wave", "willow", "wren", "yarrow", "zephyr",
)

#: Words no name may hold, whole or inside a word: brands, sign-ins and accounts, security, money.
BANNED: tuple[str, ...] = (
    "sikstack", "google", "apple", "microsoft", "amazon", "paypal", "github", "claude",
    "login", "logon", "signin", "signup", "sign", "account", "auth", "password", "passwd", "verify",
    "secure", "security", "admin", "support", "update", "confirm", "recover", "unlock", "billing",
    "bank", "pay", "wallet", "coin", "cash", "money", "card", "credit", "invoice", "refund", "gold",
    "prize", "gift", "bonus", "free", "official", "mail", "phone",
)

_NAME = re.compile(r"[a-z]{2,12}-[a-z]{2,12}-[a-z0-9]{6}")


def new_name() -> str:
    """A fresh friendly name: two words and six random characters."""

    tail = "".join(secrets.choice(_TAIL_ALPHABET) for _ in range(TAIL_CHARS))
    return f"{secrets.choice(ADJECTIVES)}-{secrets.choice(NOUNS)}-{tail}"


def is_name(label: str) -> bool:
    """Whether a host label has a friendly name's shape (``<word>-<word>-<6 [a-z0-9]>``)."""

    return _NAME.fullmatch(label) is not None
