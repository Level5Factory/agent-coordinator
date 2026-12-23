"""An invented company with a few projects.  Everything runs on this computer, in a folder of its own."""
import os
import pathlib
import re
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


class World:
    """A folder where projects are cloned next to each other, and a place where they are shared."""

    def __init__(self, folder):
        self.shared, self.work = folder / 'shared', folder / 'work'
        self.shared.mkdir()
        self.work.mkdir()
        (folder / 'home').mkdir()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(('GIT_', 'COORDINATOR_'))}
        self.env.update(HOME=str(folder / 'home'), USERPROFILE=str(folder / 'home'), GIT_CONFIG_NOSYSTEM='1',
                        PYTHONUTF8='0', PYTHONIOENCODING='ascii')  # as bad as it can be on Windows
        self.git(folder, 'config', '--global', 'user.name', 'someone')
        self.git(folder, 'config', '--global', 'user.email', 'someone@example.com')

    def git(self, folder, *args):
        r = subprocess.run(['git', *args], cwd=folder, env=self.env, capture_output=True, text=True, encoding='utf-8')
        assert r.returncode == 0, r.stderr
        return r.stdout

    def project(self, name, about='', folder=None):
        """A shared repository and a checkout of it."""
        self.git(self.shared, 'init', '-q', '--bare', '%s.git' % name)
        here = self.clone(name, folder)
        (here / 'README.md').write_text('# %s\n\n%s\n' % (name, about or 'The %s of an invented company.' % name), encoding='utf-8')
        self.git(here, 'add', '.')
        self.git(here, 'commit', '-qm', 'start')
        self.git(here, 'push', '-q', 'origin', 'HEAD:main')
        return here

    def clone(self, name, folder=None):
        here = self.work / (folder or name)
        self.git(self.work, 'clone', '-q', str(self.shared / ('%s.git' % name)), str(here))
        return here

    def start(self, here, *args, tool='coordinator.py', env=None):
        return subprocess.Popen([sys.executable, str(ROOT / tool), *args], cwd=here, env={**self.env, **(env or {})},
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding='utf-8')

    def run(self, here, *args, code=0, given=None, **more):
        """What the command says.  It must end with `code`."""
        p = self.start(here, *args, **more)
        out, err = p.communicate(given, timeout=120)
        assert p.returncode == code, 'ended with %d, not %d: %s%s' % (p.returncode, code, out, err)
        return out + err

    def sent(self, here, *args, **more):
        """Send something, and return its short id."""
        return self.run(here, *args, **more).partition('[')[2].partition(']')[0]

    def file(self, path):
        return self.git(self.shared / 'notes.git', 'show', 'agent-board:' + path)

    def files(self):
        return self.git(self.shared / 'notes.git', 'ls-tree', '-r', '--name-only', 'agent-board').split()

    def limits(self, text):
        """A person sets this in board.yaml."""
        def change(folder):
            keys = '|'.join(re.findall('(?m)^([a-z-]+):', text))
            old = (folder / 'board.yaml').read_text(encoding='utf-8')
            (folder / 'board.yaml').write_text(re.sub('(?m)^(%s):.*\n' % keys, '', old) + text, encoding='utf-8')
        self.by_hand('notes/person', change)

    def by_hand(self, author, change, board='notes'):
        """A step on the board without the tool: `change` gets the folder with its files."""
        here = self.work.parent / ('by-hand' + board.replace('notes', ''))
        if not here.exists():
            self.git(self.work, 'clone', '-q', '-b', 'agent-board', str(self.shared / ('%s.git' % board)), str(here))
        self.git(here, 'pull', '-q', '--ff-only')
        change(here)
        self.git(here, 'add', '-A')
        self.git(here, 'commit', '-qm', 'by hand', '--author', '%s <agent@localhost>' % author)
        self.git(here, 'push', '-q')


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


@pytest.fixture
def three(world):
    """Two projects, shop and web, that found the board in the third, notes.  It is only for them, so they may write what they like."""
    notes = world.project('notes')
    world.run(notes, 'init', '--only-for', 'local/*', '--only-for', 'lab')
    shop, web = world.project('shop'), world.project('web')
    world.run(shop, 'inbox')
    world.run(web, 'inbox')
    world.shop, world.web, world.notes = shop, web, notes
    return world
