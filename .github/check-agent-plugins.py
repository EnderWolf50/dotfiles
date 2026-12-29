"""Test declared plugin reconciliation and generated agent definitions without installing plugins."""
from contextlib import redirect_stderr
from datetime import datetime
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import tomllib
import unittest
from unittest.mock import patch


def render(source, stdin=None):
    command = ['chezmoi', 'execute-template', '--source', '.', '-f', source]
    if stdin is not None:
        command.append('--with-stdin')
    return subprocess.run(command, input=stdin, text=True, capture_output=True, encoding='utf-8', check=True).stdout


namespace = {'__name__': 'test_agent_plugins'}
exec(compile(render('dot_agents/sync-plugins.py.tmpl'), 'sync-plugins.py', 'exec'), namespace)
plan, catalog = namespace['plan'], namespace['CATALOG']


class AgentPlugins(unittest.TestCase):
    def test_disabled_uninstalled_codex_plugin_stays_absent(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            config = home / '.codex/config.toml'
            config.parent.mkdir()
            config.write_text('[plugins."guards@enderwolf50"]\nenabled = false\n')
            previous = namespace['output']
            namespace['output'] = lambda command: {'installed': []} if command[2] == 'list' else {'marketplaces': []}
            try:
                with patch.dict(os.environ, {'CODEX_HOME': str(config.parent)}):
                    installed, markets = namespace['snapshot']('codex', home)
                self.assertFalse(installed['guards@enderwolf50'])
                self.assertNotIn(['codex', 'plugin', 'add', 'guards@enderwolf50'], plan('codex', installed, markets))
            finally:
                namespace['output'] = previous

    def test_missing_plugins_and_sparse_flags(self):
        commands = plan('codex', {}, set())
        self.assertEqual(sum(c[1:4] == ['plugin', 'marketplace', 'add'] for c in commands), 2)
        self.assertEqual(sum(c[1:3] == ['plugin', 'add'] for c in commands), 3)
        impeccable = next(c for c in commands if c[4:5] == ['pbakaus/impeccable'])
        self.assertEqual(impeccable.count('--sparse'), 2)
        cc = plan('claude', {}, set())
        self.assertIn('--scope', cc[-1])
        sparse = {'marketplaces': {'m': {'source': 'o/r', 'hosts': ['claude'], 'claude_sparse': ['a', 'b']}}, 'plugins': []}
        self.assertEqual(plan('claude', {}, set(), catalog=sparse), [['claude', 'plugin', 'marketplace', 'add', 'o/r', '--sparse', 'a', 'b']])

    def test_repeated_sync_and_disabled_choices(self):
        installed = {entry['id']: False for entry in catalog['plugins']}
        markets = set(catalog['marketplaces'])
        for host in ('claude', 'codex'):
            self.assertEqual(plan(host, installed, markets), [])
            commands = plan(host, installed, markets, update=True)
            self.assertTrue(commands)
            self.assertTrue(all(c[2] == 'marketplace' for c in commands))

    def test_no_removal_or_unrelated_updates(self):
        commands = plan('codex', {'unrelated@local': True}, {'local'})
        self.assertFalse(any('remove' in c or 'unrelated@local' in c for c in commands))

    def test_changed_source_re_registers_and_keeps_disabled_plugin(self):
        entry = catalog['marketplaces']['enderwolf50']
        markets = {name: None for name in catalog['marketplaces']}
        markets['enderwolf50'] = {'source_type': 'git', 'source': 'https://github.com/' + entry['source'] + '.git', 'ref': 'old'}
        installed = {entry['id']: True for entry in catalog['plugins']}
        installed['guards@enderwolf50'] = False
        commands = plan('codex', installed, markets)
        self.assertEqual(commands[0], ['codex', 'plugin', 'marketplace', 'remove', 'enderwolf50'])
        self.assertEqual(commands[1], ['codex', 'plugin', 'marketplace', 'add', entry['source']])   # no --ref: tracks main
        self.assertNotIn(['codex', 'plugin', 'add', 'guards@enderwolf50'], commands)
        self.assertIn(['codex', 'plugin', 'add', 'skill-patches@enderwolf50'], commands)

    def test_claude_catalog_migration_preserves_disabled(self):
        original = {'enabledPlugins': {'ponytail@ponytail': False, 'local@local': True}}
        rendered = json.loads(render('dot_claude/modify_settings.json', json.dumps(original)))
        self.assertFalse(rendered['enabledPlugins']['ponytail@ponytail'])
        self.assertTrue(rendered['enabledPlugins']['local@local'])
        self.assertTrue(rendered['enabledPlugins']['guards@enderwolf50'])

    def backup_sandbox(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.addCleanup(namespace.__setitem__, 'BACKUP_ROOT', namespace['BACKUP_ROOT'])
        namespace['BACKUP_ROOT'] = Path(directory.name) / 'state/backups'
        configs = [Path(directory.name) / name / 'settings.json' for name in ('one', 'two')]
        for config in configs:
            config.parent.mkdir()
            config.write_text(config.parent.name)
        return configs

    def test_backup_file(self):
        backup, folders = namespace['backup_file'], namespace['backup_folders']
        one, two = self.backup_sandbox()
        backup(two, now=datetime(2026, 11, 1))
        for day in range(1, 6):
            one.write_text(str(day))
            saved, deleted = backup(one, now=datetime(2026, 11, day))
            self.assertEqual((saved.read_text(), deleted), (str(day), []))
        self.assertRegex(saved.parent.name, r'^one--settings\.json-[0-9a-f]{8}$')
        again, deleted = backup(one, now=datetime(2026, 11, 20))
        self.assertEqual((again.read_text(), deleted), ('5', [saved]))   # unchanged: replaces the previous one
        one.write_text('1')   # an older version again is a new backup
        saved, deleted = backup(one, now=datetime(2026, 12, 1, 12))
        # the sixth newest of this file, and the other file's only backup past thirty days
        self.assertEqual(sorted((p.parent.name[:3], p.name[:8]) for p in deleted), [('one', '20261101'), ('two', '20261101')])
        self.assertEqual({origin: [b.read_text() for b in backups] for origin, _, backups in folders()},
                         {str(one): ['1', '5', '4', '3', '2'], str(two): []})
        self.assertEqual([p.name for p in one.parent.iterdir()], ['settings.json'])   # nothing beside the original

    def test_backup_same_moment_overwrites_nothing(self):
        backup, now = namespace['backup_file'], datetime(2026, 12, 1)
        one, _ = self.backup_sandbox()
        first, _ = backup(one, now=now)
        one.write_text('changed')
        second, deleted = backup(one, now=now)
        self.assertEqual((first.read_text(), second.read_text(), deleted), ('one', 'changed', []))
        self.assertLess(first.name, second.name)

    def test_backup_survives_other_agents(self):
        backup = namespace['backup_file']
        one, _ = self.backup_sandbox()
        first, _ = backup(one, now=datetime(2026, 12, 1))
        with patch('filecmp.cmp', side_effect=FileNotFoundError):   # the previous one vanished
            second, deleted = backup(one, now=datetime(2026, 12, 2))
        self.assertTrue(second.exists())
        self.assertEqual(deleted, [])
        errors = io.StringIO()
        with patch.object(Path, 'unlink', side_effect=PermissionError('open elsewhere')), redirect_stderr(errors):
            third, deleted = backup(one, now=datetime(2026, 12, 3))
        self.assertEqual((third.exists(), second.exists(), deleted), (True, True, []))
        self.assertIn('open elsewhere', errors.getvalue())

    def test_failed_copy_keeps_backups(self):
        backup = namespace['backup_file']
        one, _ = self.backup_sandbox()
        first, _ = backup(one, now=datetime(2026, 12, 1))
        with patch('shutil.copy2', side_effect=OSError('disk full')), self.assertRaises(OSError):
            backup(one, now=datetime(2026, 12, 2))
        self.assertEqual(sorted(p.name for p in first.parent.iterdir()), [first.name, 'origin.txt'])

    def test_agy_windows_hooks(self):
        restore = namespace['agy_windows_hooks']
        with tempfile.TemporaryDirectory() as directory:
            source, target = Path(directory) / 'cc', Path(directory) / 'agy'
            (source / 'hooks').mkdir(parents=True); target.mkdir()
            posix = '[ ! -f "${CLAUDE_PLUGIN_ROOT}/x" ] || sh "${CLAUDE_PLUGIN_ROOT}/x" hook'
            windows = r'cmd /c if exist "${CLAUDE_PLUGIN_ROOT}\x.cmd" "${CLAUDE_PLUGIN_ROOT}\x.cmd" hook'
            (source / 'hooks/hooks.json').write_text(json.dumps({'hooks': {'Stop': [{'hooks': [
                {'type': 'command', 'command': posix, 'commandWindows': windows}]}]}}))
            converted = posix.replace('${CLAUDE_PLUGIN_ROOT}', '.')
            (target / 'hooks.json').write_text(json.dumps({'p': {'Stop': [{'type': 'command', 'command': converted}],
                                                                 'SessionStart': [{'type': 'command', 'command': 'node ./other.js'}]}}))
            self.assertTrue(restore(source, target))
            hooks = json.loads((target / 'hooks.json').read_text())
            self.assertEqual(hooks['p']['Stop'][0]['command'], windows.replace('${CLAUDE_PLUGIN_ROOT}', '.'))
            self.assertEqual(hooks['p']['SessionStart'][0]['command'], 'node ./other.js')
            self.assertFalse(restore(source, target))   # idempotent
            (target / '.antigravity-plugin').mkdir()
            (target / 'hooks.json').write_text(json.dumps({'p': {'Stop': [{'type': 'command', 'command': converted}]}}))
            self.assertFalse(restore(source, target))   # a native agy plugin keeps its own hooks

    def test_agy_installs_from_claude_copy(self):
        plan_agy = namespace['plan_agy']
        ids = [e['id'] for e in catalog['plugins'] if 'agy' in e['hosts']]
        self.assertTrue(all('claude' in e['hosts'] for e in catalog['plugins'] if 'agy' in e['hosts']))
        claude = {i: {'path': f'/c/{i}', 'version': '1.0', 'enabled': True} for i in ids}
        self.assertEqual(len(plan_agy({}, claude)), len(ids))
        current = {i.split('@')[0]: {'enabled': True, 'version': '1.0'} for i in ids}
        self.assertEqual(plan_agy(current, claude), [])
        self.assertEqual(len(plan_agy(current, claude, update=True)), len(ids))
        name = ids[0].split('@')[0]
        stale = dict(current, **{name: {'enabled': True, 'version': '0.9'}})
        self.assertEqual(plan_agy(stale, claude), [['agy', 'plugin', 'install', f'/c/{ids[0]}']])
        first = ['agy', 'plugin', 'install', f'/c/{ids[0]}']
        disabled = dict(current, **{name: {'enabled': False, 'version': '0.9'}})
        self.assertNotIn(first, plan_agy(disabled, claude, update=True))
        off_in_claude = dict(claude, **{ids[0]: dict(claude[ids[0]], enabled=False)})
        self.assertNotIn(first, plan_agy({}, off_in_claude))

    def test_agents_share_body_and_inherit_model(self):
        names = {'code-reviewer': 'CodeReviewer', 'implementer': 'Implementer',
                 'researcher': 'Researcher', 'retro-analyst': 'RetroAnalyst'}
        for file, name in names.items():
            with self.subTest(name=name):
                config = tomllib.loads(render(f'dot_codex/agents/{file}.toml.tmpl'))
                self.assertEqual(config['name'], name)
                self.assertIn('Done:', config['developer_instructions'])
                self.assertNotRegex(config['developer_instructions'], r'\b(WebFetch|WebSearch|Bash|Grep|Glob|Skill|Edit tool|Write tool)\b')
                self.assertNotIn('model', config)
                self.assertNotIn('sandbox_mode', config)
                self.assertIn(config['model_reasoning_effort'], ('low', 'medium', 'high'))
                if name == 'Implementer':
                    self.assertIn('Load the tdd skill', config['developer_instructions'])


if __name__ == '__main__':
    unittest.main()
