"""Clickable chat panels of the Fake Player Manager plugin.

MCDR replies are rendered as ``RText`` components, so every button in this
module is a real chat button: clicking it runs the matching ``!!fpm`` command.
That is the "chat bar interaction" layer of the plugin - the plain command tree
keeps working for console users and for people who prefer typing.
"""

from __future__ import annotations

import time
from typing import Optional

from mcdreforged.api.all import (
    CommandSource,
    PluginServerInterface,
    RAction,
    RColor,
    RText,
    RTextList,
)

from fake_player_manager.manager import FakePlayerManager
from fake_player_manager.models import GroupRecord

_PREFIX = 'fake_player_manager.'
_UI = _PREFIX + 'ui.'


def _tr(server: PluginServerInterface, key: str, *args):
    return server.tr(_UI + key, *args)


def button(
    server: PluginServerInterface,
    label_key: str,
    command: str,
    *,
    hover_key: str,
    hover_args: tuple = (),
    color: RColor = RColor.aqua,
    suggest: bool = False,
    label_args: tuple = (),
) -> RText:
    """Build one ``[label]`` chat button."""
    label = _tr(server, label_key, *label_args)
    text = RText('[{}]'.format(label), color)
    text.c(RAction.suggest_command if suggest else RAction.run_command, command)
    hover = RTextList(
        RText(_tr(server, hover_key, *hover_args), RColor.gray),
        RText('\n'),
        RText(command, RColor.dark_gray),
    )
    text.h(hover)
    return text


def _format_position(position) -> str:
    if position is None:
        return '-'
    return ' '.join(_num(value) for value in position)


def _num(value: float) -> str:
    if float(value).is_integer():
        return str(int(value))
    return ('%.3f' % value).rstrip('0').rstrip('.')


def _format_created(timestamp: float) -> str:
    if not timestamp:
        return '-'
    return time.strftime('%Y-%m-%d %H:%M', time.localtime(timestamp))


def _version(server: PluginServerInterface) -> str:
    try:
        return str(server.get_self_metadata().version)
    except Exception:  # pragma: no cover - defensive
        return '1.1.0'


def _status_dot(online: bool) -> RText:
    return RText('[+] ' if online else '[-] ', RColor.green if online else RColor.dark_gray)


def _named(label: str, name: str, color: RColor) -> RTextList:
    """Render ``中文名 (RealName)``, or just the name when no display name is set."""
    parts = RTextList(RText(label, color))
    if label != name:
        parts.append(RText(' ({})'.format(name), RColor.gray))
    return parts


# ------------------------------------------------------------------ panels
def render_panel(server: PluginServerInterface, manager: FakePlayerManager, source: CommandSource) -> None:
    source.reply(
        RTextList(
            RText('[FPM] ', RColor.aqua),
            RText(_tr(server, 'title'), RColor.white),
            RText(' v' + _version(server), RColor.dark_gray),
        )
    )
    source.reply(
        server.tr(
            _UI + 'panel.summary',
            manager.online_count(),
            len(manager.store),
            manager.config.max_fake_players,
            len(manager.groups),
            manager.config.max_groups,
        )
    )
    source.reply(
        RTextList(
            button(server, 'players', '!!fpm list', hover_key='hover.players'),
            RText(' '),
            button(server, 'groups', '!!fpm group list', hover_key='hover.groups'),
            RText(' '),
            button(server, 'help', '!!fpm help', hover_key='hover.help'),
            RText(' '),
            button(server, 'reload', '!!fpm reload', hover_key='hover.reload'),
        )
    )


def render_list(server: PluginServerInterface, manager: FakePlayerManager, source: CommandSource) -> None:
    records = manager.records()
    if not records:
        source.reply(server.rtr(_PREFIX + 'reply.list.empty'))
        return
    source.reply(
        server.rtr(
            _PREFIX + 'reply.list.header',
            len(records),
            manager.config.max_fake_players,
        )
    )
    for index, record in enumerate(records, 1):
        online = manager.is_online(record.name)
        line = RTextList(
            RText('[{}] '.format(index), RColor.dark_gray),
            _status_dot(online),
            _named(record.label, record.name, RColor.green if online else RColor.white).h(
                server.rtr(
                    _PREFIX + 'reply.list.meta',
                    record.dimension,
                    record.gamemode,
                    _format_position(record.position),
                )
            ),
            server.rtr(
                _PREFIX + 'reply.list.meta',
                record.dimension,
                record.gamemode,
                _format_position(record.position),
            ),
            RText(' '),
        )
        if online:
            line.append(button(server, 'kill', '!!fpm kill {}'.format(record.name), hover_key='hover.kill'))
            line.append(RText(' '))
            line.append(button(server, 'respawn', '!!fpm respawn {}'.format(record.name), hover_key='hover.respawn'))
        else:
            line.append(button(server, 'spawn', '!!fpm spawn {}'.format(record.name), hover_key='hover.spawn'))
            line.append(RText(' '))
            line.append(button(server, 'remove', '!!fpm remove {}'.format(record.name), hover_key='hover.remove'))
        line.append(RText(' '))
        line.append(button(server, 'details', '!!fpm info {}'.format(record.name), hover_key='hover.details'))
        line.append(RText(' '))
        line.append(
            button(
                server,
                'rename',
                '!!fpm display player {} '.format(record.name),
                hover_key='hover.rename_player',
                suggest=True,
            )
        )
        if record.note:
            line.append(RText(' #' + record.note, RColor.gray))
        if not record.auto_respawn:
            line.append(server.rtr(_PREFIX + 'reply.list.auto_off'))
        source.reply(line)
    source.reply(
        RTextList(
            server.rtr(_PREFIX + 'reply.list.footer', manager.online_count()),
            RText(' '),
            button(server, 'respawn_all', '!!fpm respawn all', hover_key='hover.respawn_all'),
            RText(' '),
            button(server, 'kill_all', '!!fpm kill all', hover_key='hover.kill_all', color=RColor.red),
        )
    )


def render_info(
    server: PluginServerInterface,
    manager: FakePlayerManager,
    source: CommandSource,
    name: str,
) -> None:
    record = manager.store.get(name)
    if record is None:
        source.reply(server.rtr(_PREFIX + 'error.not_managed', name))
        return
    online = manager.is_online(record.name)
    source.reply(
        RTextList(
            _named(record.label, record.name, RColor.green if online else RColor.gray),
            RText(' '),
            server.rtr(_PREFIX + 'reply.info.state.online' if online else _PREFIX + 'reply.info.state.offline'),
        )
    )
    source.reply(server.rtr(_PREFIX + 'reply.info.display', record.display_name or '-'))
    source.reply(server.rtr(_PREFIX + 'reply.info.dimension', record.dimension))
    source.reply(server.rtr(_PREFIX + 'reply.info.gamemode', record.gamemode))
    source.reply(server.rtr(_PREFIX + 'reply.info.position', _format_position(record.position)))
    source.reply(server.rtr(_PREFIX + 'reply.info.facing', _format_position(record.facing)))
    source.reply(
        server.rtr(_PREFIX + 'reply.info.auto_on' if record.auto_respawn else _PREFIX + 'reply.info.auto_off')
    )
    source.reply(server.rtr(_PREFIX + 'reply.info.note', record.note or '-'))
    source.reply(server.rtr(_PREFIX + 'reply.info.created', _format_created(record.created_at)))
    actions = RTextList()
    if online:
        actions.append(
            button(server, 'kill', '!!fpm kill {}'.format(record.name), hover_key='hover.kill'),
            RText(' '),
            button(server, 'respawn', '!!fpm respawn {}'.format(record.name), hover_key='hover.respawn'),
        )
    else:
        actions.append(
            button(server, 'spawn', '!!fpm spawn {}'.format(record.name), hover_key='hover.spawn'),
            RText(' '),
            button(server, 'remove', '!!fpm remove {}'.format(record.name), hover_key='hover.remove'),
        )
    actions.append(
        RText(' '),
        button(
            server,
            'rename',
            '!!fpm display player {} '.format(record.name),
            hover_key='hover.rename_player',
            suggest=True,
        ),
        RText(' '),
        button(
            server,
            'auto_off' if record.auto_respawn else 'auto_on',
            '!!fpm auto {} {}'.format(record.name, 'off' if record.auto_respawn else 'on'),
            hover_key='hover.auto',
        ),
        RText(' '),
        button(server, 'back', '!!fpm list', hover_key='hover.back'),
    )
    source.reply(actions)


# ------------------------------------------------------------------ groups
def _group_online(manager: FakePlayerManager, group: GroupRecord) -> int:
    return sum(1 for member in group.members if manager.is_online(member.name))


def render_group_list(server: PluginServerInterface, manager: FakePlayerManager, source: CommandSource) -> None:
    groups = manager.group_records()
    if not groups:
        source.reply(server.rtr(_PREFIX + 'reply.group.list.empty'))
        source.reply(
            RTextList(
                button(server, 'create_group', '!!fpm group create ', hover_key='hover.create_group', suggest=True),
                RText(' '),
                button(server, 'back', '!!fpm', hover_key='hover.back'),
            )
        )
        return
    source.reply(
        server.rtr(_PREFIX + 'reply.group.list.header', len(groups), manager.config.max_groups)
    )
    for group in groups:
        online = _group_online(manager, group)
        line = RTextList(
            RText('[G] ', RColor.gold),
            _named(group.label, group.name, RColor.white).h(
                server.rtr(
                    _PREFIX + 'reply.group.list.meta',
                    len(group.members),
                    len(group.actions),
                    online,
                )
            ),
            server.rtr(
                _PREFIX + 'reply.group.list.meta',
                len(group.members),
                len(group.actions),
                online,
            ),
            RText(' '),
            button(
                server,
                'start_group',
                '!!fpm group start {}'.format(group.name),
                hover_key='hover.start_group',
            ),
            RText(' '),
            button(
                server,
                'details',
                '!!fpm group show {}'.format(group.name),
                hover_key='hover.group_details',
            ),
            RText(' '),
            button(
                server,
                'rename',
                '!!fpm display group {} '.format(group.name),
                hover_key='hover.rename_group',
                suggest=True,
            ),
            RText(' '),
            button(
                server,
                'delete',
                '!!fpm group delete {}'.format(group.name),
                hover_key='hover.delete_group',
                color=RColor.red,
            ),
        )
        source.reply(line)
    source.reply(
        RTextList(
            button(server, 'create_group', '!!fpm group create ', hover_key='hover.create_group', suggest=True),
            RText(' '),
            button(server, 'back', '!!fpm', hover_key='hover.back'),
        )
    )


def render_group(
    server: PluginServerInterface,
    manager: FakePlayerManager,
    source: CommandSource,
    name: str,
) -> None:
    group = manager.groups.get(name)
    if group is None:
        source.reply(server.rtr(_PREFIX + 'error.group_not_found', name))
        return
    online = _group_online(manager, group)
    source.reply(
        RTextList(
            RText('[G] ', RColor.gold),
            _named(group.label, group.name, RColor.white),
            server.rtr(_PREFIX + 'reply.group.show.meta', len(group.members), online, len(group.actions)),
        )
    )
    source.reply(server.rtr(_PREFIX + 'reply.group.show.members', len(group.members), manager.config.max_group_members))
    if not group.members:
        source.reply(server.rtr(_PREFIX + 'reply.group.show.empty_members'))
    for index, member in enumerate(group.members, 1):
        member_online = manager.is_online(member.name)
        line = RTextList(
            RText(' {}. '.format(index), RColor.dark_gray),
            _status_dot(member_online),
            _named(member.label, member.name, RColor.green if member_online else RColor.white),
            RText(
                '  {}/{} ({})'.format(
                    member.dimension,
                    member.gamemode,
                    _format_position(member.position),
                ),
                RColor.gray,
            ),
            RText(' '),
            button(
                server,
                'rename',
                '!!fpm display member {} {} '.format(group.name, member.name),
                hover_key='hover.rename_member',
                suggest=True,
            ),
            RText(' '),
            button(
                server,
                'remove',
                '!!fpm group remove {} {}'.format(group.name, member.name),
                hover_key='hover.group_remove_member',
            ),
        )
        source.reply(line)
    source.reply(server.rtr(_PREFIX + 'reply.group.show.actions', len(group.actions), manager.config.max_group_actions))
    if not group.actions:
        source.reply(server.rtr(_PREFIX + 'reply.group.show.empty_actions'))
    for index, action in enumerate(group.actions, 1):
        source.reply(
            RTextList(
                RText(' #{}. '.format(index), RColor.dark_gray),
                RText(action.action, RColor.aqua),
                RText(
                    ' {}'.format(action.mode)
                    + (' {}t'.format(action.interval) if action.mode == 'continuous' else '')
                    + ' ({}s)'.format(_num(action.delay_seconds)),
                    RColor.gray,
                ),
                RText(' '),
                button(
                    server,
                    'remove',
                    '!!fpm group action remove {} {}'.format(group.name, index),
                    hover_key='hover.group_remove_action',
                ),
            )
        )
    source.reply(
        RTextList(
            button(
                server,
                'start_group',
                '!!fpm group start {}'.format(group.name),
                hover_key='hover.start_group',
            ),
            RText(' '),
            button(
                server,
                'stop_group',
                '!!fpm group stop {}'.format(group.name),
                hover_key='hover.stop_group',
                color=RColor.red,
            ),
            RText(' '),
            button(
                server,
                'add_action',
                '!!fpm group action add {} '.format(group.name),
                hover_key='hover.add_action',
                suggest=True,
            ),
            RText(' '),
            button(
                server,
                'clear_actions',
                '!!fpm group action clear {}'.format(group.name),
                hover_key='hover.clear_actions',
            ),
            RText(' '),
            button(
                server,
                'add_member',
                '!!fpm group add {} '.format(group.name),
                hover_key='hover.add_member',
                suggest=True,
            ),
            RText(' '),
            button(
                server,
                'rename',
                '!!fpm display group {} '.format(group.name),
                hover_key='hover.rename_group',
                suggest=True,
            ),
            RText(' '),
            button(server, 'back_groups', '!!fpm group list', hover_key='hover.back_groups'),
        )
    )
