import os
import re
import shutil
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from support import FakeServer, FakeSource, make_manager, make_temp_dir  # noqa: E402

from fake_player_manager import carpet  # noqa: E402
from fake_player_manager.commands import parse_spawn_options, register_commands  # noqa: E402

PLUGIN_DIR = Path(__file__).resolve().parent.parent / 'plugin'
LANG_DIR = PLUGIN_DIR / 'lang'
SOURCE_DIR = PLUGIN_DIR / 'fake_player_manager'


def load_yaml(path: Path):
    from ruamel.yaml import YAML

    yaml = YAML(typ='safe')
    with open(path, 'r', encoding='utf8') as file:
        return yaml.load(file)


def flatten(data, prefix=''):
    result = {}
    for key, value in (data or {}).items():
        full = '{}.{}'.format(prefix, key) if prefix else key
        if isinstance(value, dict):
            result.update(flatten(value, full))
        else:
            result[full] = value
    return result


class TranslationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.en = flatten(load_yaml(LANG_DIR / 'en_us.yml'))
        cls.zh = flatten(load_yaml(LANG_DIR / 'zh_cn.yml'))

    def test_languages_are_in_sync(self):
        self.assertEqual(set(self.en), set(self.zh))

    def test_every_referenced_key_exists(self):
        referenced = set()
        pattern = re.compile(r"'((?:fake_player_manager\.)?(?:error|reply|help)\.[a-z_.]*[a-z0-9_])'")
        ui_patterns = (
            re.compile(r"_tr\(\s*server,\s*'([a-z_.]+)'"),
            re.compile(r"button\(\s*server,\s*'([a-z_.]+)'"),
            re.compile(r"hover_key='([a-z_.]+)'"),
            re.compile(r"_UI\s*\+\s*'([a-z_.]+)'"),
        )
        for path in SOURCE_DIR.glob('*.py'):
            text = path.read_text(encoding='utf8')
            for match in pattern.finditer(text):
                key = match.group(1)
                if not key.startswith('fake_player_manager.'):
                    key = 'fake_player_manager.' + key
                referenced.add(key)
            for ui_pattern in ui_patterns:
                for match in ui_pattern.finditer(text):
                    referenced.add('fake_player_manager.ui.' + match.group(1))
        for failure_key, _ in carpet._FAILURE_PATTERNS:
            referenced.add('fake_player_manager.error.failure.' + failure_key)
        referenced.add('fake_player_manager.help.summary')

        missing = sorted(key for key in referenced if key not in self.en)
        self.assertEqual(missing, [], 'missing translations: {}'.format(missing))

    def test_no_key_uses_braces_by_accident(self):
        for key, value in self.en.items():
            if isinstance(value, str) and '{' in value:
                self.assertRegex(value, r'\{\d+\}', key)


class CommandTreeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = make_temp_dir()
        self.server, self.manager = make_manager(self.tmp)
        register_commands(self.server, self.manager)

    def tearDown(self):
        self.manager.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    @staticmethod
    def literal_name(node):
        literals = getattr(node, 'literals', None)
        return next(iter(literals)) if literals else None

    @staticmethod
    def argument_name(node):
        return getattr(node, '_ArgumentNode__name', None)

    def children(self, node):
        return {self.literal_name(child): child for child in node.get_children() if self.literal_name(child)}

    def test_root(self):
        self.assertEqual(self.server.root.literals, {'!!fpm'})

    def test_every_subcommand_is_registered(self):
        expected = {
            'help', 'list', 'info', 'spawn', 'kill', 'respawn', 'remove',
            'use', 'attack', 'do', 'move', 'look', 'turn', 'goto', 'face',
            'dimension', 'gamemode', 'hotbar', 'shadow', 'note', 'auto', 'reload',
            'group', 'display',
        }
        self.assertEqual(set(self.children(self.server.root)), expected)

    def test_display_subcommands(self):
        display = self.children(self.server.root)['display']
        self.assertEqual(set(self.children(display)), {'player', 'group', 'member'})
        for kind in ('player', 'group', 'member'):
            node = self.children(display)[kind]
            self.assertTrue(node.get_children(), kind)
        player_name = self.children(display)['player'].get_children()[0]
        self.assertEqual(self.argument_name(player_name), 'name')
        display_name = player_name.get_children()[0]
        self.assertEqual(type(display_name).__name__, 'GreedyText')
        self.assertEqual(self.argument_name(display_name), 'display_name')

    def test_group_subcommands(self):
        group = self.children(self.server.root)['group']
        self.assertEqual(
            set(self.children(group)),
            {'list', 'create', 'delete', 'show', 'info', 'add', 'remove', 'start', 'stop', 'action'},
        )
        action = self.children(group)['action']
        self.assertEqual(set(self.children(action)), {'list', 'add', 'remove', 'clear'})
        group_arg = self.children(action)['add'].get_children()[0]
        self.assertEqual(self.argument_name(group_arg), 'group')
        actions = {self.literal_name(child) for child in group_arg.get_children()}
        self.assertIn('use', actions)
        self.assertIn('attack', actions)
        self.assertIn('sneak', actions)

    def test_spawn_accepts_a_name_and_options(self):
        spawn = self.children(self.server.root)['spawn']
        name_node = spawn.get_children()[0]
        self.assertEqual(self.argument_name(name_node), 'name')
        options = name_node.get_children()[0]
        self.assertEqual(type(options).__name__, 'GreedyText')
        self.assertEqual(self.argument_name(options), 'options')

    def test_use_and_attack_share_the_same_shape(self):
        children = self.children(self.server.root)
        for action in ('use', 'attack'):
            name_node = children[action].get_children()[0]
            self.assertEqual(self.argument_name(name_node), 'name')
            modes = self.children(name_node)
            self.assertEqual(set(modes), {'once', 'continuous'})
            self.assertEqual(set(self.children(modes['continuous'])), {'interval'})

    def test_group_action_accepts_interval_and_delay(self):
        source = FakeSource()
        executions = list(
            self.server.root._entry_execute(
                source, '!!fpm group action add farm use continuous interval 20 delay 1'
            )
        )
        self.assertEqual(len(executions), 1)
        context = executions[0].context
        self.assertEqual(context.get('group'), 'farm')
        self.assertEqual(context.get('ticks'), 20)
        self.assertEqual(context.get('seconds'), 1.0)

    def test_control_subcommands_take_a_name(self):
        children = self.children(self.server.root)
        for action in ('do', 'move', 'look', 'turn', 'goto', 'face', 'dimension',
                       'gamemode', 'hotbar', 'shadow', 'note', 'auto'):
            name_node = children[action].get_children()[0]
            self.assertEqual(self.argument_name(name_node), 'name', action)


class SpawnOptionsTests(unittest.TestCase):
    def test_empty_options(self):
        self.assertEqual(parse_spawn_options(''), ({}, None))
        self.assertEqual(parse_spawn_options('   '), ({}, None))

    def test_gamemode_and_dimension(self):
        self.assertEqual(parse_spawn_options('gamemode creative'), ({'gamemode': 'creative'}, None))
        self.assertEqual(
            parse_spawn_options('gamemode CREATIVE dimension nether'),
            ({'gamemode': 'creative', 'dimension': 'nether'}, None),
        )

    def test_position_and_facing(self):
        parsed, error = parse_spawn_options('at 0 64 -8.5 facing 90 0')
        self.assertIsNone(error)
        self.assertEqual(parsed, {'position': (0.0, 64.0, -8.5), 'facing': (90.0, 0.0)})

    def test_short_flags(self):
        parsed, error = parse_spawn_options('gm survival dim the_nether pos 1 2 3 face 0 0')
        self.assertIsNone(error)
        self.assertEqual(parsed['gamemode'], 'survival')
        self.assertEqual(parsed['dimension'], 'the_nether')
        self.assertEqual(parsed['position'], (1.0, 2.0, 3.0))
        self.assertEqual(parsed['facing'], (0.0, 0.0))

    def test_unknown_option(self):
        parsed, error = parse_spawn_options('flying yes')
        self.assertEqual(parsed, {})
        self.assertEqual(error, ('fake_player_manager.error.option_unknown', ('flying',)))

    def test_duplicate_option(self):
        _, error = parse_spawn_options('gm creative gamemode survival')
        self.assertEqual(error, ('fake_player_manager.error.duplicate_option', ('gamemode',)))

    def test_missing_values(self):
        _, error = parse_spawn_options('at 1 2')
        self.assertEqual(error, ('fake_player_manager.error.option_missing_value', ('at', 3)))
        _, error = parse_spawn_options('dim')
        self.assertEqual(error, ('fake_player_manager.error.option_missing_value', ('dim', 1)))

    def test_invalid_number(self):
        _, error = parse_spawn_options('at 1 2 north')
        self.assertEqual(error, ('fake_player_manager.error.invalid_number', ('north',)))


if __name__ == '__main__':
    unittest.main()
