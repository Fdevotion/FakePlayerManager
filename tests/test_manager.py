import shutil
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from support import FakeSource, make_info, make_manager, make_temp_dir  # noqa: E402


class ManagerTestCase(unittest.TestCase):
    overrides = None

    def setUp(self):
        self.tmp = make_temp_dir()
        self.server, self.manager = make_manager(self.tmp, self.overrides)
        self.source = FakeSource()

    def tearDown(self):
        self.manager.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ------------------------------------------------------------ helpers
    def spawn_and_join(self, name='Steve'):
        self.assertTrue(self.manager.spawn(self.source, name))
        self.manager.on_player_joined(name)
        self.assertTrue(self.manager.is_online(name))

    def messages(self):
        return self.source.joined()


class SpawnTests(ManagerTestCase):
    def test_spawn_sends_carpet_command(self):
        self.assertTrue(self.manager.spawn(self.source, 'Steve', gamemode='creative', position=(0, 64, 0)))
        self.assertEqual(
            self.server.commands,
            ['player Steve spawn at 0 64 0 facing 0 0 in overworld in creative'],
        )
        self.assertIn('fake_player_manager.reply.spawn.requested', self.messages())
        self.assertEqual(self.manager.store.get('Steve').gamemode, 'creative')

    def test_join_confirms_spawn(self):
        self.spawn_and_join()
        self.assertIn('fake_player_manager.reply.spawn.success', self.messages())
        self.assertEqual(len(self.manager.store), 1)
        self.assertEqual(self.manager.online_count(), 1)

    def test_spawn_respects_limit(self):
        self.manager.config.max_fake_players = 1
        self.assertTrue(self.manager.spawn(self.source, 'Steve'))
        self.assertFalse(self.manager.spawn(self.source, 'Alex'))
        self.assertIn('fake_player_manager.error.limit_reached', self.messages())
        self.assertEqual(len(self.server.commands), 1)

    def test_spawn_rejects_invalid_name(self):
        self.assertFalse(self.manager.spawn(self.source, 'bad name'))
        self.assertIn('fake_player_manager.error.invalid_name', self.messages())
        self.assertEqual(self.server.commands, [])

    def test_spawn_rejects_invalid_gamemode(self):
        self.assertFalse(self.manager.spawn(self.source, 'Steve', gamemode='flying'))
        self.assertIn('fake_player_manager.error.invalid_gamemode', self.messages())

    def test_server_not_running(self):
        self.server.running = False
        self.assertFalse(self.manager.spawn(self.source, 'Steve'))
        self.assertIn('fake_player_manager.error.server_not_running', self.messages())

    def test_carpet_failure_removes_new_record(self):
        self.manager.spawn(self.source, 'Alex')
        self.manager.on_info(make_info('Player Alex is already logged on'))
        self.assertIsNone(self.manager.store.get('Alex'))
        self.assertIn('fake_player_manager.error.failure.already_logged_on', self.messages())

    def test_carpet_failure_keeps_existing_record(self):
        self.manager.spawn(self.source, 'Steve', gamemode='creative')
        self.manager.on_player_joined('Steve')
        self.manager.kill(self.source, 'Steve')
        self.manager.on_info(make_info('Only fake players can be moved or killed'))
        self.assertIsNotNone(self.manager.store.get('Steve'))
        self.assertIn('fake_player_manager.error.failure.not_fake_player', self.messages())

    def test_info_join_line_confirms_spawn(self):
        self.assertTrue(self.manager.spawn(self.source, 'SmokeBot'))
        self.manager.on_info(make_info('SmokeBot[local] logged in with entity id 13 at (0.5, 64.0, 0.5)'))
        self.assertTrue(self.manager.is_online('SmokeBot'))
        self.assertIn('fake_player_manager.reply.spawn.success', self.messages())

    def test_info_left_line_confirms_kill(self):
        self.spawn_and_join('SmokeBot')
        self.manager.kill(self.source, 'SmokeBot')
        self.manager.on_info(make_info('SmokeBot lost connection: Killed'))
        self.assertIsNone(self.manager.store.get('SmokeBot'))
        self.assertIn('fake_player_manager.reply.kill.success', self.messages())

    def test_spawn_in_other_dimension_needs_position(self):
        self.assertFalse(self.manager.spawn(self.source, 'Steve', dimension='the_nether'))
        self.assertIn('fake_player_manager.error.dimension_requires_position', self.messages())
        self.assertIsNone(self.manager.store.get('Steve'))
        self.assertEqual(self.server.commands, [])

    def test_facing_without_position_is_rejected(self):
        self.assertFalse(self.manager.spawn(self.source, 'Steve', facing=(90, 0)))
        self.assertIn('fake_player_manager.error.facing_requires_position', self.messages())


class KillRespawnTests(ManagerTestCase):
    def test_kill_then_confirm(self):
        self.spawn_and_join()
        self.assertTrue(self.manager.kill(self.source, 'Steve'))
        self.assertEqual(self.server.commands[-1], 'player Steve kill')
        self.manager.on_player_left('Steve')
        self.assertIsNone(self.manager.store.get('Steve'))
        self.assertFalse(self.manager.is_online('Steve'))
        self.assertIn('fake_player_manager.reply.kill.success', self.messages())

    def test_kill_offline_is_rejected(self):
        self.manager.spawn(self.source, 'Steve')
        self.assertFalse(self.manager.kill(self.source, 'Steve'))
        self.assertIn('fake_player_manager.error.not_online', self.messages())

    def test_kill_all(self):
        self.spawn_and_join('Steve')
        self.spawn_and_join('Alex')
        self.assertEqual(self.manager.kill_all(self.source), 2)
        self.assertEqual(len(self.manager.store), 0)
        self.assertEqual(len(self.server.commands), 4)

    def test_respawn_online_restarts_fake_player(self):
        self.spawn_and_join()
        self.assertTrue(self.manager.respawn(self.source, 'Steve'))
        self.assertEqual(self.server.commands[-1], 'player Steve kill')
        self.manager.on_player_left('Steve')
        self.assertEqual(self.server.commands[-1], 'player Steve spawn in survival')
        self.manager.on_player_joined('Steve')
        self.assertTrue(self.manager.is_online('Steve'))
        self.assertIn('fake_player_manager.reply.respawn.success', self.messages())

    def test_respawn_offline_spawns_directly(self):
        self.assertTrue(self.manager.spawn(self.source, 'Steve'))
        self.manager.on_player_joined('Steve')
        self.manager.on_player_left('Steve')
        self.assertTrue(self.manager.respawn(self.source, 'Steve'))
        self.assertEqual(self.server.commands[-1], 'player Steve spawn in survival')


class RemoveTests(ManagerTestCase):
    def test_remove_offline(self):
        self.manager.spawn(self.source, 'Steve')
        self.assertTrue(self.manager.remove(self.source, 'Steve'))
        self.assertEqual(len(self.manager.store), 0)
        self.assertIn('fake_player_manager.reply.remove.done', self.messages())

    def test_remove_online_is_rejected(self):
        self.spawn_and_join()
        self.assertFalse(self.manager.remove(self.source, 'Steve'))
        self.assertIn('fake_player_manager.error.online_remove', self.messages())
        self.assertEqual(len(self.manager.store), 1)

    def test_remove_unknown(self):
        self.assertFalse(self.manager.remove(self.source, 'Nobody'))
        self.assertIn('fake_player_manager.error.not_managed', self.messages())


class ControlTests(ManagerTestCase):
    def setUp(self):
        super().setUp()
        self.spawn_and_join()

    def test_simple_action(self):
        self.assertTrue(self.manager.action(self.source, 'Steve', 'jump'))
        self.assertEqual(self.server.commands[-1], 'player Steve jump')
        self.assertIn('fake_player_manager.reply.control.sent', self.messages())

    def test_unknown_action(self):
        self.assertFalse(self.manager.action(self.source, 'Steve', 'explode'))
        self.assertIn('fake_player_manager.error.unknown_action', self.messages())

    def test_use_attack(self):
        self.assertTrue(self.manager.use_attack(self.source, 'Steve', 'use', 'continuous', 4))
        self.assertEqual(self.server.commands[-1], 'player Steve use continuous interval 4')

    def test_interval_requires_continuous(self):
        self.assertFalse(self.manager.use_attack(self.source, 'Steve', 'use', None, 4))
        self.assertIn('fake_player_manager.error.interval_requires_continuous', self.messages())

    def test_interval_bounds(self):
        self.assertFalse(self.manager.use_attack(self.source, 'Steve', 'use', 'continuous', 0))
        self.assertIn('fake_player_manager.error.invalid_interval', self.messages())

    def test_move_and_look(self):
        self.assertTrue(self.manager.move(self.source, 'Steve', 'forward'))
        self.assertEqual(self.server.commands[-1], 'player Steve move forward')
        self.assertTrue(self.manager.look(self.source, 'Steve', direction='north'))
        self.assertEqual(self.server.commands[-1], 'player Steve look north')
        self.assertTrue(self.manager.look(self.source, 'Steve', yaw=90, pitch=0))
        self.assertEqual(self.server.commands[-1], 'player Steve look 90 0')

    def test_look_requires_arguments(self):
        self.assertFalse(self.manager.look(self.source, 'Steve'))
        self.assertIn('fake_player_manager.error.look_arguments', self.messages())

    def test_goto_face_turn(self):
        self.assertTrue(self.manager.goto(self.source, 'Steve', (10, 64, -5)))
        self.assertEqual(self.server.commands[-1], 'player Steve at 10 64 -5')
        self.assertTrue(self.manager.face(self.source, 'Steve', (90, 0)))
        self.assertEqual(self.server.commands[-1], 'player Steve facing 90 0')
        self.assertTrue(self.manager.turn(self.source, 'Steve', 45))
        self.assertEqual(self.server.commands[-1], 'player Steve turn 45')
        self.assertEqual(self.manager.store.get('Steve').position, (10, 64, -5))

    def test_dimension_restarts_fake_player(self):
        self.manager.goto(self.source, 'Steve', (10, 64, -5))
        self.assertTrue(self.manager.set_dimension(self.source, 'Steve', 'nether'))
        self.assertEqual(self.manager.store.get('Steve').dimension, 'the_nether')
        self.assertEqual(self.server.commands[-1], 'player Steve kill')
        self.assertIn('fake_player_manager.reply.restart.requested', self.messages())
        self.manager.on_player_left('Steve')
        self.assertEqual(
            self.server.commands[-1],
            'player Steve spawn at 10 64 -5 facing 0 0 in the_nether in survival',
        )
        self.manager.on_player_joined('Steve')
        self.assertIn('fake_player_manager.reply.respawn.success', self.messages())

    def test_dimension_needs_saved_position(self):
        self.assertFalse(self.manager.set_dimension(self.source, 'Steve', 'nether'))
        self.assertIn('fake_player_manager.error.dimension_requires_position', self.messages())
        self.assertEqual(self.manager.store.get('Steve').dimension, 'overworld')

    def test_gamemode_restarts_fake_player(self):
        self.assertTrue(self.manager.set_gamemode(self.source, 'Steve', 'Creative'))
        self.assertEqual(self.manager.store.get('Steve').gamemode, 'creative')
        self.assertEqual(self.server.commands[-1], 'player Steve kill')
        self.manager.on_player_left('Steve')
        self.assertEqual(self.server.commands[-1], 'player Steve spawn in creative')

    def test_hotbar_and_shadow(self):
        self.assertTrue(self.manager.hotbar(self.source, 'Steve', 3))
        self.assertEqual(self.server.commands[-1], 'player Steve hotbar 3')
        self.assertFalse(self.manager.hotbar(self.source, 'Steve', 9))
        self.assertIn('fake_player_manager.error.invalid_slot', self.messages())
        self.assertTrue(self.manager.shadow(self.source, 'Steve', 'Alex'))
        self.assertEqual(self.server.commands[-1], 'player Steve shadow Alex')
        self.assertFalse(self.manager.shadow(self.source, 'Steve', 'steve'))
        self.assertIn('fake_player_manager.error.shadow_self', self.messages())

    def test_note_and_auto(self):
        self.assertTrue(self.manager.set_note(self.source, 'Steve', '  farm  '))
        self.assertEqual(self.manager.store.get('Steve').note, 'farm')
        self.assertTrue(self.manager.set_auto_respawn(self.source, 'Steve', False))
        self.assertFalse(self.manager.store.get('Steve').auto_respawn)
        self.assertIn('fake_player_manager.reply.auto.off', self.messages())

    def test_control_without_reply(self):
        self.manager.config.reply_control_commands = False
        before = len(self.source.messages)
        self.assertTrue(self.manager.action(self.source, 'Steve', 'jump'))
        self.assertEqual(len(self.source.messages), before)


class AutoSpawnTests(ManagerTestCase):
    overrides = {'behavior': {'auto_spawn_on_server_startup': True, 'auto_spawn_delay_seconds': 0.01}}

    def test_auto_spawn_spawns_saved_players(self):
        self.manager.spawn(self.source, 'Steve')
        self.manager.on_player_joined('Steve')
        self.manager.on_player_left('Steve')
        self.server.commands.clear()
        self.manager.start_auto_spawn()
        deadline = time.time() + 3
        while time.time() < deadline and not self.server.commands:
            time.sleep(0.02)
        self.assertEqual(self.server.commands, ['player Steve spawn in survival'])
        self.manager.on_player_joined('Steve')
        self.assertTrue(self.manager.is_online('Steve'))


class LifecycleTests(ManagerTestCase):
    def test_server_stop_clears_online_state(self):
        self.spawn_and_join()
        self.manager.on_server_stop()
        self.assertFalse(self.manager.is_online('Steve'))
        self.assertEqual(len(self.manager.store), 1)

    def test_close_cancels_pending(self):
        self.manager.spawn(self.source, 'Steve')
        self.manager.close()
        self.assertEqual(self.manager._pending, {})


if __name__ == '__main__':
    unittest.main()
