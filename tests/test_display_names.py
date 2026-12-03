"""Tests for the editable display names of fake players, groups and members."""

import json
import shutil
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from support import FakeSource, make_temp_dir, make_manager  # noqa: E402

from fake_player_manager import ui  # noqa: E402
from fake_player_manager.models import (  # noqa: E402
    FakePlayerRecord,
    GroupMember,
    GroupRecord,
)

CN = '农场主'


def as_json(component) -> str:
    if hasattr(component, 'to_json_object'):
        return json.dumps(component.to_json_object(), ensure_ascii=False)
    return json.dumps(component, ensure_ascii=False)


class DisplayNameModelTests(unittest.TestCase):
    def test_record_label_falls_back_to_the_real_name(self):
        plain = FakePlayerRecord('FarmA')
        self.assertEqual(plain.label, 'FarmA')
        named = FakePlayerRecord('FarmA', display_name=CN)
        self.assertEqual(named.label, CN)

    def test_record_round_trip_keeps_the_display_name(self):
        restored = FakePlayerRecord.from_dict(FakePlayerRecord('FarmA', display_name=CN).to_dict())
        self.assertEqual(restored.display_name, CN)
        self.assertEqual(restored.label, CN)

    def test_member_to_record_copies_the_display_name(self):
        member = GroupMember('FarmA', display_name=CN)
        self.assertEqual(member.label, CN)
        self.assertEqual(member.to_record().display_name, CN)

    def test_group_round_trip_keeps_group_and_member_names(self):
        group = GroupRecord('farm', members=[GroupMember('FarmA', display_name=CN)], display_name='农场组')
        restored = GroupRecord.from_dict(group.to_dict())
        self.assertEqual(restored.label, '农场组')
        self.assertEqual(restored.members[0].label, CN)


class DisplayNameManagerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = make_temp_dir()
        self.server, self.manager = make_manager(self.tmp)
        self.source = FakeSource()
        self.manager.store.add(FakePlayerRecord('FarmA', position=(1.0, 64.0, 2.0)))
        self.manager.group_create(self.source, 'farm')
        self.manager.group_add_member(
            self.source, 'farm', 'FarmA', position=(1.0, 64.0, 2.0), facing=(0.0, 0.0)
        )
        self.source.messages.clear()

    def tearDown(self):
        self.manager.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_set_and_clear_a_display_name(self):
        self.assertTrue(self.manager.set_display_name(self.source, 'farma', CN))
        self.assertEqual(self.manager.store.get('FarmA').display_name, CN)
        self.assertIn('reply.display.saved', self.source.joined())

        self.assertTrue(self.manager.set_display_name(self.source, 'FarmA', ''))
        self.assertEqual(self.manager.store.get('FarmA').display_name, '')
        self.assertIn('reply.display.cleared', self.source.joined())

    def test_display_name_is_mirrored_into_group_members(self):
        self.assertTrue(self.manager.set_display_name(self.source, 'FarmA', CN))
        self.assertEqual(self.manager.groups.get('farm').member('FarmA').display_name, CN)

    def test_display_name_validation(self):
        self.assertFalse(self.manager.set_display_name(self.source, 'FarmA', 'x' * 33))
        self.assertIn('error.display_too_long', self.source.joined())

        self.source.messages.clear()
        self.assertFalse(self.manager.set_display_name(self.source, 'FarmA', 'bad\nname'))
        self.assertIn('error.display_invalid', self.source.joined())

        self.source.messages.clear()
        self.assertFalse(self.manager.set_display_name(self.source, 'Missing', CN))
        self.assertIn('error.not_managed', self.source.joined())

    def test_group_display_name(self):
        self.assertTrue(self.manager.set_group_display_name(self.source, 'farm', '农场组'))
        self.assertEqual(self.manager.groups.get('farm').label, '农场组')
        self.assertIn('reply.display.group_saved', self.source.joined())

        self.assertTrue(self.manager.set_group_display_name(self.source, 'farm', ''))
        self.assertIn('reply.display.group_cleared', self.source.joined())

    def test_member_display_name_updates_the_managed_record(self):
        self.assertTrue(self.manager.set_member_display_name(self.source, 'farm', 'FarmA', CN))
        self.assertEqual(self.manager.groups.get('farm').member('FarmA').display_name, CN)
        self.assertEqual(self.manager.store.get('FarmA').display_name, CN)
        self.assertIn('reply.display.member_saved', self.source.joined())

        self.assertTrue(self.manager.set_member_display_name(self.source, 'farm', 'FarmA', ''))
        self.assertEqual(self.manager.store.get('FarmA').display_name, '')
        self.assertIn('reply.display.member_cleared', self.source.joined())

    def test_member_display_name_errors(self):
        self.assertFalse(self.manager.set_member_display_name(self.source, 'missing', 'FarmA', CN))
        self.assertIn('error.group_not_found', self.source.joined())

        self.source.messages.clear()
        self.assertFalse(self.manager.set_member_display_name(self.source, 'farm', 'Missing', CN))
        self.assertIn('error.group_member_not_found', self.source.joined())


class DisplayNameUiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = make_temp_dir()
        self.server, self.manager = make_manager(self.tmp)
        self.source = FakeSource()

    def tearDown(self):
        self.manager.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_list_shows_the_display_name_next_to_the_real_name(self):
        self.manager.store.add(FakePlayerRecord('FarmA', display_name=CN))
        ui.render_list(self.server, self.manager, self.source)
        payload = '\n'.join(as_json(message) for message in self.source.raw_messages)
        self.assertIn(CN, payload)
        self.assertIn(' (FarmA)', payload)
        self.assertIn('!!fpm display player FarmA', payload)

    def test_info_shows_a_display_name_line_and_a_rename_button(self):
        self.manager.store.add(FakePlayerRecord('FarmA', display_name=CN))
        ui.render_info(self.server, self.manager, self.source, 'FarmA')
        joined = self.source.joined()
        self.assertIn('reply.info.display', joined)
        payload = '\n'.join(as_json(message) for message in self.source.raw_messages)
        self.assertIn('!!fpm display player FarmA', payload)

    def test_group_panel_shows_group_and_member_labels(self):
        self.manager.group_create(self.source, 'farm')
        self.manager.group_add_member(self.source, 'farm', 'FarmA', position=(1.0, 64.0, 2.0))
        self.manager.set_group_display_name(self.source, 'farm', '农场组')
        self.manager.set_member_display_name(self.source, 'farm', 'FarmA', CN)
        self.source.raw_messages.clear()

        ui.render_group(self.server, self.manager, self.source, 'farm')
        payload = '\n'.join(as_json(message) for message in self.source.raw_messages)
        self.assertIn('农场组', payload)
        self.assertIn(' (farm)', payload)
        self.assertIn(CN, payload)
        self.assertIn('!!fpm display member farm FarmA', payload)

    def test_group_list_offers_a_rename_button(self):
        self.manager.group_create(self.source, 'farm')
        self.source.raw_messages.clear()
        ui.render_group_list(self.server, self.manager, self.source)
        payload = '\n'.join(as_json(message) for message in self.source.raw_messages)
        self.assertIn('!!fpm display group farm', payload)


if __name__ == '__main__':
    unittest.main()
