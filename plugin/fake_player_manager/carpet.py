"""Carpet ``/player`` command construction and error detection.

Only the subset that the plugin exposes is generated here.  Keeping the
generation in one place makes it trivial to adapt to future Carpet syntax
changes and lets the unit tests cover every command shape.
"""

from __future__ import annotations

import re
from typing import List, NamedTuple, Optional

from fake_player_manager.models import Facing, FakePlayerRecord, Position

PLAYER_COMMAND = 'player'

SIMPLE_ACTIONS = (
    'stop',
    'jump',
    'sneak',
    'unsneak',
    'sprint',
    'unsprint',
    'drop',
    'dropStack',
    'swapHands',
    'mount',
    'dismount',
)

MOVE_DIRECTIONS = ('forward', 'backward', 'left', 'right')
LOOK_DIRECTIONS = ('north', 'south', 'east', 'west', 'up', 'down')
GAMEMODES = ('survival', 'creative', 'adventure', 'spectator')
DIMENSIONS = ('overworld', 'the_nether', 'the_end')


def num(value: float) -> str:
    """Render a coordinate / angle the way Carpet expects it."""
    if float(value).is_integer():
        return str(int(value))
    return ('%.3f' % value).rstrip('0').rstrip('.')


def username(name: str) -> str:
    """Quote a name only when it could break the command parser."""
    if re.fullmatch(r'[A-Za-z0-9_.+-]+', name):
        return name
    return '"{}"'.format(name.replace('"', ''))


def build_spawn(record: FakePlayerRecord) -> str:
    """Render ``/player <name> spawn ...`` using Carpet 26.3 grammar.

    Verified against a real server: the spawn node has exactly two shapes:

    * ``spawn [in <gamemode>]`` -- no coordinates, gamemode only;
    * ``spawn at <x> <y> <z> facing <yaw> <pitch> [in <dimension>] [in <gamemode>]``.

    ``facing`` is mandatory as soon as ``at`` is used, a dimension can only be
    selected together with the coordinates and the gamemode can only follow the
    dimension.  :meth:`FakePlayerManager.spawn` rejects non-overworld
    dimensions without coordinates before this function is called.
    """
    parts: List[str] = [PLAYER_COMMAND, username(record.name), 'spawn']
    if record.position is not None:
        parts += ['at', *(num(value) for value in record.position)]
        facing = record.facing if record.facing is not None else (0.0, 0.0)
        parts += ['facing', *(num(value) for value in facing)]
        parts += ['in', record.dimension or 'overworld']
        if record.gamemode:
            parts += ['in', record.gamemode]
    else:
        if record.dimension and record.dimension != 'overworld':
            raise ValueError('Carpet needs explicit coordinates to spawn in {!r}'.format(record.dimension))
        if record.gamemode:
            parts += ['in', record.gamemode]
    return ' '.join(parts)


def build_kill(name: str) -> str:
    return '{} {} kill'.format(PLAYER_COMMAND, username(name))


def build_action(name: str, action: str) -> str:
    if action not in SIMPLE_ACTIONS:
        raise ValueError('Unsupported fake player action: {!r}'.format(action))
    return '{} {} {}'.format(PLAYER_COMMAND, username(name), action)


def build_use_attack(name: str, action: str, mode: Optional[str] = None, interval: Optional[int] = None) -> str:
    if action not in ('use', 'attack'):
        raise ValueError('Unsupported action: {!r}'.format(action))
    parts = [PLAYER_COMMAND, username(name), action]
    if mode is not None:
        parts.append(mode)
        if mode == 'continuous' and interval is not None:
            parts += ['interval', str(int(interval))]
    return ' '.join(parts)


def build_move(name: str, direction: str) -> str:
    if direction not in MOVE_DIRECTIONS:
        raise ValueError('Unsupported direction: {!r}'.format(direction))
    return '{} {} move {}'.format(PLAYER_COMMAND, username(name), direction)


def build_look(name: str, direction: Optional[str] = None, yaw: Optional[float] = None, pitch: Optional[float] = None) -> str:
    parts = [PLAYER_COMMAND, username(name), 'look']
    if direction is not None:
        if direction not in LOOK_DIRECTIONS:
            raise ValueError('Unsupported look direction: {!r}'.format(direction))
        parts.append(direction)
    else:
        if yaw is None or pitch is None:
            raise ValueError('look() needs either a direction or yaw + pitch')
        parts += [num(yaw), num(pitch)]
    return ' '.join(parts)


def build_turn(name: str, yaw: float) -> str:
    return '{} {} turn {}'.format(PLAYER_COMMAND, username(name), num(yaw))


def build_goto(name: str, position: Position) -> str:
    return '{} {} at {}'.format(PLAYER_COMMAND, username(name), ' '.join(num(value) for value in position))


def build_face(name: str, facing: Facing) -> str:
    return '{} {} facing {}'.format(PLAYER_COMMAND, username(name), ' '.join(num(value) for value in facing))


def build_hotbar(name: str, slot: int) -> str:
    return '{} {} hotbar {}'.format(PLAYER_COMMAND, username(name), int(slot))


def build_shadow(name: str, target: str) -> str:
    return '{} {} shadow {}'.format(PLAYER_COMMAND, username(name), username(target))


# ------------------------------------------------------------- connection
class ConnectionEvent(NamedTuple):
    """A fake player logged in / lost connection, parsed from the console."""

    name: str
    kind: str  # 'joined' | 'left'


# ``SmokeBot[local] logged in with entity id 13 at (0.0, 64.0, 0.0)``
_JOIN_PATTERN = re.compile(r'(?P<name>[A-Za-z0-9_]{1,16})(?:\[\w+\])? logged in with entity id')
# ``SmokeBot lost connection: Killed``
_LEFT_PATTERN = re.compile(r'(?P<name>[A-Za-z0-9_]{1,16})(?:\[\w+\])? lost connection:')


def parse_connection(content: str) -> Optional[ConnectionEvent]:
    """Detect the connection lines Carpet prints for fake players.

    MCDR's vanilla handler only reports ``joined the game`` / ``left the
    game``, which fake players never print, so the plugin watches the raw
    server output instead.
    """
    if not content:
        return None
    plain = _FORMATTING_CODE.sub('', content)
    match = _JOIN_PATTERN.search(plain)
    if match is not None:
        return ConnectionEvent(match.group('name'), 'joined')
    match = _LEFT_PATTERN.search(plain)
    if match is not None:
        return ConnectionEvent(match.group('name'), 'left')
    return None


# ---------------------------------------------------------------- failures
class Failure(NamedTuple):
    key: str
    name: Optional[str]


_FORMATTING_CODE = re.compile(r'§.')

_FAILURE_PATTERNS = (
    ('already_logged_on', re.compile(r'Player (?P<name>\S+) is already logged on')),
    ('logging_on', re.compile(r'Player (?P<name>\S+) is currently logging on')),
    ('name_too_long', re.compile(r'Player name: (?P<name>\S+) is too long')),
    ('banned', re.compile(r'Player (?P<name>\S+) is banned on this server')),
    ('outside_world', re.compile(r'Player (?P<name>\S+) cannot be placed outside of the world')),
    ('offline_spawn_disabled', re.compile(r"Player (?P<name>\S+) doesn't exist and cannot spawn in online mode")),
    ('not_fake_player', re.compile(r'Only fake players can be moved or killed')),
    ('not_existing', re.compile(r'Can only manipulate existing players')),
    ('cannot_shadow', re.compile(r'Cannot shadow fake players')),
    ('cannot_shadow', re.compile(r'Cannot shadow single-player server owner')),
    ('invalid_grammar', re.compile(r'Incorrect argument for command')),
    ('unknown_dimension', re.compile(r"Unknown dimension '[^']+'")),
)


def detect_failure(content: str) -> Optional[Failure]:
    """Map a server console line to a Carpet failure, if it is one."""
    if not content:
        return None
    plain = _FORMATTING_CODE.sub('', content)
    for key, pattern in _FAILURE_PATTERNS:
        match = pattern.search(plain)
        if match is not None:
            return Failure(key, match.groupdict().get('name'))
    return None
