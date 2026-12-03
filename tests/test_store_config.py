import json
import os
import shutil
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from support import FakeServer, make_temp_dir  # noqa: E402
from fake_player_manager.config import DEFAULT_CONFIG, Config  # noqa: E402
from fake_player_manager.models import FakePlayerRecord  # noqa: E402
from fake_player_manager.store import PlayerStore  # noqa: E402


class ConfigTests(unittest.TestCase):
    def test_defaults(self):
        config = Config({})
        self.assertEqual(config.max_fake_players, 20)
        self.assertEqual(config.permission_levels,
                         {'list': 0, 'spawn': 2, 'control': 2, 'remove': 2, 'reload': 3,
                          'group': 2, 'group_delete': 3})
        self.assertEqual(config.max_groups, 20)
        self.assertEqual(config.max_group_members, 16)
        self.assertEqual(config.max_group_actions, 8)
        self.assertTrue(config.is_valid_group_name('farm-1'))
        self.assertFalse(config.is_valid_group_name('bad group'))
        self.assertAlmostEqual(config.group_action_default_delay, 1.0)
        self.assertEqual(config.default_dimension, 'overworld')
        self.assertEqual(config.default_gamemode, 'survival')
        self.assertTrue(config.default_auto_respawn)
        self.assertAlmostEqual(config.spawn_timeout, 8.0)
        self.assertAlmostEqual(config.control_timeout, 5.0)
        self.assertTrue(config.auto_spawn_on_server_startup)

    def test_permissions_are_clamped(self):
        config = Config({'permission_levels': {'spawn': 99, 'list': -3, 'reload': 'admin'}})
        self.assertEqual(config.permission('spawn'), 4)
        self.assertEqual(config.permission('list'), 0)
        self.assertEqual(config.permission('reload'), 3)
        self.assertEqual(config.permission('unknown'), 2)

    def test_numeric_limits_fall_back(self):
        config = Config({'limits': {'max_fake_players': 0}})
        self.assertEqual(config.max_fake_players, 20)
        self.assertEqual(Config({'limits': {'max_fake_players': 500}}).max_fake_players, 200)

    def test_broken_name_pattern_falls_back(self):
        config = Config({'limits': {'name_pattern': '['}})
        self.assertTrue(config.is_valid_name('Steve'))
        self.assertFalse(config.is_valid_name('bad name'))

    def test_defaults_are_validated(self):
        config = Config({'defaults': {'dimension': 'nether', 'gamemode': 'flying'}})
        self.assertEqual(config.normalize_dimension(config.default_dimension), 'the_nether')
        self.assertEqual(config.default_gamemode, 'survival')

    def test_dimension_normalisation(self):
        config = Config({})
        self.assertEqual(config.normalize_dimension('minecraft:the_nether'), 'the_nether')
        self.assertEqual(config.normalize_dimension('Nether'), 'the_nether')
        self.assertEqual(config.normalize_dimension('end'), 'the_end')
        self.assertEqual(config.normalize_dimension(' overworld '), 'overworld')

    def test_timeouts_must_be_positive(self):
        config = Config({'timeouts': {'spawn_seconds': -1, 'control_seconds': 'abc'}})
        self.assertAlmostEqual(config.spawn_timeout, 8.0)
        self.assertAlmostEqual(config.control_timeout, 5.0)


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = make_temp_dir()
        self.server = FakeServer(self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_round_trip(self):
        store = PlayerStore(self.server)
        store.load()
        store.add(
            FakePlayerRecord(
                name='Steve',
                dimension='the_nether',
                gamemode='creative',
                position=(1.5, 64.0, -3.0),
                facing=(90.0, 0.0),
                auto_respawn=False,
                note='farm',
            )
        )
        reloaded = PlayerStore(self.server)
        reloaded.load()
        record = reloaded.get('steve')
        self.assertIsNotNone(record)
        self.assertEqual(record.name, 'Steve')
        self.assertEqual(record.dimension, 'the_nether')
        self.assertEqual(record.gamemode, 'creative')
        self.assertEqual(record.position, (1.5, 64.0, -3.0))
        self.assertEqual(record.facing, (90.0, 0.0))
        self.assertFalse(record.auto_respawn)
        self.assertEqual(record.note, 'farm')
        self.assertEqual(len(reloaded), 1)
        self.assertIn('STEVE', reloaded)

    def test_remove(self):
        store = PlayerStore(self.server)
        store.load()
        store.add(FakePlayerRecord(name='Alex'))
        self.assertIsNotNone(store.remove('alex'))
        self.assertIsNone(store.remove('alex'))
        self.assertEqual(len(store), 0)

    def test_legacy_bare_list_is_accepted(self):
        path = os.path.join(self.tmp, 'fake_players.json')
        with open(path, 'w', encoding='utf8') as file:
            json.dump([{'name': 'Steve'}], file)
        store = PlayerStore(self.server)
        store.load()
        self.assertEqual([record.name for record in store.all()], ['Steve'])

    def test_corrupted_file_is_backed_up(self):
        path = os.path.join(self.tmp, 'fake_players.json')
        with open(path, 'w', encoding='utf8') as file:
            file.write('{not json')
        store = PlayerStore(self.server)
        store.load()
        self.assertEqual(len(store), 0)
        self.assertTrue(os.path.isfile(path + '.broken'))


if __name__ == '__main__':
    unittest.main()
