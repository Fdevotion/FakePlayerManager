"""MCDR command tree of the Fake Player Manager plugin.

The tree is deliberately shallow.  Every panel and every list line also carries
clickable buttons (see :mod:`fake_player_manager.ui`), so the same features are
available by clicking in chat or by typing::

    !!fpm spawn Steve gamemode creative dimension overworld at 0 64 0 facing 90 0
    !!fpm group add farm Steve at 0 64 0 facing 90 0
"""

from __future__ import annotations

import math
from typing import Any, Dict, Iterable, List, Optional, Tuple

from mcdreforged.api.all import (
    CommandContext,
    CommandSource,
    Float,
    GreedyText,
    Integer,
    Literal,
    PluginServerInterface,
    QuotableText,
    RText,
    Text,
)

from fake_player_manager import carpet, ui
from fake_player_manager.config import load_config
from fake_player_manager.manager import FakePlayerManager

SPAWN_FLAGS = {
    'gamemode': 'gamemode',
    'gm': 'gamemode',
    'dimension': 'dimension',
    'dim': 'dimension',
    'at': 'position',
    'pos': 'position',
    'facing': 'facing',
    'face': 'facing',
}

ParseError = Tuple[str, Tuple[Any, ...]]


# --------------------------------------------------------------- helpers
def _protect(
    node: Literal,
    server: PluginServerInterface,
    manager: FakePlayerManager,
    action: str,
) -> Literal:
    def check(source: CommandSource) -> bool:
        return source.has_permission(manager.config.permission(action))

    def message(source: CommandSource) -> RText:
        return server.rtr('fake_player_manager.error.permission', manager.config.permission(action))

    return node.requires(check, message)


def _suggest_names(manager: FakePlayerManager):
    def suggest() -> Iterable[str]:
        return sorted(manager.store.names())

    return suggest


def _suggest_online_names(manager: FakePlayerManager):
    def suggest() -> Iterable[str]:
        return sorted(record.name for record in manager.online_records())

    return suggest


def _suggest_groups(manager: FakePlayerManager):
    def suggest() -> Iterable[str]:
        return sorted(manager.groups.names())

    return suggest


def _parse_number(token: str) -> Optional[float]:
    try:
        value = float(token)
    except (TypeError, ValueError):
        return None
    if math.isnan(value) or math.isinf(value):
        return None
    return value


def parse_spawn_options(text: str) -> Tuple[Dict[str, Any], Optional[ParseError]]:
    """Parse the free-form option string of ``!!fpm spawn``."""
    tokens = (text or '').split()
    result: Dict[str, Any] = {}
    seen: set = set()
    index = 0
    while index < len(tokens):
        raw = tokens[index]
        key = SPAWN_FLAGS.get(raw.lower())
        if key is None:
            return {}, ('fake_player_manager.error.option_unknown', (raw,))
        if key in seen:
            return {}, ('fake_player_manager.error.duplicate_option', (raw,))
        seen.add(key)
        if key in ('position', 'facing'):
            count = 3 if key == 'position' else 2
            raw_values = tokens[index + 1:index + 1 + count]
            if len(raw_values) < count:
                return {}, ('fake_player_manager.error.option_missing_value', (raw, count))
            numbers: List[float] = []
            for value in raw_values:
                number = _parse_number(value)
                if number is None:
                    return {}, ('fake_player_manager.error.invalid_number', (value,))
                numbers.append(number)
            result[key] = tuple(numbers)
            index += 1 + count
        else:
            if index + 1 >= len(tokens):
                return {}, ('fake_player_manager.error.option_missing_value', (raw, 1))
            value = tokens[index + 1]
            result[key] = value.lower() if key == 'gamemode' else value
            index += 2
    return result, None


def _reply_error(server: PluginServerInterface, source: CommandSource, error: ParseError) -> None:
    key, args = error
    source.reply(server.rtr(key, *args))


# ------------------------------------------------------------- messages
def _send_help(server: PluginServerInterface, source: CommandSource) -> None:
    source.reply(server.rtr('fake_player_manager.help.header'))
    source.reply(server.rtr('fake_player_manager.help.body'))


def _handle_spawn(
    server: PluginServerInterface,
    manager: FakePlayerManager,
    source: CommandSource,
    name: str,
    options: str,
) -> None:
    parsed, error = parse_spawn_options(options)
    if error is not None:
        _reply_error(server, source, error)
        return
    manager.spawn(source, name, **parsed)


def _handle_group_add(
    server: PluginServerInterface,
    manager: FakePlayerManager,
    source: CommandSource,
    group_name: str,
    name: str,
    options: str,
) -> None:
    parsed, error = parse_spawn_options(options)
    if error is not None:
        _reply_error(server, source, error)
        return
    manager.group_add_member(source, group_name, name, **parsed)


def _handle_group_action_add(
    server: PluginServerInterface,
    manager: FakePlayerManager,
    source: CommandSource,
    group_name: str,
    action: str,
    mode: Optional[str] = None,
    interval: Optional[int] = None,
    delay: Optional[float] = None,
) -> None:
    manager.group_add_action(source, group_name, action, mode, interval, delay)


def _handle_reload(server: PluginServerInterface, manager: FakePlayerManager, source: CommandSource) -> None:
    try:
        config = load_config(server)
    except Exception as error:  # pragma: no cover - defensive
        source.reply(server.rtr('fake_player_manager.reply.reload.failed', str(error)))
        return
    manager.reload_config(config)
    source.reply(server.rtr('fake_player_manager.reply.reload.done'))


# --------------------------------------------------------------- commands
def register_commands(server: PluginServerInterface, manager: FakePlayerManager) -> None:
    root = Literal('!!fpm').runs(lambda source, context: ui.render_panel(server, manager, source))

    root.then(Literal('help').runs(lambda source, context: _send_help(server, source)))

    # ------------------------------------------------------------- list/info
    root.then(
        _protect(Literal('list'), server, manager, 'list').runs(
            lambda source, context: ui.render_list(server, manager, source)
        )
    )
    info_node = _protect(Literal('info'), server, manager, 'list')
    info_node.then(
        QuotableText('name')
        .suggests(_suggest_names(manager))
        .runs(lambda source, context: ui.render_info(server, manager, source, context.get('name', '')))
    )
    root.then(info_node)

    # ------------------------------------------------------------- display names
    display_node = _protect(Literal('display'), server, manager, 'control')

    display_player_name = QuotableText('name').suggests(_suggest_names(manager))
    display_player_name.runs(
        lambda source, context: manager.set_display_name(source, context.get('name', ''), '')
    )
    display_player_name.then(
        GreedyText('display_name').runs(
            lambda source, context: manager.set_display_name(
                source,
                context.get('name', ''),
                context.get('display_name', ''),
            )
        )
    )
    display_node.then(Literal('player').then(display_player_name))

    display_group_name = Text('group').suggests(_suggest_groups(manager))
    display_group_name.runs(
        lambda source, context: manager.set_group_display_name(source, context.get('group', ''), '')
    )
    display_group_name.then(
        GreedyText('display_name').runs(
            lambda source, context: manager.set_group_display_name(
                source,
                context.get('group', ''),
                context.get('display_name', ''),
            )
        )
    )
    display_node.then(Literal('group').then(display_group_name))

    display_member_name = QuotableText('name')
    display_member_name.runs(
        lambda source, context: manager.set_member_display_name(
            source, context.get('group', ''), context.get('name', ''), ''
        )
    )
    display_member_name.then(
        GreedyText('display_name').runs(
            lambda source, context: manager.set_member_display_name(
                source,
                context.get('group', ''),
                context.get('name', ''),
                context.get('display_name', ''),
            )
        )
    )
    display_node.then(
        Literal('member').then(Text('group').suggests(_suggest_groups(manager)).then(display_member_name))
    )
    root.then(display_node)

    # ---------------------------------------------------------------- spawn
    spawn_node = _protect(Literal('spawn'), server, manager, 'spawn')
    spawn_name = QuotableText('name').suggests(_suggest_names(manager))
    spawn_name.runs(
        lambda source, context: _handle_spawn(server, manager, source, context.get('name', ''), '')
    )
    spawn_name.then(
        GreedyText('options').runs(
            lambda source, context: _handle_spawn(
                server,
                manager,
                source,
                context.get('name', ''),
                context.get('options', ''),
            )
        )
    )
    spawn_node.then(spawn_name)
    root.then(spawn_node)

    # ---------------------------------------------------------------- groups
    group_node = _protect(Literal('group'), server, manager, 'group')
    group_node.runs(lambda source, context: ui.render_group_list(server, manager, source))
    group_node.then(
        Literal('list').runs(lambda source, context: ui.render_group_list(server, manager, source))
    )
    group_node.then(
        Literal('create').then(
            Text('group').runs(
                lambda source, context: manager.group_create(source, context.get('group', ''))
            )
        )
    )
    group_delete = _protect(Literal('delete'), server, manager, 'group_delete')
    group_delete.then(
        Text('group')
        .suggests(_suggest_groups(manager))
        .runs(lambda source, context: manager.group_delete(source, context.get('group', '')))
    )
    group_node.then(group_delete)
    for show_literal in ('show', 'info'):
        group_node.then(
            Literal(show_literal).then(
                Text('group')
                .suggests(_suggest_groups(manager))
                .runs(
                    lambda source, context: ui.render_group(
                        server, manager, source, context.get('group', '')
                    )
                )
            )
        )

    group_add = Literal('add')
    group_add_name = QuotableText('name').suggests(_suggest_names(manager))
    group_add_name.runs(
        lambda source, context: _handle_group_add(
            server,
            manager,
            source,
            context.get('group', ''),
            context.get('name', ''),
            '',
        )
    )
    group_add_name.then(
        GreedyText('options').runs(
            lambda source, context: _handle_group_add(
                server,
                manager,
                source,
                context.get('group', ''),
                context.get('name', ''),
                context.get('options', ''),
            )
        )
    )
    group_add.then(Text('group').suggests(_suggest_groups(manager)).then(group_add_name))
    group_node.then(group_add)

    group_node.then(
        Literal('remove').then(
            Text('group')
            .suggests(_suggest_groups(manager))
            .then(
                QuotableText('name').runs(
                    lambda source, context: manager.group_remove_member(
                        source, context.get('group', ''), context.get('name', '')
                    )
                )
            )
        )
    )
    group_node.then(
        Literal('start').then(
            Text('group')
            .suggests(_suggest_groups(manager))
            .runs(lambda source, context: manager.group_start(source, context.get('group', '')))
        )
    )
    group_node.then(
        Literal('stop').then(
            Text('group')
            .suggests(_suggest_groups(manager))
            .runs(lambda source, context: manager.group_stop(source, context.get('group', '')))
        )
    )

    # ------------------------------------------------------- group actions
    action_node = Literal('action')
    action_node.runs(
        lambda source, context: source.reply(server.rtr('fake_player_manager.help.group.action'))
    )
    action_node.then(
        Literal('list').then(
            Text('group')
            .suggests(_suggest_groups(manager))
            .runs(
                lambda source, context: ui.render_group(
                    server, manager, source, context.get('group', '')
                )
            )
        )
    )

    action_add = Literal('add')
    action_add_group = Text('group').suggests(_suggest_groups(manager))

    def _group_action_adder(action: str, mode: Optional[str], interval: Optional[int], delay: Optional[float]):
        return lambda source, context: _handle_group_action_add(
            server,
            manager,
            source,
            context.get('group', ''),
            action,
            mode,
            interval,
            delay,
        )

    for action in ('use', 'attack') + carpet.SIMPLE_ACTIONS:
        action_literal = Literal(action)
        action_literal.runs(_group_action_adder(action, None, None, None))
        action_literal.then(Literal('once').runs(_group_action_adder(action, 'once', None, None)))
        action_literal.then(
            Literal('delay').then(
                Float('seconds').runs(
                    lambda source, context, action=action: _handle_group_action_add(
                        server,
                        manager,
                        source,
                        context.get('group', ''),
                        action,
                        'once',
                        None,
                        context.get('seconds'),
                    )
                )
            )
        )
        continuous = Literal('continuous')
        continuous.runs(_group_action_adder(action, 'continuous', None, None))
        ticks_node = Integer('ticks')
        ticks_node.runs(
            lambda source, context, action=action: _handle_group_action_add(
                server,
                manager,
                source,
                context.get('group', ''),
                action,
                'continuous',
                context.get('ticks'),
                None,
            )
        )
        ticks_node.then(
            Literal('delay').then(
                Float('seconds').runs(
                    lambda source, context, action=action: _handle_group_action_add(
                        server,
                        manager,
                        source,
                        context.get('group', ''),
                        action,
                        'continuous',
                        context.get('ticks'),
                        context.get('seconds'),
                    )
                )
            )
        )
        continuous.then(Literal('interval').then(ticks_node))
        continuous.then(
            Literal('delay').then(
                Float('seconds').runs(
                    lambda source, context, action=action: _handle_group_action_add(
                        server,
                        manager,
                        source,
                        context.get('group', ''),
                        action,
                        'continuous',
                        20,
                        context.get('seconds'),
                    )
                )
            )
        )
        action_literal.then(continuous)
        action_add_group.then(action_literal)
    action_add.then(action_add_group)
    action_node.then(action_add)

    action_node.then(
        Literal('remove').then(
            Text('group')
            .suggests(_suggest_groups(manager))
            .then(
                Integer('index').runs(
                    lambda source, context: manager.group_remove_action(
                        source, context.get('group', ''), context.get('index', 0)
                    )
                )
            )
        )
    )
    action_node.then(
        Literal('clear').then(
            Text('group')
            .suggests(_suggest_groups(manager))
            .runs(
                lambda source, context: manager.group_clear_actions(
                    source, context.get('group', '')
                )
            )
        )
    )
    group_node.then(action_node)
    root.then(group_node)

    # ------------------------------------------------------- kill/respawn
    kill_node = _protect(Literal('kill'), server, manager, 'control')
    kill_node.then(Literal('all').runs(lambda source, context: manager.kill_all(source)))
    kill_node.then(
        QuotableText('name')
        .suggests(_suggest_online_names(manager))
        .runs(lambda source, context: manager.kill(source, context.get('name', '')))
    )
    root.then(kill_node)

    respawn_node = _protect(Literal('respawn'), server, manager, 'control')
    respawn_node.then(Literal('all').runs(lambda source, context: manager.respawn_all(source)))
    respawn_node.then(
        QuotableText('name')
        .suggests(_suggest_names(manager))
        .runs(lambda source, context: manager.respawn(source, context.get('name', '')))
    )
    root.then(respawn_node)

    # --------------------------------------------------------------- remove
    remove_node = _protect(Literal('remove'), server, manager, 'remove')
    remove_node.then(
        QuotableText('name')
        .suggests(_suggest_names(manager))
        .runs(lambda source, context: manager.remove(source, context.get('name', '')))
    )
    root.then(remove_node)

    # --------------------------------------------------------- use / attack
    for action in ('use', 'attack'):
        node = _protect(Literal(action), server, manager, 'control')
        name_node = QuotableText('name').suggests(_suggest_online_names(manager))
        name_node.runs(
            lambda source, context, action=action: manager.use_attack(
                source, context.get('name', ''), action
            )
        )
        name_node.then(
            Literal('once').runs(
                lambda source, context, action=action: manager.use_attack(
                    source, context.get('name', ''), action, 'once'
                )
            )
        )
        continuous = Literal('continuous').runs(
            lambda source, context, action=action: manager.use_attack(
                source, context.get('name', ''), action, 'continuous'
            )
        )
        interval = Literal('interval')
        interval.then(
            Integer('ticks').runs(
                lambda source, context, action=action: manager.use_attack(
                    source,
                    context.get('name', ''),
                    action,
                    'continuous',
                    context.get('ticks'),
                )
            )
        )
        continuous.then(interval)
        name_node.then(continuous)
        node.then(name_node)
        root.then(node)

    # ------------------------------------------------------------------- do
    do_node = _protect(Literal('do'), server, manager, 'control')
    do_name = QuotableText('name').suggests(_suggest_online_names(manager))
    for action in carpet.SIMPLE_ACTIONS:
        do_name.then(
            Literal(action).runs(
                lambda source, context, action=action: manager.action(
                    source, context.get('name', ''), action
                )
            )
        )
    do_node.then(do_name)
    root.then(do_node)

    # ----------------------------------------------------------- move / look
    move_node = _protect(Literal('move'), server, manager, 'control')
    move_name = QuotableText('name').suggests(_suggest_online_names(manager))
    for direction in carpet.MOVE_DIRECTIONS:
        move_name.then(
            Literal(direction).runs(
                lambda source, context, direction=direction: manager.move(
                    source, context.get('name', ''), direction
                )
            )
        )
    move_node.then(move_name)
    root.then(move_node)

    look_node = _protect(Literal('look'), server, manager, 'control')
    look_name = QuotableText('name').suggests(_suggest_online_names(manager))
    for direction in carpet.LOOK_DIRECTIONS:
        look_name.then(
            Literal(direction).runs(
                lambda source, context, direction=direction: manager.look(
                    source, context.get('name', ''), direction=direction
                )
            )
        )
    looked_angles = Float('yaw')
    looked_angles.then(
        Float('pitch').runs(
            lambda source, context: manager.look(
                source,
                context.get('name', ''),
                yaw=context.get('yaw'),
                pitch=context.get('pitch'),
            )
        )
    )
    look_name.then(looked_angles)
    look_node.then(look_name)
    root.then(look_node)

    # ------------------------------------------------- turn / goto / face
    turn_node = _protect(Literal('turn'), server, manager, 'control')
    turn_node.then(
        QuotableText('name').suggests(_suggest_online_names(manager)).then(
            Float('yaw').runs(
                lambda source, context: manager.turn(
                    source, context.get('name', ''), context.get('yaw')
                )
            )
        )
    )
    root.then(turn_node)

    goto_node = _protect(Literal('goto'), server, manager, 'control')
    position_node = Float('x').then(
        Float('y').then(
            Float('z').runs(
                lambda source, context: manager.goto(
                    source,
                    context.get('name', ''),
                    (context.get('x'), context.get('y'), context.get('z')),
                )
            )
        )
    )
    goto_node.then(
        QuotableText('name').suggests(_suggest_online_names(manager)).then(position_node)
    )
    root.then(goto_node)

    face_node = _protect(Literal('face'), server, manager, 'control')
    facing_node = Float('yaw').then(
        Float('pitch').runs(
            lambda source, context: manager.face(
                source,
                context.get('name', ''),
                (context.get('yaw'), context.get('pitch')),
            )
        )
    )
    face_node.then(
        QuotableText('name').suggests(_suggest_online_names(manager)).then(facing_node)
    )
    root.then(face_node)

    # --------------------------------------------- dimension / gamemode
    dimension_node = _protect(Literal('dimension'), server, manager, 'control')
    dimension_node.then(
        QuotableText('name').suggests(_suggest_online_names(manager)).then(
            Text('dimension').runs(
                lambda source, context: manager.set_dimension(
                    source, context.get('name', ''), context.get('dimension', '')
                )
            )
        )
    )
    root.then(dimension_node)

    gamemode_node = _protect(Literal('gamemode'), server, manager, 'control')
    gamemode_name = QuotableText('name').suggests(_suggest_online_names(manager))
    for gamemode in ('survival', 'creative', 'adventure', 'spectator'):
        gamemode_name.then(
            Literal(gamemode).runs(
                lambda source, context, gamemode=gamemode: manager.set_gamemode(
                    source, context.get('name', ''), gamemode
                )
            )
        )
    gamemode_node.then(gamemode_name)
    root.then(gamemode_node)

    # ------------------------------------------------------------- hotbar
    hotbar_node = _protect(Literal('hotbar'), server, manager, 'control')
    hotbar_node.then(
        QuotableText('name').suggests(_suggest_online_names(manager)).then(
            Integer('slot').runs(
                lambda source, context: manager.hotbar(
                    source, context.get('name', ''), context.get('slot')
                )
            )
        )
    )
    root.then(hotbar_node)

    # ------------------------------------------------------------- shadow
    shadow_node = _protect(Literal('shadow'), server, manager, 'control')
    shadow_node.then(
        QuotableText('name').suggests(_suggest_online_names(manager)).then(
            QuotableText('target').runs(
                lambda source, context: manager.shadow(
                    source, context.get('name', ''), context.get('target', '')
                )
            )
        )
    )
    root.then(shadow_node)

    # --------------------------------------------------------- note / auto
    note_node = _protect(Literal('note'), server, manager, 'control')
    note_name = QuotableText('name').suggests(_suggest_names(manager))
    note_name.runs(
        lambda source, context: manager.set_note(source, context.get('name', ''), '')
    )
    note_name.then(
        GreedyText('note').runs(
            lambda source, context: manager.set_note(
                source, context.get('name', ''), context.get('note', '')
            )
        )
    )
    note_node.then(note_name)
    root.then(note_node)

    auto_node = _protect(Literal('auto'), server, manager, 'control')
    auto_name = QuotableText('name').suggests(_suggest_names(manager))
    auto_name.then(
        Literal('on').runs(
            lambda source, context: manager.set_auto_respawn(source, context.get('name', ''), True)
        )
    )
    auto_name.then(
        Literal('off').runs(
            lambda source, context: manager.set_auto_respawn(source, context.get('name', ''), False)
        )
    )
    auto_node.then(auto_name)
    root.then(auto_node)

    # -------------------------------------------------------------- reload
    root.then(
        _protect(Literal('reload'), server, manager, 'reload').runs(
            lambda source, context: _handle_reload(server, manager, source)
        )
    )

    server.register_command(root)
