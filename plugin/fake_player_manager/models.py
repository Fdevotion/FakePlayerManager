"""Data model of a managed fake player."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

Position = Tuple[float, float, float]
Facing = Tuple[float, float]


@dataclass
class FakePlayerRecord:
    """Everything the plugin remembers about one fake player."""

    name: str
    dimension: str = 'overworld'
    gamemode: str = 'survival'
    position: Optional[Position] = None
    facing: Optional[Facing] = None
    auto_respawn: bool = True
    note: str = ''
    display_name: str = ''
    created_at: float = field(default_factory=time.time)

    @property
    def key(self) -> str:
        return self.name.lower()

    @property
    def label(self) -> str:
        """Name shown in chat: the editable display name, falling back to the real name."""
        return self.display_name or self.name

    def to_dict(self) -> Dict[str, Any]:
        return {
            'name': self.name,
            'dimension': self.dimension,
            'gamemode': self.gamemode,
            'position': list(self.position) if self.position is not None else None,
            'facing': list(self.facing) if self.facing is not None else None,
            'auto_respawn': self.auto_respawn,
            'note': self.note,
            'display_name': self.display_name,
            'created_at': self.created_at,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'FakePlayerRecord':
        return cls(
            name=str(data['name']),
            dimension=str(data.get('dimension') or 'overworld'),
            gamemode=str(data.get('gamemode') or 'survival'),
            position=_as_tuple(data.get('position'), 3),
            facing=_as_tuple(data.get('facing'), 2),
            auto_respawn=bool(data.get('auto_respawn', True)),
            note=str(data.get('note') or ''),
            display_name=str(data.get('display_name') or ''),
            created_at=float(data.get('created_at') or 0.0),
        )


@dataclass
class GroupMember:
    """One fake player slot inside a group, with its own spawn snapshot."""

    name: str
    dimension: str = 'overworld'
    gamemode: str = 'survival'
    position: Optional[Position] = None
    facing: Optional[Facing] = None
    display_name: str = ''

    @property
    def key(self) -> str:
        return self.name.lower()

    @property
    def label(self) -> str:
        return self.display_name or self.name

    def to_dict(self) -> Dict[str, Any]:
        return {
            'name': self.name,
            'dimension': self.dimension,
            'gamemode': self.gamemode,
            'position': list(self.position) if self.position is not None else None,
            'facing': list(self.facing) if self.facing is not None else None,
            'display_name': self.display_name,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'GroupMember':
        return cls(
            name=str(data['name']),
            dimension=str(data.get('dimension') or 'overworld'),
            gamemode=str(data.get('gamemode') or 'survival'),
            position=_as_tuple(data.get('position'), 3),
            facing=_as_tuple(data.get('facing'), 2),
            display_name=str(data.get('display_name') or ''),
        )

    def to_record(self) -> 'FakePlayerRecord':
        """Materialise this member as a managed fake player record."""
        return FakePlayerRecord(
            name=self.name,
            dimension=self.dimension,
            gamemode=self.gamemode,
            position=self.position,
            facing=self.facing,
            display_name=self.display_name,
        )


@dataclass
class GroupAction:
    """An action that is replayed when a group member comes online."""

    action: str
    mode: str = 'once'  # 'once' | 'continuous' (use / attack only)
    interval: int = 20  # ticks, continuous mode only
    delay_seconds: float = 1.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            'action': self.action,
            'mode': self.mode,
            'interval': self.interval,
            'delay_seconds': self.delay_seconds,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'GroupAction':
        return cls(
            action=str(data['action']),
            mode=str(data.get('mode') or 'once'),
            interval=int(data.get('interval') or 20),
            delay_seconds=float(data.get('delay_seconds') or 1.0),
        )


@dataclass
class GroupRecord:
    """A named set of fake player spawn snapshots plus their join actions."""

    name: str
    members: List[GroupMember] = field(default_factory=list)
    actions: List[GroupAction] = field(default_factory=list)
    display_name: str = ''
    created_at: float = field(default_factory=time.time)

    @property
    def key(self) -> str:
        return self.name.lower()

    @property
    def label(self) -> str:
        return self.display_name or self.name

    def member(self, name: str) -> Optional[GroupMember]:
        key = name.lower()
        for member in self.members:
            if member.key == key:
                return member
        return None

    def to_dict(self) -> Dict[str, Any]:
        return {
            'name': self.name,
            'members': [member.to_dict() for member in self.members],
            'actions': [action.to_dict() for action in self.actions],
            'display_name': self.display_name,
            'created_at': self.created_at,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'GroupRecord':
        members = [
            GroupMember.from_dict(entry)
            for entry in data.get('members') or []
            if isinstance(entry, dict)
        ]
        actions = [
            GroupAction.from_dict(entry)
            for entry in data.get('actions') or []
            if isinstance(entry, dict)
        ]
        return cls(
            name=str(data['name']),
            members=members,
            actions=actions,
            display_name=str(data.get('display_name') or ''),
            created_at=float(data.get('created_at') or 0.0),
        )


def _as_tuple(value: Any, length: int) -> Optional[Tuple[float, ...]]:
    if not isinstance(value, (list, tuple)) or len(value) != length:
        return None
    try:
        numbers: List[float] = [float(item) for item in value]
    except (TypeError, ValueError):
        return None
    if length == 3:
        return numbers[0], numbers[1], numbers[2]  # type: ignore[return-value]
    return numbers[0], numbers[1]  # type: ignore[return-value]
