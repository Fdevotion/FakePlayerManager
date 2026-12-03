"""Fake Player Manager - an MCDR plugin that manages Carpet fake players."""

from __future__ import annotations

from typing import Optional

from mcdreforged.api.all import Info, PluginServerInterface
from mcdreforged.api.event import MCDRPluginEvents

from fake_player_manager.commands import register_commands
from fake_player_manager.config import load_config
from fake_player_manager.manager import FakePlayerManager

PLUGIN_ID = 'fake_player_manager'

_manager: Optional[FakePlayerManager] = None


def on_load(server: PluginServerInterface, prev_module: Optional[object]) -> None:
    global _manager

    config = load_config(server)
    manager = FakePlayerManager(server, config)
    _manager = manager

    register_commands(server, manager)
    server.register_help_message('!!fpm', server.rtr(PLUGIN_ID + '.help.summary'))

    server.register_event_listener(MCDRPluginEvents.PLAYER_JOINED, _on_player_joined)
    server.register_event_listener(MCDRPluginEvents.PLAYER_LEFT, _on_player_left)
    server.register_event_listener(MCDRPluginEvents.GENERAL_INFO, _on_info)
    server.register_event_listener(MCDRPluginEvents.SERVER_STARTUP, _on_server_startup)
    server.register_event_listener(MCDRPluginEvents.SERVER_STOP, _on_server_stop)
    server.register_event_listener(MCDRPluginEvents.MCDR_STOP, _on_mcdr_stop)

    server.logger.info(
        '[FPM] Fake Player Manager loaded, %d fake player(s) in the data file', len(manager.store)
    )


def on_unload(server: PluginServerInterface) -> None:
    global _manager
    manager = _manager
    _manager = None
    if manager is not None:
        manager.close()


# ------------------------------------------------------------- event bridges
def _on_player_joined(server: PluginServerInterface, player: str, info: Info) -> None:
    if _manager is not None:
        _manager.on_player_joined(player)


def _on_player_left(server: PluginServerInterface, player: str) -> None:
    if _manager is not None:
        _manager.on_player_left(player)


def _on_info(server: PluginServerInterface, info: Info) -> None:
    if _manager is not None:
        _manager.on_info(info)


def _on_server_startup(server: PluginServerInterface) -> None:
    if _manager is not None:
        _manager.on_server_startup()


def _on_server_stop(server: PluginServerInterface, server_return_code: int) -> None:
    if _manager is not None:
        _manager.on_server_stop()


def _on_mcdr_stop(server: PluginServerInterface) -> None:
    if _manager is not None:
        _manager.on_mcdr_stop()
