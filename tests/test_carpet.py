import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from support import make_info  # noqa: E402,F401  (keeps sys.path bootstrap in one place)
from fake_player_manager import carpet  # noqa: E402
from fake_player_manager.models import FakePlayerRecord  # noqa: E402


class NumberTests(unittest.TestCase):
    def test_integer_values_have_no_decimal_point(self):
        self.assertEqual(carpet.num(64.0), '64')
        self.assertEqual(carpet.num(-3.0), '-3')

    def test_fractions_are_trimmed(self):
        self.assertEqual(carpet.num(64.5), '64.5')
        self.assertEqual(carpet.num(90.25), '90.25')
        self.assertEqual(carpet.num(0.001), '0.001')

    def test_username_quoting(self):
        self.assertEqual(carpet.username('Steve'), 'Steve')
        self.assertEqual(carpet.username('bot_1'), 'bot_1')
        self.assertEqual(carpet.username('bad name'), '"bad name"')


class SpawnCommandTests(unittest.TestCase):
    def test_plain_spawn(self):
        record = FakePlayerRecord(name='Steve')
        self.assertEqual(carpet.build_spawn(record), 'player Steve spawn in survival')

    def test_spawn_with_gamemode_but_no_position(self):
        record = FakePlayerRecord(name='Steve', gamemode='creative')
        self.assertEqual(carpet.build_spawn(record), 'player Steve spawn in creative')

    def test_spawn_with_every_option(self):
        record = FakePlayerRecord(
            name='Steve',
            dimension='the_nether',
            gamemode='creative',
            position=(0.0, 64.0, -8.5),
            facing=(90.0, 0.0),
        )
        self.assertEqual(
            carpet.build_spawn(record),
            'player Steve spawn at 0 64 -8.5 facing 90 0 in the_nether in creative',
        )

    def test_dimension_without_position_is_rejected(self):
        record = FakePlayerRecord(name='Steve', dimension='the_end')
        with self.assertRaises(ValueError):
            carpet.build_spawn(record)

    def test_facing_defaults_when_position_is_given(self):
        record = FakePlayerRecord(name='Steve', position=(0.0, 64.0, 0.0))
        self.assertEqual(
            carpet.build_spawn(record),
            'player Steve spawn at 0 64 0 facing 0 0 in overworld in survival',
        )


class ActionCommandTests(unittest.TestCase):
    def test_simple_actions(self):
        self.assertEqual(carpet.build_action('Steve', 'jump'), 'player Steve jump')
        self.assertEqual(carpet.build_action('Steve', 'swapHands'), 'player Steve swapHands')
        with self.assertRaises(ValueError):
            carpet.build_action('Steve', 'explode')

    def test_use_and_attack(self):
        self.assertEqual(carpet.build_use_attack('Steve', 'use'), 'player Steve use')
        self.assertEqual(carpet.build_use_attack('Steve', 'attack', 'once'), 'player Steve attack once')
        self.assertEqual(
            carpet.build_use_attack('Steve', 'use', 'continuous', 4),
            'player Steve use continuous interval 4',
        )

    def test_kill_and_control(self):
        self.assertEqual(carpet.build_kill('Steve'), 'player Steve kill')
        self.assertEqual(carpet.build_move('Steve', 'forward'), 'player Steve move forward')
        self.assertEqual(carpet.build_look('Steve', direction='east'), 'player Steve look east')
        self.assertEqual(carpet.build_look('Steve', yaw=90.0, pitch=-10.5), 'player Steve look 90 -10.5')
        self.assertEqual(carpet.build_turn('Steve', 45.0), 'player Steve turn 45')
        self.assertEqual(carpet.build_goto('Steve', (1.0, 2.0, 3.5)), 'player Steve at 1 2 3.5')
        self.assertEqual(carpet.build_face('Steve', (0.0, 0.0)), 'player Steve facing 0 0')
        self.assertEqual(carpet.build_hotbar('Steve', 3), 'player Steve hotbar 3')
        self.assertEqual(carpet.build_shadow('Steve', 'Alex'), 'player Steve shadow Alex')


class ConnectionDetectionTests(unittest.TestCase):
    def test_join_line(self):
        event = carpet.parse_connection('SmokeBot[local] logged in with entity id 13 at (0.5, 64.0, 0.5)')
        self.assertEqual(event, carpet.ConnectionEvent('SmokeBot', 'joined'))

    def test_leave_line(self):
        event = carpet.parse_connection('A4 lost connection: Killed')
        self.assertEqual(event, carpet.ConnectionEvent('A4', 'left'))

    def test_formatting_codes_are_ignored(self):
        event = carpet.parse_connection('§eSmokeBot[local] logged in with entity id 7')
        self.assertEqual(event, carpet.ConnectionEvent('SmokeBot', 'joined'))

    def test_unrelated_lines(self):
        self.assertIsNone(carpet.parse_connection('Steve joined the game'))
        self.assertIsNone(carpet.parse_connection(''))


class FailureDetectionTests(unittest.TestCase):
    def test_detects_every_carpet_failure(self):
        cases = {
            'Player Steve is already logged on': ('already_logged_on', 'Steve'),
            'Player Steve is currently logging on': ('logging_on', 'Steve'),
            'Player name: Steve is too long': ('name_too_long', 'Steve'),
            'Player Steve is banned on this server': ('banned', 'Steve'),
            'Player Steve cannot be placed outside of the world': ('outside_world', 'Steve'),
            "Player Steve doesn't exist and cannot spawn in online mode": (
                'offline_spawn_disabled',
                'Steve',
            ),
            'Only fake players can be moved or killed': ('not_fake_player', None),
            'Can only manipulate existing players': ('not_existing', None),
            'Cannot shadow fake players': ('cannot_shadow', None),
            'Incorrect argument for command': ('invalid_grammar', None),
            "Unknown dimension 'minecraft:creative'": ('unknown_dimension', None),
        }
        for line, expected in cases.items():
            with self.subTest(line=line):
                failure = carpet.detect_failure(line)
                self.assertIsNotNone(failure)
                self.assertEqual((failure.key, failure.name), expected)

    def test_formatting_codes_are_stripped(self):
        failure = carpet.detect_failure('§cPlayer §fSteve§c is already logged on')
        self.assertIsNotNone(failure)
        self.assertEqual(failure.name, 'Steve')

    def test_unrelated_lines_are_ignored(self):
        self.assertIsNone(carpet.detect_failure('Steve joined the game'))
        self.assertIsNone(carpet.detect_failure(''))
        self.assertIsNone(carpet.detect_failure(None))


if __name__ == '__main__':
    unittest.main()
