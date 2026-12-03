"""Shared test doubles for the Fake Player Manager plugin.

The plugin package lives in ``../plugin``; it is put on ``sys.path`` here so the
tests can run straight from a checkout without installing anything.
"""

from __future__ import annotations

import copy
import logging
import os
import sys
import uuid

PLUGIN_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'plugin')
if PLUGIN_DIR not in sys.path:
    sys.path.insert(0, PLUGIN_DIR)

TEST_TMP_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.tmp')

from mcdreforged.api.all import Info  # noqa: E402
from mcdreforged.info_reactor.info import InfoSource  # noqa: E402

from fake_player_manager.config import DEFAULT_CONFIG, Config  # noqa: E402
from fake_player_manager.manager import FakePlayerManager  # noqa: E402


class FakeSource:
    """Stands in for a MCDR ``CommandSource``."""

    def __init__(self, name: str = 'tester'):
        self.name = name
        self.messages = []
        self.raw_messages = []
        self.permission = 4

    def reply(self, text) -> None:
        self.messages.append(str(text))
        self.raw_messages.append(text)

    def has_permission(self, level: int = 0) -> bool:
        return self.permission >= level

    def joined(self) -> str:
        return '\n'.join(self.messages)


class FakeMetadata:
    version = '1.2.0'


class FakeServer:
    """Minimal ``PluginServerInterface`` replacement."""

    def __init__(self, data_dir: str):
        self.data_dir = data_dir
        self.logger = logging.getLogger('fpm-test')
        self.commands = []
        self.running = True
        self.root = None
        self.translations = {}

    # ------------------------------------------------------- server interface
    def get_data_folder(self) -> str:
        return self.data_dir

    def is_server_running(self) -> bool:
        return self.running

    def execute(self, command: str) -> None:
        self.commands.append(command)

    def rtr(self, key: str, *args):
        template = self.translations.get(key, key)
        if args:
            try:
                return template.format(*args)
            except (IndexError, KeyError, ValueError):
                return '{} {}'.format(template, ' '.join(str(arg) for arg in args))
        return template

    def tr(self, key: str, *args):
        return self.rtr(key, *args)

    def get_self_metadata(self):
        return FakeMetadata()

    def get_plugin_command_source(self) -> FakeSource:
        return FakeSource('console')

    def register_command(self, root) -> None:
        self.root = root

    def reply(self, info, text) -> None:
        # Real MCDR expects an Info here; plugins must reply through the source.
        raise TypeError('plugins should call source.reply(), not server.reply()')


def make_temp_dir() -> str:
    """Create a throw-away directory inside the checkout.

    ``tempfile.mkdtemp`` creates directories that the workspace sandbox keeps
    read-only on this machine, so the tests use a local ``.tmp`` folder.
    """
    os.makedirs(TEST_TMP_ROOT, exist_ok=True)
    path = os.path.join(TEST_TMP_ROOT, uuid.uuid4().hex)
    os.makedirs(path)
    return path


def deep_merge(base, override):
    result = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def make_manager(tmp_dir: str, overrides=None):
    config = Config(deep_merge(DEFAULT_CONFIG, overrides or {}))
    server = FakeServer(tmp_dir)
    manager = FakePlayerManager(server, config)
    return server, manager


def make_info(text: str) -> Info:
    return Info(InfoSource.SERVER, text, content=text)
