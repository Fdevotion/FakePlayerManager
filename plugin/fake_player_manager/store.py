"""JSON persistence for managed fake players.

The file is stored in the plugin data folder (``config/fake_player_manager/``)
and is written atomically so a crash never truncates it.
"""

from __future__ import annotations

import json
import os
from typing import Dict, List, Optional

from mcdreforged.api.all import PluginServerInterface

from fake_player_manager.models import FakePlayerRecord, GroupRecord

STORE_FILE = 'fake_players.json'
GROUP_STORE_FILE = 'groups.json'
SCHEMA_VERSION = 1


def _read_payload(path: str, key: str, logger) -> List[dict]:
    """Read ``{key: [...]}`` from *path*, accepting a bare list as legacy form."""
    if not os.path.isfile(path):
        return []
    try:
        with open(path, 'r', encoding='utf8') as file:
            data = json.load(file)
    except (OSError, ValueError) as error:
        logger.error('[FPM] Cannot read %s, starting with an empty list: %s', path, error)
        try:
            os.replace(path, path + '.broken')
        except OSError:
            pass
        return []
    entries = data.get(key) if isinstance(data, dict) else data
    if not isinstance(entries, list):
        logger.error('[FPM] Unexpected content in %s, ignoring it', path)
        return []
    return [entry for entry in entries if isinstance(entry, dict)]


def _write_payload(path: str, key: str, entries: List[dict]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    payload = {'schema_version': SCHEMA_VERSION, key: entries}
    temp_path = path + '.tmp'
    with open(temp_path, 'w', encoding='utf8') as file:
        json.dump(payload, file, ensure_ascii=False, indent=2)
        file.write('\n')
    os.replace(temp_path, path)


class PlayerStore:
    def __init__(self, server: PluginServerInterface, file_name: str = STORE_FILE):
        self.server = server
        self.dir_path = server.get_data_folder()
        self.file_path = os.path.join(self.dir_path, file_name)
        self._records: Dict[str, FakePlayerRecord] = {}

    # ------------------------------------------------------------------ io
    def load(self) -> None:
        self._records.clear()
        for entry in _read_payload(self.file_path, 'players', self.server.logger):
            try:
                record = FakePlayerRecord.from_dict(entry)
            except (KeyError, TypeError, ValueError) as error:
                self.server.logger.warning('[FPM] Skipping invalid fake player entry %r: %s', entry, error)
                continue
            self._records[record.key] = record

    def save(self) -> None:
        _write_payload(
            self.file_path,
            'players',
            [record.to_dict() for record in self._records.values()],
        )

    # --------------------------------------------------------------- access
    def get(self, name: str) -> Optional[FakePlayerRecord]:
        return self._records.get(name.lower())

    def add(self, record: FakePlayerRecord) -> None:
        self._records[record.key] = record
        self.save()

    def remove(self, name: str) -> Optional[FakePlayerRecord]:
        record = self._records.pop(name.lower(), None)
        if record is not None:
            self.save()
        return record

    def all(self) -> List[FakePlayerRecord]:
        return list(self._records.values())

    def names(self) -> List[str]:
        return [record.name for record in self._records.values()]

    def __len__(self) -> int:
        return len(self._records)

    def __contains__(self, name: object) -> bool:
        return isinstance(name, str) and name.lower() in self._records


class GroupStore:
    """Persistent list of fake player groups (``groups.json``)."""

    def __init__(self, server: PluginServerInterface, file_name: str = GROUP_STORE_FILE):
        self.server = server
        self.dir_path = server.get_data_folder()
        self.file_path = os.path.join(self.dir_path, file_name)
        self._groups: Dict[str, GroupRecord] = {}

    def load(self) -> None:
        self._groups.clear()
        for entry in _read_payload(self.file_path, 'groups', self.server.logger):
            try:
                group = GroupRecord.from_dict(entry)
            except (KeyError, TypeError, ValueError) as error:
                self.server.logger.warning('[FPM] Skipping invalid group entry %r: %s', entry, error)
                continue
            self._groups[group.key] = group

    def save(self) -> None:
        _write_payload(
            self.file_path,
            'groups',
            [group.to_dict() for group in self._groups.values()],
        )

    def get(self, name: str) -> Optional[GroupRecord]:
        return self._groups.get(name.lower())

    def add(self, group: GroupRecord) -> None:
        self._groups[group.key] = group
        self.save()

    def remove(self, name: str) -> Optional[GroupRecord]:
        group = self._groups.pop(name.lower(), None)
        if group is not None:
            self.save()
        return group

    def all(self) -> List[GroupRecord]:
        return sorted(self._groups.values(), key=lambda group: group.name.lower())

    def names(self) -> List[str]:
        return [group.name for group in self.all()]

    def __len__(self) -> int:
        return len(self._groups)

    def __contains__(self, name: object) -> bool:
        return isinstance(name, str) and name.lower() in self._groups

