import json
import shutil
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from support import FakeSource, make_temp_dir, make_manager  # noqa: E402

from fake_player_manager import ui  # noqa: E402
from fake_player_manager.models import (  # noqa: E402
    FakePlayerRecord,
    GroupAction,
    GroupMember,
    GroupRecord,
)
from fake_player_manager.store import GroupStore  # noqa: E402


def wait_for(predicate, timeout=2.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False


def as_json(component) -> str:
    if hasattr(component, 'to_json_object'):
        return json.dumps(component.to_json_object(), ensure_ascii=False)
    return json.dumps(component, ensure_ascii=False)


class ModelTests(unittest.TestCase):
    def test_group_record_round_trip(self):
        record = GroupRecord(
            name='farm',
            members=[
                GroupMember('FarmA', 'the_nether', 'creative', (1.5, 64.0, -3.0), (90.0, 0.0)),
                GroupMember('FarmB'),
            ],
            actions=[GroupAction('use', 'continuous', 20, 1.5)],
        )
        restored = GroupRecord.from_dict(record.to_dict())
        self.assertEqual(restored.name, 'farm')
        self.assertEqual(len(restored.members), 2)
        self.assertEqual(restored.members[0].position, (1.5, 64.0, -3.0))
        self.assertEqual(restored.members[0].facing, (90.0, 0.0))
        self.assertEqual(restored.actions[0].to_dict(), record.actions[0].to_dict())
        self.assertIs(restored.member('farma'), restored.members[0])

    def test_member_to_record_keeps_spawn_snapshot(self):
        member = GroupMember('FarmA', 'the_end', 'survival', (0.5, 70.0, 0.5))
        record = member.to_record()
        self.assertEqual(record.name, 'FarmA')
        self.assertEqual(record.dimension, 'the_end')
        self.assertEqual(record.position, (0.5, 70.0, 0.5))
        self.assertTrue(record.auto_respawn)


class GroupStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = make_temp_dir()
        self.server, self.manager = make_manager(self.tmp)

    def tearDown(self):
        self.manager.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_groups_are_persisted(self):
        store = GroupStore(self.server)
        store.load()
        store.add(GroupRecord('farm', members=[GroupMember('FarmA')], actions=[GroupAction('use')]))
        store.save()

        reloaded = GroupStore(self.server)
        reloaded.load()
        self.assertEqual(reloaded.names(), ['farm'])
        self.assertEqual(reloaded.get('FARM').members[0].name, 'FarmA')
        self.assertIn('farm', reloaded)


class GroupManagerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = make_temp_dir()
        self.server, self.manager = make_manager(self.tmp)
        self.source = FakeSource()

    def tearDown(self):
        self.manager.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def make_farm(self, actions=()):
        self.assertTrue(self.manager.group_create(self.source, 'farm'))
        self.assertTrue(
            self.manager.group_add_member(
                self.source, 'farm', 'FarmA', position=(10.0, 64.0, 5.0), facing=(90.0, 0.0)
            )
        )
        self.assertTrue(
            self.manager.group_add_member(
                self.source, 'farm', 'FarmB', position=(20.0, 64.0, 5.0), facing=(0.0, 0.0)
            )
        )
        for action in actions:
            self.assertTrue(
                self.manager.group_add_action(
                    self.source,
                    'farm',
                    action.action,
                    action.mode,
                    action.interval,
                    action.delay_seconds,
                )
            )

    def test_create_rules(self):
        self.assertTrue(self.manager.group_create(self.source, 'farm'))
        self.assertFalse(self.manager.group_create(self.source, 'farm'))
        self.assertFalse(self.manager.group_create(self.source, 'bad name'))
        self.assertIn('error.group_exists', self.source.joined())
        self.assertIn('error.group_invalid_name', self.source.joined())

    def test_add_member_needs_position_for_other_dimensions(self):
        self.manager.group_create(self.source, 'farm')
        self.assertTrue(self.manager.group_add_member(self.source, 'farm', 'FarmA'))
        self.assertFalse(
            self.manager.group_add_member(self.source, 'farm', 'FarmB', dimension='the_nether')
        )
        self.assertIn('error.dimension_requires_position', self.source.joined())
        self.assertEqual(len(self.manager.groups.get('farm').members), 1)

    def test_start_spawns_every_member_at_its_snapshot(self):
        self.make_farm()
        self.assertTrue(self.manager.group_start(self.source, 'farm'))
        self.assertEqual(
            self.server.commands,
            [
                'player FarmA spawn at 10 64 5 facing 90 0 in overworld in survival',
                'player FarmB spawn at 20 64 5 facing 0 0 in overworld in survival',
            ],
        )
        self.assertIn('FarmA', self.manager.store)
        self.assertIn('FarmB', self.manager.store)

        self.manager.handle_joined('FarmA')
        self.assertTrue(self.manager.is_online('FarmA'))
        self.assertFalse(self.manager.is_online('FarmB'))

    def test_start_refuses_when_no_member(self):
        self.manager.group_create(self.source, 'farm')
        self.assertFalse(self.manager.group_start(self.source, 'farm'))
        self.assertIn('error.group_empty', self.source.joined())

    def test_group_actions_run_when_a_member_joins(self):
        self.make_farm([GroupAction('use', 'continuous', 20, 0.0)])
        self.manager.group_start(self.source, 'farm')
        self.server.commands.clear()

        self.manager.handle_joined('FarmA')
        self.assertTrue(
            wait_for(lambda: 'player FarmA use continuous interval 20' in self.server.commands),
            self.server.commands,
        )
        self.assertNotIn('player FarmB use continuous interval 20', self.server.commands)

    def test_group_actions_include_simple_actions(self):
        self.make_farm([GroupAction('sneak', 'once', 20, 0.0)])
        self.manager.group_start(self.source, 'farm')
        self.manager.handle_joined('FarmB')
        self.assertTrue(wait_for(lambda: 'player FarmB sneak' in self.server.commands), self.server.commands)

    def test_action_validation(self):
        self.manager.group_create(self.source, 'farm')
        self.assertFalse(self.manager.group_add_action(self.source, 'farm', 'explode'))
        self.assertFalse(
            self.manager.group_add_action(self.source, 'farm', 'use', 'sometimes')
        )
        self.assertFalse(
            self.manager.group_add_action(self.source, 'farm', 'use', 'continuous', 0)
        )
        self.assertFalse(self.manager.group_add_action(self.source, 'farm', 'use', 'once', None, -1))
        self.assertIn('error.invalid_delay', self.source.joined())
        self.assertFalse(self.manager.group_add_action(self.source, 'missing', 'use'))

    def test_stop_kills_and_forgets_online_members(self):
        self.make_farm()
        self.manager.group_start(self.source, 'farm')
        self.manager.handle_joined('FarmA')
        self.manager.handle_joined('FarmB')
        self.server.commands.clear()

        self.assertEqual(self.manager.group_stop(self.source, 'farm'), 2)
        self.assertEqual(
            sorted(self.server.commands),
            ['player FarmA kill', 'player FarmB kill'],
        )
        self.assertNotIn('FarmA', self.manager.store)
        self.assertNotIn('FarmB', self.manager.store)
        self.assertFalse(self.manager.is_online('FarmA'))

    def test_delete_refuses_while_members_are_online(self):
        self.make_farm()
        self.manager.group_start(self.source, 'farm')
        self.manager.handle_joined('FarmA')
        self.assertFalse(self.manager.group_delete(self.source, 'farm'))
        self.assertIn('error.group_has_online', self.source.joined())

        self.manager.handle_left('FarmA')
        self.assertTrue(self.manager.group_delete(self.source, 'farm'))
        self.assertIsNone(self.manager.groups.get('farm'))

    def test_action_remove_and_clear(self):
        self.make_farm([GroupAction('use'), GroupAction('sneak')])
        self.assertTrue(self.manager.group_remove_action(self.source, 'farm', 1))
        self.assertEqual([action.action for action in self.manager.groups.get('farm').actions], ['sneak'])
        self.assertFalse(self.manager.group_remove_action(self.source, 'farm', 5))
        self.assertTrue(self.manager.group_clear_actions(self.source, 'farm'))
        self.assertEqual(self.manager.groups.get('farm').actions, [])


class ButtonTests(unittest.TestCase):
    def setUp(self):
        self.tmp = make_temp_dir()
        self.server, self.manager = make_manager(self.tmp)
        self.source = FakeSource()

    def tearDown(self):
        self.manager.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_panel_has_clickable_buttons(self):
        ui.render_panel(self.server, self.manager, self.source)
        payload = as_json(self.source.raw_messages[-1])
        self.assertIn('clickEvent', payload)
        self.assertIn('run_command', payload)
        self.assertIn('!!fpm group list', payload)

    def test_list_rows_carry_actions(self):
        self.manager.store.add(FakePlayerRecord('SmokeBot'))
        ui.render_list(self.server, self.manager, self.source)
        joined = '\n'.join(as_json(message) for message in self.source.raw_messages)
        self.assertIn('!!fpm spawn SmokeBot', joined)
        self.assertIn('!!fpm remove SmokeBot', joined)
        self.assertIn('!!fpm info SmokeBot', joined)
        self.assertIn('run_command', joined)

        self.manager.handle_joined('SmokeBot')
        self.source.raw_messages.clear()
        ui.render_list(self.server, self.manager, self.source)
        joined = '\n'.join(as_json(message) for message in self.source.raw_messages)
        self.assertIn('!!fpm kill SmokeBot', joined)
        self.assertIn('!!fpm respawn SmokeBot', joined)

    def test_group_panel_buttons(self):
        self.manager.group_create(self.source, 'farm')
        self.manager.group_add_member(self.source, 'farm', 'FarmA', position=(1.0, 64.0, 2.0))
        self.manager.group_add_action(self.source, 'farm', 'use', 'continuous', 20, 1.0)
        self.source.raw_messages.clear()

        ui.render_group(self.server, self.manager, self.source, 'farm')
        joined = '\n'.join(as_json(message) for message in self.source.raw_messages)
        self.assertIn('!!fpm group start farm', joined)
        self.assertIn('!!fpm group stop farm', joined)
        self.assertIn('!!fpm group action add farm', joined)
        self.assertIn('!!fpm group remove farm FarmA', joined)
        self.assertIn('clickEvent', joined)

    def test_group_list_has_start_button(self):
        self.manager.group_create(self.source, 'farm')
        self.source.raw_messages.clear()
        ui.render_group_list(self.server, self.manager, self.source)
        joined = '\n'.join(as_json(message) for message in self.source.raw_messages)
        self.assertIn('!!fpm group start farm', joined)
        self.assertIn('!!fpm group show farm', joined)


if __name__ == '__main__':
    unittest.main()
