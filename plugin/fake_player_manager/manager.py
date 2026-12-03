"""Core state machine of the Fake Player Manager plugin.

The manager owns every piece of mutable state:

* the persistent :class:`~fake_player_manager.store.PlayerStore`,
* which managed fake players are currently online on the server,
* the commands that were sent but not confirmed yet (join / leave / error).

Nothing in this module depends on MCDR's command tree, which keeps it easy to
unit test with a fake server object.
"""

from __future__ import annotations

import itertools
import re
import threading
import time
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional

from mcdreforged.api.all import CommandSource, Info, PluginServerInterface

from fake_player_manager import carpet
from fake_player_manager.config import VALID_GAMEMODES, Config
from fake_player_manager.models import (
    FakePlayerRecord,
    Facing,
    GroupAction,
    GroupMember,
    GroupRecord,
    Position,
)
from fake_player_manager.store import GroupStore, PlayerStore

_DIMENSION_RE = re.compile(r'[a-z0-9_.:-]+')

_SUCCESS_KEYS = {
    'spawn': 'reply.spawn.success',
    'respawn': 'reply.respawn.success',
    'kill': 'reply.kill.success',
}

_TIMEOUT_KEYS = {
    'spawn': 'reply.spawn.timeout',
    'respawn': 'reply.respawn.timeout',
    'kill': 'reply.kill.timeout',
}

_GROUP_ACTIONS = ('use', 'attack') + carpet.SIMPLE_ACTIONS


@dataclass
class _PendingAttempt:
    """A command that the server has not confirmed yet."""

    key: str
    name: str
    kind: str  # 'spawn' | 'kill' | 'respawn'
    source: CommandSource
    is_new: bool
    token: int
    silent: bool = False
    timer: Optional[threading.Timer] = None


class FakePlayerManager:
    def __init__(self, server: PluginServerInterface, config: Config):
        self.server = server
        self.logger = server.logger
        self.config = config
        self.store = PlayerStore(server)
        self.store.load()
        self.groups = GroupStore(server)
        self.groups.load()

        self._lock = threading.RLock()
        self._online: Dict[str, FakePlayerRecord] = {}
        self._pending: Dict[str, _PendingAttempt] = {}
        self._recent_control: Dict[str, tuple] = {}
        self._action_timers: List[threading.Timer] = []
        self._tokens = itertools.count(1)
        self._closed = False

    # ------------------------------------------------------------- lifecycle
    def reload_config(self, config: Config) -> None:
        with self._lock:
            self.config = config
        self.logger.info('[FPM] Configuration reloaded')

    def close(self) -> None:
        with self._lock:
            self._closed = True
            for attempt in list(self._pending.values()):
                self._cancel_timer(attempt)
            self._pending.clear()
            self._cancel_action_timers()
            self._online.clear()
            self._recent_control.clear()
        self.logger.info('[FPM] Fake player manager stopped')

    # ---------------------------------------------------------------- queries
    def is_online(self, name: str) -> bool:
        with self._lock:
            return name.lower() in self._online

    def online_count(self) -> int:
        with self._lock:
            return len(self._online)

    def online_records(self) -> List[FakePlayerRecord]:
        with self._lock:
            return list(self._online.values())

    def records(self) -> List[FakePlayerRecord]:
        return sorted(self.store.all(), key=lambda record: record.name.lower())

    # -------------------------------------------------------- event entrypoints
    def on_player_joined(self, player: str) -> None:
        # Real players and (on some setups) fake players arrive here.  Fake
        # players normally only show up in ``on_info`` (Carpet does not print
        # the vanilla "joined the game" line).
        self.handle_joined(player)

    def on_player_left(self, player: str) -> None:
        self.handle_left(player)

    def handle_joined(self, player: str) -> None:
        attempt: Optional[_PendingAttempt] = None
        with self._lock:
            record = self.store.get(player)
            if record is None:
                return
            attempt = self._pending.pop(record.key, None)
            if attempt is None and record.key in self._online:
                return  # already known, e.g. both the MCDR event and the log line fired
            self._online[record.key] = record
            if attempt is not None:
                self._cancel_timer(attempt)
        if attempt is not None:
            self.logger.info('[FPM] %s joined (requested by %s)', record.name, attempt.kind)
            self._notify_attempt(attempt, _SUCCESS_KEYS[attempt.kind], record.name)
        else:
            self.logger.info('[FPM] %s is now online', record.name)
        self._trigger_group_actions(record.name)

    def handle_left(self, player: str) -> None:
        attempt: Optional[_PendingAttempt] = None
        with self._lock:
            key = player.lower()
            record = self._online.pop(key, None) or self.store.get(player)
            attempt = self._pending.pop(key, None)
            if attempt is not None:
                self._cancel_timer(attempt)
            if attempt is not None and attempt.kind == 'kill' and record is not None:
                self.store.remove(record.name)

        if attempt is not None:
            self.logger.info('[FPM] %s left as requested (%s)', player, attempt.kind)
            if attempt.kind == 'kill':
                self._notify_attempt(attempt, 'reply.kill.success', player)
            elif attempt.kind == 'respawn' and record is not None:
                self._spawn_after_kill(record, source=attempt.source, silent=attempt.silent)
        elif record is not None:
            self.logger.info('[FPM] %s left unexpectedly', record.name)
            if (
                self.config.respawn_after_unexpected_leave
                and record.auto_respawn
                and self.server.is_server_running()
            ):
                self._schedule_respawn(record, delay=2.0)

    def on_info(self, info: Info) -> None:
        content = (info.content or info.raw_content or '').strip()
        failure = carpet.detect_failure(content)
        if failure is None:
            event = carpet.parse_connection(content)
            if event is not None:
                record = self.store.get(event.name)
                if record is not None:
                    if event.kind == 'joined':
                        self.handle_joined(record.name)
                    else:
                        self.handle_left(record.name)
            return
        attempt: Optional[_PendingAttempt] = None
        source: Optional[CommandSource] = None
        with self._lock:
            if failure.name:
                attempt = self._pending.pop(failure.name.lower(), None)
            else:
                # Carpet prints a few name-less errors ("Only fake players can
                # be moved or killed").  Attribute them when exactly one kill /
                # respawn request is in flight.
                candidates = [
                    (key, pending)
                    for key, pending in self._pending.items()
                    if pending.kind in ('kill', 'respawn')
                ]
                if len(candidates) == 1:
                    key, pending = candidates[0]
                    attempt = self._pending.pop(key, None)
            if attempt is not None:
                self._cancel_timer(attempt)
                if attempt.is_new and attempt.kind == 'spawn':
                    self.store.remove(attempt.name)
            else:
                source = self._pop_recent_control(failure.name)
                if failure.key == 'already_logged_on' and failure.name:
                    record = self.store.get(failure.name)
                    if record is not None:
                        self._online[record.key] = record
        name = attempt.name if attempt is not None else (failure.name or '')
        self.logger.warning('[FPM] Carpet rejected a request for %s: %s', name or '?', content)
        if attempt is not None:
            self._notify_attempt(attempt, 'error.failure.' + failure.key, name)
        elif source is not None:
            self._reply(source, 'error.failure.' + failure.key, name)

    def on_server_startup(self) -> None:
        self.start_auto_spawn()

    def on_server_stop(self) -> None:
        with self._lock:
            self._online.clear()
            for attempt in list(self._pending.values()):
                self._cancel_timer(attempt)
            self._pending.clear()
            self._cancel_action_timers()
            self._recent_control.clear()
        self.logger.info('[FPM] Server stopped, fake player state cleared')

    def on_mcdr_stop(self) -> None:
        self.close()

    # ---------------------------------------------------------------- groups
    def group_records(self) -> List[GroupRecord]:
        return self.groups.all()

    def group(self, name: str) -> Optional[GroupRecord]:
        return self.groups.get(name)

    def group_create(self, source: CommandSource, name: str) -> bool:
        name = (name or '').strip()
        if not self.config.is_valid_group_name(name):
            self._reply(source, 'error.group_invalid_name', name, self.config.group_name_pattern.pattern)
            return False
        with self._lock:
            if self.groups.get(name) is not None:
                self._reply(source, 'error.group_exists', name)
                return False
            if len(self.groups) >= self.config.max_groups:
                self._reply(source, 'error.group_limit', self.config.max_groups)
                return False
            self.groups.add(GroupRecord(name=name))
        self.logger.info('[FPM] Created group %s', name)
        self._reply(source, 'reply.group.created', name)
        return True

    def group_delete(self, source: CommandSource, name: str, force: bool = False) -> bool:
        with self._lock:
            group = self.groups.get(name)
            if group is None:
                self._reply(source, 'error.group_not_found', name)
                return False
            online = [member.name for member in group.members if member.key in self._online]
            if online and not force:
                self._reply(source, 'error.group_has_online', group.name, ', '.join(online))
                return False
            self.groups.remove(group.name)
        self.logger.info('[FPM] Deleted group %s', group.name)
        self._reply(source, 'reply.group.deleted', group.name)
        return True

    def group_add_member(
        self,
        source: CommandSource,
        group_name: str,
        name: str,
        dimension: Optional[str] = None,
        gamemode: Optional[str] = None,
        position: Optional[Position] = None,
        facing: Optional[Facing] = None,
    ) -> bool:
        name = (name or '').strip()
        if not self.config.is_valid_name(name):
            self._reply(source, 'error.invalid_name', name, self.config.name_pattern.pattern)
            return False
        gamemode = (gamemode or '').strip().lower() or None
        if gamemode is not None and gamemode not in VALID_GAMEMODES:
            self._reply(source, 'error.invalid_gamemode', gamemode)
            return False
        if dimension is not None:
            dimension = self.config.normalize_dimension(dimension)
            if not _DIMENSION_RE.fullmatch(dimension):
                self._reply(source, 'error.invalid_dimension', dimension)
                return False
        with self._lock:
            group = self.groups.get(group_name)
            if group is None:
                self._reply(source, 'error.group_not_found', group_name)
                return False
            member = group.member(name)
            created = member is None
            if created:
                if len(group.members) >= self.config.max_group_members:
                    self._reply(source, 'error.group_member_limit', group.name, self.config.max_group_members)
                    return False
                member = GroupMember(
                    name=name,
                    dimension=dimension or self.config.default_dimension,
                    gamemode=gamemode or self.config.default_gamemode,
                )
                group.members.append(member)
            else:
                if dimension is not None:
                    member.dimension = dimension
                if gamemode is not None:
                    member.gamemode = gamemode
            if position is not None:
                member.position = tuple(position)  # type: ignore[assignment]
            if facing is not None:
                if member.position is None:
                    self._reply(source, 'error.facing_requires_position', member.name)
                    if created:
                        group.members.remove(member)
                    return False
                member.facing = tuple(facing)  # type: ignore[assignment]
            if member.dimension != 'overworld' and member.position is None:
                self._reply(source, 'error.dimension_requires_position', member.name, member.dimension)
                if created:
                    group.members.remove(member)
                return False
            self.groups.save()
        self.logger.info('[FPM] Group %s: %s member %s', group.name, 'added' if created else 'updated', member.name)
        self._reply(
            source,
            'reply.group.member_added' if created else 'reply.group.member_updated',
            group.name,
            member.name,
        )
        return True

    def group_remove_member(self, source: CommandSource, group_name: str, name: str) -> bool:
        with self._lock:
            group = self.groups.get(group_name)
            if group is None:
                self._reply(source, 'error.group_not_found', group_name)
                return False
            member = group.member(name)
            if member is None:
                self._reply(source, 'error.group_member_not_found', group_name, name)
                return False
            group.members.remove(member)
            self.groups.save()
        self.logger.info('[FPM] Group %s: removed member %s', group.name, member.name)
        self._reply(source, 'reply.group.member_removed', group.name, member.name)
        return True

    def group_start(self, source: CommandSource, group_name: str) -> bool:
        if not self.server.is_server_running():
            self._reply(source, 'error.server_not_running')
            return False
        with self._lock:
            group = self.groups.get(group_name)
            if group is None:
                self._reply(source, 'error.group_not_found', group_name)
                return False
            if not group.members:
                self._reply(source, 'error.group_empty', group.name)
                return False
            missing = [member for member in group.members if self.store.get(member.name) is None]
            if len(self.store) + len(missing) > self.config.max_fake_players:
                self._reply(source, 'error.limit_reached', self.config.max_fake_players)
                return False
            for member in group.members:
                record = self.store.get(member.name)
                if record is None:
                    record = member.to_record()
                    self.store.add(record)
                else:
                    record.dimension = member.dimension
                    record.gamemode = member.gamemode
                    record.position = member.position
                    record.facing = member.facing
                    self.store.save()
            members = list(group.members)
        spawned = 0
        for member in members:
            if self.spawn(source, member.name, notify=False, silent=True):
                spawned += 1
        self.logger.info('[FPM] Group %s: requested %d/%d fake player(s)', group.name, spawned, len(members))
        self._reply(source, 'reply.group.start', group.name, spawned, len(members))
        return True

    def group_stop(self, source: CommandSource, group_name: str) -> int:
        if not self.server.is_server_running():
            self._reply(source, 'error.server_not_running')
            return 0
        with self._lock:
            group = self.groups.get(group_name)
            if group is None:
                self._reply(source, 'error.group_not_found', group_name)
                return 0
            targets = [member for member in group.members if member.key in self._online]
            for member in targets:
                record = self.store.get(member.name)
                if record is None:
                    self._online.pop(member.key, None)
                    continue
                attempt = self._pending.pop(record.key, None)
                if attempt is not None:
                    self._cancel_timer(attempt)
                try:
                    self.server.execute(carpet.build_kill(record.name))
                except Exception:
                    self.logger.exception('[FPM] Cannot stop group member %s', record.name)
                self.store.remove(record.name)
                self._online.pop(record.key, None)
        self.logger.info('[FPM] Group %s: stopped %d fake player(s)', group.name, len(targets))
        self._reply(
            source,
            'reply.group.stop' if targets else 'reply.group.stop.none',
            group.name,
            len(targets),
        )
        return len(targets)

    def group_add_action(
        self,
        source: CommandSource,
        group_name: str,
        action: str,
        mode: Optional[str] = None,
        interval: Optional[int] = None,
        delay: Optional[float] = None,
    ) -> bool:
        action = (action or '').strip()
        if action not in _GROUP_ACTIONS:
            self._reply(source, 'error.unknown_action', action)
            return False
        mode = (mode or 'once').strip().lower()
        if mode not in ('once', 'continuous'):
            self._reply(source, 'error.invalid_mode', mode)
            return False
        if action not in ('use', 'attack'):
            mode = 'once'
        interval = 20 if interval is None else int(interval)
        if mode == 'continuous' and not 1 <= interval <= 200:
            self._reply(source, 'error.invalid_interval', interval)
            return False
        if delay is None:
            delay = self.config.group_action_default_delay
        try:
            delay = float(delay)
        except (TypeError, ValueError):
            self._reply(source, 'error.invalid_delay', delay)
            return False
        if delay < 0:
            self._reply(source, 'error.invalid_delay', delay)
            return False
        delay = min(delay, self.config.group_action_max_delay)
        with self._lock:
            group = self.groups.get(group_name)
            if group is None:
                self._reply(source, 'error.group_not_found', group_name)
                return False
            if len(group.actions) >= self.config.max_group_actions:
                self._reply(source, 'error.group_action_limit', group.name, self.config.max_group_actions)
                return False
            group.actions.append(
                GroupAction(action=action, mode=mode, interval=interval, delay_seconds=delay)
            )
            self.groups.save()
            index = len(group.actions)
        self.logger.info('[FPM] Group %s: added action #%d %s', group.name, index, action)
        self._reply(source, 'reply.group.action_added', group.name, index, action, mode, interval, delay)
        return True

    def group_remove_action(self, source: CommandSource, group_name: str, index: int) -> bool:
        with self._lock:
            group = self.groups.get(group_name)
            if group is None:
                self._reply(source, 'error.group_not_found', group_name)
                return False
            if not 1 <= index <= len(group.actions):
                self._reply(source, 'error.group_action_index', index, len(group.actions))
                return False
            removed = group.actions.pop(index - 1)
            self.groups.save()
        self.logger.info('[FPM] Group %s: removed action #%d %s', group.name, index, removed.action)
        self._reply(source, 'reply.group.action_removed', group.name, index, removed.action)
        return True

    def group_clear_actions(self, source: CommandSource, group_name: str) -> bool:
        with self._lock:
            group = self.groups.get(group_name)
            if group is None:
                self._reply(source, 'error.group_not_found', group_name)
                return False
            count = len(group.actions)
            group.actions.clear()
            self.groups.save()
        self.logger.info('[FPM] Group %s: cleared %d action(s)', group.name, count)
        self._reply(source, 'reply.group.actions_cleared', group.name, count)
        return True

    # ----------------------------------------------------------------- spawn
    def spawn(
        self,
        source: CommandSource,
        name: str,
        dimension: Optional[str] = None,
        gamemode: Optional[str] = None,
        position: Optional[Position] = None,
        facing: Optional[Facing] = None,
        notify: bool = True,
        silent: bool = False,
        attempt_kind: str = 'spawn',
    ) -> bool:
        name = (name or '').strip()
        if not self.server.is_server_running():
            self._reply(source, 'error.server_not_running')
            return False
        if not self.config.is_valid_name(name):
            self._reply(source, 'error.invalid_name', name, self.config.name_pattern.pattern)
            return False

        gamemode = (gamemode or '').strip().lower() or None
        if gamemode is not None and gamemode not in VALID_GAMEMODES:
            self._reply(source, 'error.invalid_gamemode', gamemode)
            return False
        if dimension is not None:
            dimension = self.config.normalize_dimension(dimension)
            if not _DIMENSION_RE.fullmatch(dimension):
                self._reply(source, 'error.invalid_dimension', dimension)
                return False

        with self._lock:
            if name.lower() in self._online:
                self._reply(source, 'error.already_online', name)
                return False
            record = self.store.get(name)
            created = record is None
            if created:
                if len(self.store) >= self.config.max_fake_players:
                    self._reply(source, 'error.limit_reached', self.config.max_fake_players)
                    return False
                record = FakePlayerRecord(
                    name=name,
                    dimension=dimension or self.config.default_dimension,
                    gamemode=gamemode or self.config.default_gamemode,
                    auto_respawn=self.config.default_auto_respawn,
                )
            else:
                if dimension is not None:
                    record.dimension = dimension
                if gamemode is not None:
                    record.gamemode = gamemode
            if position is not None:
                record.position = tuple(position)  # type: ignore[assignment]
            if facing is not None:
                if record.position is None:
                    self._reply(source, 'error.facing_requires_position', record.name)
                    if created:
                        self.store.remove(record.name)
                    return False
                record.facing = tuple(facing)  # type: ignore[assignment]
            if record.dimension and record.dimension != 'overworld' and record.position is None:
                self._reply(source, 'error.dimension_requires_position', record.name, record.dimension)
                if created:
                    self.store.remove(record.name)
                return False

            command = carpet.build_spawn(record)
            if created:
                self.store.add(record)
            else:
                self.store.save()
            attempt = self._begin_attempt(record.key, record.name, attempt_kind, source, created, silent)
            try:
                self.server.execute(command)
            except Exception as error:  # pragma: no cover - defensive
                self._drop_attempt(attempt)
                if created:
                    self.store.remove(record.name)
                self._reply(source, 'error.internal', str(error))
                return False

        self.logger.info('[FPM] Spawning %s: /%s', record.name, command)
        if notify:
            self._reply(source, 'reply.spawn.requested', record.name, command)
        return True

    # ------------------------------------------------------------------ kill
    def kill(self, source: CommandSource, name: str) -> bool:
        if not self.server.is_server_running():
            self._reply(source, 'error.server_not_running')
            return False
        with self._lock:
            record = self.store.get(name)
            if record is None:
                self._reply(source, 'error.not_managed', name)
                return False
            if record.key not in self._online:
                self._reply(source, 'error.not_online', name)
                return False
            attempt = self._begin_attempt(record.key, record.name, 'kill', source, False, False)
            try:
                self.server.execute(carpet.build_kill(record.name))
            except Exception as error:  # pragma: no cover - defensive
                self._drop_attempt(attempt)
                self._reply(source, 'error.internal', str(error))
                return False
        self.logger.info('[FPM] Killing %s', record.name)
        self._reply(source, 'reply.kill.requested', record.name)
        return True

    def kill_all(self, source: CommandSource) -> int:
        if not self.server.is_server_running():
            self._reply(source, 'error.server_not_running')
            return 0
        with self._lock:
            targets = list(self._online.values())
            for record in targets:
                attempt = self._pending.pop(record.key, None)
                if attempt is not None:
                    self._cancel_timer(attempt)
                self.server.execute(carpet.build_kill(record.name))
                self.store.remove(record.name)
                self._online.pop(record.key, None)
        self.logger.info('[FPM] Killing %d fake player(s)', len(targets))
        self._reply(source, 'reply.kill.all', len(targets))
        return len(targets)

    # --------------------------------------------------------------- respawn
    def respawn(self, source: CommandSource, name: str) -> bool:
        if not self.server.is_server_running():
            self._reply(source, 'error.server_not_running')
            return False
        with self._lock:
            record = self.store.get(name)
            if record is None:
                self._reply(source, 'error.not_managed', name)
                return False
            if record.key not in self._online:
                return self.spawn(source, record.name)
            attempt = self._begin_attempt(record.key, record.name, 'respawn', source, False, False)
            try:
                self.server.execute(carpet.build_kill(record.name))
            except Exception as error:  # pragma: no cover - defensive
                self._drop_attempt(attempt)
                self._reply(source, 'error.internal', str(error))
                return False
        self.logger.info('[FPM] Respawning %s', record.name)
        self._reply(source, 'reply.respawn.requested', record.name)
        return True

    def respawn_all(self, source: CommandSource) -> int:
        if not self.server.is_server_running():
            self._reply(source, 'error.server_not_running')
            return 0
        with self._lock:
            records = self.store.all()
            for record in records:
                if record.key in self._online:
                    self._begin_attempt(record.key, record.name, 'respawn', source, False, True)
                    try:
                        self.server.execute(carpet.build_kill(record.name))
                    except Exception:
                        self.logger.exception('[FPM] Cannot respawn %s', record.name)
                else:
                    self.spawn(source, record.name, notify=False, silent=True)
        self.logger.info('[FPM] Respawning %d fake player(s)', len(records))
        self._reply(source, 'reply.respawn.all', len(records))
        return len(records)

    def _spawn_after_kill(
        self,
        record: FakePlayerRecord,
        source: Optional[CommandSource] = None,
        silent: bool = False,
    ) -> None:
        """Second half of a ``respawn`` request (the fake player just left)."""
        owner = source or self.server.get_plugin_command_source()
        self.spawn(owner, record.name, notify=False, silent=silent, attempt_kind='respawn')

    def _schedule_respawn(self, record: FakePlayerRecord, delay: float) -> None:
        if delay <= 0:
            self._spawn_after_kill(record, silent=True)
            return
        timer = threading.Timer(delay, self._spawn_after_kill, args=(record,), kwargs={'silent': True})
        timer.daemon = True
        timer.start()

    # ---------------------------------------------------------------- remove
    def remove(self, source: CommandSource, name: str) -> bool:
        with self._lock:
            record = self.store.get(name)
            if record is None:
                self._reply(source, 'error.not_managed', name)
                return False
            if record.key in self._online:
                self._reply(source, 'error.online_remove', name)
                return False
            self.store.remove(record.name)
        self.logger.info('[FPM] Removed %s from the managed list', record.name)
        self._reply(source, 'reply.remove.done', record.name)
        return True

    # --------------------------------------------------------------- control
    def action(self, source: CommandSource, name: str, action: str) -> bool:
        try:
            command = carpet.build_action(name, action)
        except ValueError:
            self._reply(source, 'error.unknown_action', action)
            return False
        return self._send_control(source, name, command)

    def use_attack(
        self,
        source: CommandSource,
        name: str,
        action: str,
        mode: Optional[str] = None,
        interval: Optional[int] = None,
    ) -> bool:
        if mode is not None and mode not in ('once', 'continuous'):
            self._reply(source, 'error.invalid_mode', mode)
            return False
        if interval is not None and mode != 'continuous':
            self._reply(source, 'error.interval_requires_continuous')
            return False
        if interval is not None and not 1 <= interval <= 200:
            self._reply(source, 'error.invalid_interval', interval)
            return False
        try:
            command = carpet.build_use_attack(name, action, mode, interval)
        except ValueError:
            self._reply(source, 'error.unknown_action', action)
            return False
        return self._send_control(source, name, command)

    def move(self, source: CommandSource, name: str, direction: str) -> bool:
        try:
            command = carpet.build_move(name, direction)
        except ValueError:
            self._reply(source, 'error.invalid_direction', direction)
            return False
        return self._send_control(source, name, command)

    def look(
        self,
        source: CommandSource,
        name: str,
        direction: Optional[str] = None,
        yaw: Optional[float] = None,
        pitch: Optional[float] = None,
    ) -> bool:
        if direction is None and (yaw is None or pitch is None):
            self._reply(source, 'error.look_arguments')
            return False
        try:
            command = carpet.build_look(name, direction, yaw, pitch)
        except ValueError as error:
            self._reply(source, 'error.invalid_direction', str(error))
            return False
        return self._send_control(source, name, command)

    def turn(self, source: CommandSource, name: str, yaw: float) -> bool:
        return self._send_control(source, name, carpet.build_turn(name, yaw))

    def goto(self, source: CommandSource, name: str, position: Position) -> bool:
        with self._lock:
            record = self.store.get(name)
            if record is None:
                self._reply(source, 'error.not_managed', name)
                return False
            record.position = tuple(position)  # type: ignore[assignment]
            self.store.save()
        return self._send_control(source, name, carpet.build_goto(name, position))

    def face(self, source: CommandSource, name: str, facing: Facing) -> bool:
        with self._lock:
            record = self.store.get(name)
            if record is None:
                self._reply(source, 'error.not_managed', name)
                return False
            record.facing = tuple(facing)  # type: ignore[assignment]
            self.store.save()
        return self._send_control(source, name, carpet.build_face(name, facing))

    def set_dimension(self, source: CommandSource, name: str, dimension: str) -> bool:
        if not self.server.is_server_running():
            self._reply(source, 'error.server_not_running')
            return False
        dimension = self.config.normalize_dimension(dimension)
        if not _DIMENSION_RE.fullmatch(dimension):
            self._reply(source, 'error.invalid_dimension', dimension)
            return False
        with self._lock:
            record = self.store.get(name)
            if record is None:
                self._reply(source, 'error.not_managed', name)
                return False
            if dimension != 'overworld' and record.position is None:
                self._reply(source, 'error.dimension_requires_position', record.name, dimension)
                return False
            record.dimension = dimension
            self.store.save()
            online = record.key in self._online
            if online:
                attempt = self._begin_attempt(record.key, record.name, 'respawn', source, False, False)
                try:
                    self.server.execute(carpet.build_kill(record.name))
                except Exception as error:  # pragma: no cover - defensive
                    self._drop_attempt(attempt)
                    self._reply(source, 'error.internal', str(error))
                    return False
        if not online:
            self._reply(source, 'reply.settings.saved', record.name, 'dimension=' + dimension)
            return True
        self.logger.info('[FPM] Restarting %s in %s', record.name, dimension)
        self._reply(source, 'reply.restart.requested', record.name)
        return True

    def set_gamemode(self, source: CommandSource, name: str, gamemode: str) -> bool:
        if not self.server.is_server_running():
            self._reply(source, 'error.server_not_running')
            return False
        gamemode = (gamemode or '').strip().lower()
        if gamemode not in VALID_GAMEMODES:
            self._reply(source, 'error.invalid_gamemode', gamemode)
            return False
        with self._lock:
            record = self.store.get(name)
            if record is None:
                self._reply(source, 'error.not_managed', name)
                return False
            record.gamemode = gamemode
            self.store.save()
            online = record.key in self._online
            if online:
                attempt = self._begin_attempt(record.key, record.name, 'respawn', source, False, False)
                try:
                    self.server.execute(carpet.build_kill(record.name))
                except Exception as error:  # pragma: no cover - defensive
                    self._drop_attempt(attempt)
                    self._reply(source, 'error.internal', str(error))
                    return False
        if not online:
            self._reply(source, 'reply.settings.saved', record.name, 'gamemode=' + gamemode)
            return True
        self.logger.info('[FPM] Restarting %s as %s', record.name, gamemode)
        self._reply(source, 'reply.restart.requested', record.name)
        return True

    def hotbar(self, source: CommandSource, name: str, slot: int) -> bool:
        if not 0 <= slot <= 8:
            self._reply(source, 'error.invalid_slot', slot)
            return False
        return self._send_control(source, name, carpet.build_hotbar(name, slot))

    def shadow(self, source: CommandSource, name: str, target: str) -> bool:
        if name.lower() == target.lower():
            self._reply(source, 'error.shadow_self')
            return False
        if not self.config.is_valid_name(target):
            self._reply(source, 'error.invalid_name', target, self.config.name_pattern.pattern)
            return False
        return self._send_control(source, name, carpet.build_shadow(name, target))

    def set_note(self, source: CommandSource, name: str, note: str) -> bool:
        note = (note or '').strip()[:64]
        with self._lock:
            record = self.store.get(name)
            if record is None:
                self._reply(source, 'error.not_managed', name)
                return False
            record.note = note
            self.store.save()
        self._reply(source, 'reply.note.saved', record.name, note or '-')
        return True

    # ------------------------------------------------------------ display names
    MAX_DISPLAY_NAME_LENGTH = 32

    def _normalize_display_name(self, source: CommandSource, value: str) -> Optional[str]:
        text = (value or '').strip()
        if len(text) > self.MAX_DISPLAY_NAME_LENGTH:
            self._reply(source, 'error.display_too_long', self.MAX_DISPLAY_NAME_LENGTH)
            return None
        if any(ord(char) < 32 or ord(char) == 127 for char in text):
            self._reply(source, 'error.display_invalid')
            return None
        return text

    def set_display_name(self, source: CommandSource, name: str, display_name: str) -> bool:
        text = self._normalize_display_name(source, display_name)
        if text is None:
            return False
        with self._lock:
            record = self.store.get(name)
            if record is None:
                self._reply(source, 'error.not_managed', name)
                return False
            record.display_name = text
            for group in self.groups.all():
                member = group.member(record.name)
                if member is not None:
                    member.display_name = text
            self.groups.save()
            self.store.save()
        self._reply(
            source,
            'reply.display.saved' if text else 'reply.display.cleared',
            record.name,
            text or '-',
        )
        return True

    def set_group_display_name(self, source: CommandSource, group_name: str, display_name: str) -> bool:
        text = self._normalize_display_name(source, display_name)
        if text is None:
            return False
        with self._lock:
            group = self.groups.get(group_name)
            if group is None:
                self._reply(source, 'error.group_not_found', group_name)
                return False
            group.display_name = text
            self.groups.save()
        self._reply(
            source,
            'reply.display.group_saved' if text else 'reply.display.group_cleared',
            group.name,
            text or '-',
        )
        return True

    def set_member_display_name(
        self,
        source: CommandSource,
        group_name: str,
        name: str,
        display_name: str,
    ) -> bool:
        text = self._normalize_display_name(source, display_name)
        if text is None:
            return False
        with self._lock:
            group = self.groups.get(group_name)
            if group is None:
                self._reply(source, 'error.group_not_found', group_name)
                return False
            member = group.member(name)
            if member is None:
                self._reply(source, 'error.group_member_not_found', group_name, name)
                return False
            member.display_name = text
            record = self.store.get(member.name)
            if record is not None:
                record.display_name = text
                self.store.save()
            self.groups.save()
        self._reply(
            source,
            'reply.display.member_saved' if text else 'reply.display.member_cleared',
            group.name,
            member.name,
            text or '-',
        )
        return True

    def set_auto_respawn(self, source: CommandSource, name: str, enabled: bool) -> bool:
        with self._lock:
            record = self.store.get(name)
            if record is None:
                self._reply(source, 'error.not_managed', name)
                return False
            record.auto_respawn = enabled
            self.store.save()
        self._reply(source, 'reply.auto.on' if enabled else 'reply.auto.off', record.name)
        return True

    # ---------------------------------------------------------------- helpers
    def start_auto_spawn(self) -> None:
        if not self.config.auto_spawn_on_server_startup:
            return
        with self._lock:
            records = [record for record in self.store.all() if record.auto_respawn]
        if not records:
            return
        thread = threading.Thread(
            target=self._auto_spawn_worker,
            args=(records,),
            name='FPM-auto-spawn',
            daemon=True,
        )
        thread.start()

    def _auto_spawn_worker(self, records: Iterable[FakePlayerRecord]) -> None:
        delay = self.config.auto_spawn_delay
        if delay > 0:
            time.sleep(delay)
        if not self.server.is_server_running():
            return
        source = self.server.get_plugin_command_source()
        spawned = 0
        for record in records:
            if not self.server.is_server_running():
                break
            with self._lock:
                known = self.store.get(record.name)
                if known is None or known.key in self._online:
                    continue
            if self.spawn(source, record.name, notify=False):
                spawned += 1
            time.sleep(0.2)
        if spawned:
            self.logger.info('[FPM] Auto-spawned %d fake player(s) after server startup', spawned)

    # ---------------------------------------------------------- group actions
    def _trigger_group_actions(self, player_name: str) -> None:
        """Schedule the join actions of every group that contains *player_name*."""
        with self._lock:
            if self._closed:
                return
            scheduled = []
            for group in self.groups.all():
                if group.member(player_name) is None:
                    continue
                for action in group.actions:
                    scheduled.append((group.name, action))
        for group_name, action in scheduled:
            timer = threading.Timer(
                max(0.0, float(action.delay_seconds)),
                self._run_group_action,
                args=(player_name, group_name, action),
            )
            timer.daemon = True
            with self._lock:
                if self._closed:
                    return
                self._action_timers = [item for item in self._action_timers if item.is_alive()]
                self._action_timers.append(timer)
            timer.start()

    def _run_group_action(self, player_name: str, group_name: str, action: GroupAction) -> None:
        with self._lock:
            if self._closed or player_name.lower() not in self._online:
                return
        try:
            if action.action in ('use', 'attack'):
                command = carpet.build_use_attack(
                    player_name,
                    action.action,
                    action.mode,
                    action.interval if action.mode == 'continuous' else None,
                )
            else:
                command = carpet.build_action(player_name, action.action)
        except ValueError:
            self.logger.warning('[FPM] Group %s: unsupported action %r', group_name, action.action)
            return
        try:
            self.server.execute(command)
        except Exception:  # pragma: no cover - defensive
            self.logger.exception('[FPM] Group %s: cannot run action for %s', group_name, player_name)
            return
        self.logger.info(
            '[FPM] Group %s: action %s executed for %s: /%s',
            group_name,
            action.action,
            player_name,
            command,
        )

    def _cancel_action_timers(self) -> None:
        for timer in self._action_timers:
            try:
                timer.cancel()
            except Exception:  # pragma: no cover - defensive
                pass
        self._action_timers.clear()

    def _send_control(self, source: CommandSource, name: str, command: str) -> bool:
        if not self.server.is_server_running():
            self._reply(source, 'error.server_not_running')
            return False
        with self._lock:
            record = self.store.get(name)
            if record is None:
                self._reply(source, 'error.not_managed', name)
                return False
            if record.key not in self._online:
                self._reply(source, 'error.not_online', name)
                return False
            try:
                self.server.execute(command)
            except Exception as error:  # pragma: no cover - defensive
                self._reply(source, 'error.internal', str(error))
                return False
            self._recent_control[record.key] = (source, time.time())
        if self.config.reply_control_commands:
            self._reply(source, 'reply.control.sent', record.name, command)
        return True

    def _pop_recent_control(self, name: Optional[str]) -> Optional[CommandSource]:
        now = time.time()
        window = self.config.control_error_window
        if name:
            entry = self._recent_control.pop(name.lower(), None)
            if entry is not None and now - entry[1] <= window:
                return entry[0]
            return None
        alive = [(key, entry) for key, entry in self._recent_control.items() if now - entry[1] <= window]
        if len(alive) == 1:
            key, entry = alive[0]
            self._recent_control.pop(key, None)
            return entry[0]
        return None

    def _begin_attempt(
        self,
        key: str,
        name: str,
        kind: str,
        source: CommandSource,
        is_new: bool,
        silent: bool,
    ) -> _PendingAttempt:
        previous = self._pending.pop(key, None)
        if previous is not None:
            self._cancel_timer(previous)
        attempt = _PendingAttempt(
            key=key,
            name=name,
            kind=kind,
            source=source,
            is_new=is_new,
            token=next(self._tokens),
            silent=silent,
        )
        timeout = self.config.spawn_timeout if kind in ('spawn', 'respawn') else self.config.control_timeout
        timer = threading.Timer(timeout, self._attempt_timeout, args=(key, attempt.token))
        timer.daemon = True
        attempt.timer = timer
        self._pending[key] = attempt
        timer.start()
        return attempt

    def _cancel_timer(self, attempt: _PendingAttempt) -> None:
        if attempt.timer is not None:
            try:
                attempt.timer.cancel()
            except Exception:  # pragma: no cover - defensive
                pass
            attempt.timer = None

    def _drop_attempt(self, attempt: _PendingAttempt) -> None:
        with self._lock:
            if self._pending.get(attempt.key) is attempt:
                self._pending.pop(attempt.key, None)
            self._cancel_timer(attempt)

    def _attempt_timeout(self, key: str, token: int) -> None:
        with self._lock:
            attempt = self._pending.get(key)
            if attempt is None or attempt.token != token:
                return
            self._pending.pop(key, None)
            online = key in self._online
        timeout = self.config.spawn_timeout if attempt.kind in ('spawn', 'respawn') else self.config.control_timeout
        if attempt.kind in ('spawn', 'respawn') and online:
            self._notify_attempt(attempt, _SUCCESS_KEYS[attempt.kind], attempt.name)
            return
        if attempt.kind == 'kill' and not online:
            record = self.store.remove(attempt.name)
            if record is not None:
                self._notify_attempt(attempt, 'reply.kill.success', attempt.name)
            return
        self.logger.warning('[FPM] No confirmation for %s of %s after %.1fs', attempt.kind, attempt.name, timeout)
        self._notify_attempt(attempt, _TIMEOUT_KEYS[attempt.kind], attempt.name, round(timeout, 1))

    def _notify_attempt(self, attempt: _PendingAttempt, key: str, *args) -> None:
        if attempt.silent:
            return
        self._reply(attempt.source, key, *args)

    def _reply(self, source: Optional[CommandSource], key: str, *args) -> None:
        if source is None:
            return
        try:
            source.reply(self.server.rtr('fake_player_manager.' + key, *args))
        except Exception:  # pragma: no cover - defensive
            self.logger.exception('[FPM] Failed to send message %s', key)
