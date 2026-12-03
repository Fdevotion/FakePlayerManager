"""Configuration model of the Fake Player Manager plugin.

The configuration file lives in ``config/fake_player_manager/config.json``.
Every key is optional; missing keys are filled from :data:`DEFAULT_CONFIG`.
Hand-edited values are validated here so a typo cannot crash the plugin.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Optional, Pattern

from mcdreforged.api.all import PluginServerInterface

CONFIG_FILE = 'config.json'

VALID_GAMEMODES = ('survival', 'creative', 'adventure', 'spectator')
VALID_DIMENSIONS = ('overworld', 'the_nether', 'the_end')

DEFAULT_CONFIG: Dict[str, Any] = {
    'permission_levels': {
        'list': 0,
        'spawn': 2,
        'control': 2,
        'remove': 2,
        'reload': 3,
        'group': 2,
        'group_delete': 3,
    },
    'limits': {
        'max_fake_players': 20,
        # Carpet accepts any valid player name; Minecraft names are 1-16 chars.
        'name_pattern': '^[A-Za-z0-9_]{1,16}$',
        'max_groups': 20,
        'max_group_members': 16,
        'max_group_actions': 8,
        'group_name_pattern': '^[A-Za-z0-9_-]{1,24}$',
    },
    'defaults': {
        'dimension': 'overworld',
        'gamemode': 'survival',
        'auto_respawn': True,
    },
    'timeouts': {
        'spawn_seconds': 8.0,
        'control_seconds': 5.0,
    },
    'behavior': {
        'auto_spawn_on_server_startup': True,
        'auto_spawn_delay_seconds': 3.0,
        'respawn_after_unexpected_leave': False,
        'reply_control_commands': True,
        'control_error_window_seconds': 10.0,
        'group_spawn_interval_seconds': 0.25,
        'group_action_default_delay_seconds': 1.0,
        'group_action_max_delay_seconds': 60.0,
    },
}

_DEFAULT_NAME_PATTERN = re.compile(DEFAULT_CONFIG['limits']['name_pattern'])


def _level(value: Any, fallback: int) -> int:
    try:
        level = int(value)
    except (TypeError, ValueError):
        return fallback
    return min(max(level, 0), 4)


def _positive_float(value: Any, fallback: float) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return fallback
    return result if result > 0 else fallback


def _positive_int(value: Any, fallback: int) -> int:
    try:
        result = int(value)
    except (TypeError, ValueError):
        return fallback
    return result if result > 0 else fallback


class Config:
    """Validated view over the raw configuration dict."""

    def __init__(self, raw: Optional[Dict[str, Any]] = None):
        raw = raw or {}
        self.raw = raw

        levels = raw.get('permission_levels') or {}
        defaults = DEFAULT_CONFIG['permission_levels']
        self.permission_levels: Dict[str, int] = {
            key: _level(levels.get(key, defaults[key]), defaults[key]) for key in defaults
        }

        limits = raw.get('limits') or {}
        limit_defaults = DEFAULT_CONFIG['limits']
        self.max_fake_players = min(_positive_int(limits.get('max_fake_players'), limit_defaults['max_fake_players']), 200)
        pattern_value = limits.get('name_pattern', limit_defaults['name_pattern'])
        try:
            self.name_pattern: Pattern[str] = re.compile(str(pattern_value))
        except re.error:
            self.name_pattern = _DEFAULT_NAME_PATTERN
        self.max_groups = min(_positive_int(limits.get('max_groups'), limit_defaults['max_groups']), 100)
        self.max_group_members = min(
            _positive_int(limits.get('max_group_members'), limit_defaults['max_group_members']), 64
        )
        self.max_group_actions = min(
            _positive_int(limits.get('max_group_actions'), limit_defaults['max_group_actions']), 32
        )
        group_pattern_value = limits.get('group_name_pattern', limit_defaults['group_name_pattern'])
        try:
            self.group_name_pattern: Pattern[str] = re.compile(str(group_pattern_value))
        except re.error:
            self.group_name_pattern = re.compile(limit_defaults['group_name_pattern'])

        player_defaults = raw.get('defaults') or {}
        player_default_values = DEFAULT_CONFIG['defaults']
        dimension = str(player_defaults.get('dimension', player_default_values['dimension'])).strip()
        self.default_dimension = dimension or player_default_values['dimension']
        gamemode = str(player_defaults.get('gamemode', player_default_values['gamemode'])).strip().lower()
        self.default_gamemode = gamemode if gamemode in VALID_GAMEMODES else player_default_values['gamemode']
        self.default_auto_respawn = bool(player_defaults.get('auto_respawn', player_default_values['auto_respawn']))

        timeouts = raw.get('timeouts') or {}
        timeout_defaults = DEFAULT_CONFIG['timeouts']
        self.spawn_timeout = _positive_float(timeouts.get('spawn_seconds'), timeout_defaults['spawn_seconds'])
        self.control_timeout = _positive_float(timeouts.get('control_seconds'), timeout_defaults['control_seconds'])

        behavior = raw.get('behavior') or {}
        behavior_defaults = DEFAULT_CONFIG['behavior']
        self.auto_spawn_on_server_startup = bool(
            behavior.get('auto_spawn_on_server_startup', behavior_defaults['auto_spawn_on_server_startup'])
        )
        self.auto_spawn_delay = _positive_float(
            behavior.get('auto_spawn_delay_seconds'), behavior_defaults['auto_spawn_delay_seconds']
        )
        self.respawn_after_unexpected_leave = bool(
            behavior.get('respawn_after_unexpected_leave', behavior_defaults['respawn_after_unexpected_leave'])
        )
        self.reply_control_commands = bool(
            behavior.get('reply_control_commands', behavior_defaults['reply_control_commands'])
        )
        self.control_error_window = _positive_float(
            behavior.get('control_error_window_seconds'), behavior_defaults['control_error_window_seconds']
        )
        self.group_spawn_interval = _positive_float(
            behavior.get('group_spawn_interval_seconds'), behavior_defaults['group_spawn_interval_seconds']
        )
        self.group_action_default_delay = _positive_float(
            behavior.get('group_action_default_delay_seconds'),
            behavior_defaults['group_action_default_delay_seconds'],
        )
        self.group_action_max_delay = max(
            self.group_action_default_delay,
            _positive_float(
                behavior.get('group_action_max_delay_seconds'),
                behavior_defaults['group_action_max_delay_seconds'],
            ),
        )

    def permission(self, action: str) -> int:
        return self.permission_levels.get(action, DEFAULT_CONFIG['permission_levels'].get(action, 2))

    def normalize_dimension(self, value: str) -> str:
        value = value.strip().lower()
        if value.startswith('minecraft:'):
            value = value[len('minecraft:'):]
        aliases = {'nether': 'the_nether', 'end': 'the_end'}
        return aliases.get(value, value)

    def is_valid_name(self, name: str) -> bool:
        return bool(name) and self.name_pattern.fullmatch(name) is not None

    def is_valid_group_name(self, name: str) -> bool:
        return bool(name) and self.group_name_pattern.fullmatch(name) is not None


def load_config(server: PluginServerInterface) -> Config:
    """Load, back-fill and persist the configuration file."""
    raw = server.load_config_simple(
        CONFIG_FILE,
        default_config=DEFAULT_CONFIG,
        echo_in_console=False,
    )
    if not isinstance(raw, dict):  # defensive: a corrupted file should never break the plugin
        raw = dict(DEFAULT_CONFIG)
    config = Config(raw)
    # Persist the completed config so the user can discover every option.
    merged = _merge_defaults(DEFAULT_CONFIG, raw)
    try:
        server.save_config_simple(merged, CONFIG_FILE)
    except OSError:
        server.logger.warning('[FPM] Failed to write the configuration file back')
    return config


def _merge_defaults(defaults: Dict[str, Any], user: Dict[str, Any]) -> Dict[str, Any]:
    result = dict(user)
    for key, value in defaults.items():
        if key not in result:
            result[key] = value
        elif isinstance(value, dict) and isinstance(result[key], dict):
            result[key] = _merge_defaults(value, result[key])
    return result
