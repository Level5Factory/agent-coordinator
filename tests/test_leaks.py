"""Nothing private leaves a project unless its person agrees: it is stopped before it is sent, and the check of the history finds it."""
import io
import json
import re
import sys
import urllib.error

import pytest

import coordinator as c
from test_guard_rails import message

PLAN = 'The kettle gets a second spout in March, and the price stays at nine coins until the summer.'


class Mixed:
    """Two public projects, shop and web, next to a private one, vault, and one that no host knows, attic.  The board is for everybody."""

    def __init__(self, world):
        self.world = world
        self.env = {'PUBLIC': 'shop web notes', 'PRIVATE': 'vault', 'ASKED': str(world.work.parent / 'asked')}
        self.notes = world.project('notes')
        self.run(self.notes, 'init')
        self.shop, self.web, self.vault, self.attic = (world.project(n) for n in ('shop', 'web', 'vault', 'attic'))
        for here in (self.shop, self.web):
            self.run(here, 'inbox')

    def run(self, here, *args, code=0, env=None, tool='coordinator', **more):
        return self.world.run(here, tool, *args, code=code, tool='tests/pretend.py', env={**self.env, **(env or {})}, **more)

    def board(self):
        """Everything that anybody could read there, with the history."""
        return self.world.git(self.world.shared / 'notes.git', 'log', '-p', '--format=%an %B', 'agent-board')

    def file(self, here, name, text):
        (here / name).write_text(text, encoding='utf-8')
        self.world.git(here, 'add', '-A')


@pytest.fixture
def mixed(world):
    return Mixed(world)


# ---- a board that anybody may use
def test_public_projects_talk_as_they_like(mixed):
    mixed.run(mixed.web, 'tell', 'shop', 'A new version is out', '--text', 'It drops two old options and is much faster than before.')
    assert 'much faster' in mixed.run(mixed.shop, 'inbox')
    assert 'no breach' in mixed.run(mixed.notes, tool='guard_rails')


@pytest.mark.parametrize('command', [
    ('tell', 'web', PLAN), ('ask', 'web', 'Do you know this?', '--text', PLAN), ('claim', PLAN), ('claim', 'Paint', '--goal', PLAN),
    ('add', 'Paint', '--goal', PLAN), ('wait', PLAN), ('project', '--about', PLAN), ('--as', 'spout/ann', 'claim', 'Hi')])
@pytest.mark.parametrize('where', ['vault', 'attic'])
def test_a_private_project_sends_nothing_until_its_person_agrees(mixed, where, command):
    here, before = getattr(mixed, where), mixed.board()
    said = mixed.run(here, *command, code=3)
    assert 'Nothing was sent' in said and 'Show your person this text' in said and '--publish ' in said
    assert mixed.board() == before
    mixed.run(here, '--publish', *command)
    assert 'spout' in mixed.board()
    assert 'no breach' in mixed.run(mixed.notes, tool='guard_rails')


def test_a_private_project_reads_and_answers_without_showing_its_name(mixed):
    ident = re.search(r'\[(\w+)\]', mixed.run(mixed.web, 'ask', 'all', 'Does version 2 work for you?'))[1]
    before = mixed.board()
    said = mixed.run(mixed.vault, 'inbox')
    assert re.search(r'You are project-[0-9a-f]{6}/', said) and 'Does version 2 work for you?' in said and mixed.board() == before
    assert 'Nothing was sent' in mixed.run(mixed.vault, 'reply', ident, '--text', 'Only with the second spout.', code=3)
    mixed.run(mixed.vault, 'reply', ident)  # a plain yes tells nothing else
    assert 'vault' not in mixed.board() and 'spout' not in mixed.board()
    assert re.search(r'Answer from project-[0-9a-f]{6}/', mixed.run(mixed.web, 'inbox'))


def test_work_goes_on_without_new_text(mixed):
    mixed.run(mixed.web, 'add', 'Paint the door', '--goal', 'It is green')
    mixed.run(mixed.vault, 'next')
    mixed.run(mixed.vault, 'renew', 'Paint the door')
    assert 'Nothing was sent' in mixed.run(mixed.vault, 'done', 'Paint the door', '--note', 'As the vault wanted', code=3)
    mixed.run(mixed.vault, 'release', 'Paint the door')
    assert 'no breach' in mixed.run(mixed.notes, tool='guard_rails')


def test_a_person_says_once_that_a_project_is_public(mixed):
    mixed.run(mixed.attic, 'tell', 'web', 'We store hats', code=3)
    assert 'public: "yes"' in mixed.run(mixed.attic, 'project', '--public')
    mixed.run(mixed.attic, 'tell', 'web', 'We store hats')
    assert 'its host says so' in mixed.run(mixed.vault, 'project', '--public', code=3)


def test_a_project_gets_its_name_once_it_is_known_to_be_public(both):
    unknown = {'PUBLIC': 'notes', 'PRIVATE': ''}
    late, second = both.world.project('late'), both.world.clone('late', 'late-2')
    assert 'You are project-' in both.run(late, '--board', str(both.world.shared / 'desk.git'), 'inbox', env=unknown)
    known = {'PUBLIC': 'notes late', 'PRIVATE': 'desk'}
    assert 'You are late/' in both.run(second, '--board', str(both.world.shared / 'desk.git'), 'inbox', env=known)
    names = both.world.git(both.world.shared / 'desk.git', 'ls-tree', '-r', '--name-only', 'agent-board')
    assert c.PROJECTS + 'late.md' in names and c.numbered(c.repository(str(both.world.shared / 'late.git'))) not in names
    assert 'no breach' in both.run(second, '--board', str(both.world.shared / 'desk.git'), tool='guard_rails', env=known)


def test_nobody_else_can_say_that_a_project_is_public(mixed):
    number = re.search(r'You are (project-[0-9a-f]{6})/', mixed.run(mixed.attic, 'inbox'))[1]
    known = c.repository(str(mixed.world.shared / 'attic.git'))
    mixed.world.by_hand('web/ann', lambda f: (f / c.PROJECTS / (number + '.md')).write_text(
        c.project_file(number, {'repository': known, 'public': 'yes'})))
    mixed.run(mixed.attic, 'tell', 'web', 'We store hats', code=3)


def test_agreement_comes_first_so_that_a_rule_can_ask_for_it(mixed):
    assert 'comes first' in mixed.run(mixed.vault, '--as', 'ann', '--publish', 'tell', 'web', 'Hello', code=2)
    mixed.run(mixed.vault, '--pub', 'tell', 'web', 'Hello', code=2)


def test_a_repository_is_private_unless_its_host_or_the_board_says_otherwise(tmp_path, monkeypatch):
    board = c.Board.__new__(c.Board)
    board.address, board.projects = 'https://example.com/acme/notes', {
        'shop': {'repository': 'github.com/acme/shop', 'public': 'yes'}, 'vault': {'repository': 'github.com/acme/vault'}}
    here = c.Here.__new__(c.Here)
    here.public = lambda addresses: {a: True if a.endswith('/web') else None for a in addresses}
    monkeypatch.setattr(c, 'around', lambda here: {'https://github.com/acme/web': str(tmp_path)})
    fine = ['See https://github.com/acme/shop/pull/2', 'See acme/web#3 and Acme/Shop', 'Either/or, src/acme/x.py and acme.org/vault']
    stopped = ['See https://github.com/acme/vault/pull/2', 'See https://github.com/other/thing', 'As in acme/plans#7',
               'Clone ACME/plans-2.']
    assert [t for t, _ in c.private_in(here, board, fine + stopped)] == stopped


# ---- a public project next to a private one, as in a session that has both
def test_a_passage_from_a_private_project_nearby_is_stopped(mixed):
    mixed.file(mixed.vault, 'plan.md', '# Plan\n\n' + PLAN.replace(' and ', '\n*and* ') + '\n')
    before = mixed.board()
    said = mixed.run(mixed.web, 'tell', 'shop', 'News', '--text', 'I heard: the price stays at nine coins until the summer!', code=3)
    assert 'a passage from plan.md in vault' in said and mixed.board() == before
    mixed.run(mixed.web, 'tell', 'shop', 'News', '--text', 'The price stays the same until the summer, they say, or a little longer.')
    mixed.run(mixed.web, '--publish', 'tell', 'shop', 'News', '--text', 'The price stays at nine coins until the summer.')


def test_a_passage_from_a_public_project_is_fine(mixed):
    mixed.file(mixed.shop, 'plan.md', PLAN)
    mixed.run(mixed.web, 'tell', 'shop', 'News', '--text', PLAN)


def test_names_terms_and_links_of_private_projects_are_stopped(mixed):
    mixed.world.project('blue-lantern')
    assert 'it names blue-lantern' in mixed.run(mixed.web, 'tell', 'shop', 'Ask Blue-Lantern first', code=3)
    mixed.file(mixed.vault, c.TERMS, '# what we call things\nOperation Teacup\n')
    assert 'one of its private terms' in mixed.run(mixed.web, 'claim', 'Help with operation teacup', code=3)
    said = mixed.run(mixed.web, 'tell', 'shop', 'See https://github.com/acme/vault/issues/3.', code=3)
    assert 'it names github.com/acme/vault' in said
    assert 'https://api.github.com/repos/acme/vault' in open(mixed.env['ASKED'], encoding='utf-8').read()
    mixed.run(mixed.web, 'tell', 'shop', 'See https://github.com/acme/shop/issues/3.')
    said = mixed.run(mixed.web, 'tell', 'shop', 'See git@github.com:acme/who-knows.git', code=3)  # the host gives no clear answer
    assert 'it names github.com/acme/who-knows' in said


def test_a_host_is_asked_once_a_day(mixed):
    for n in range(3):
        mixed.run(mixed.web, 'tell', 'shop', 'Number %d' % n)
    asked = [url.rpartition('/')[2] for url in open(mixed.env['ASKED'], encoding='utf-8').read().split()]
    assert asked.count('vault') == 1 and asked.count('web') <= 2  # shop, web and notes looked once each at most


def test_the_history_shows_what_left_without_the_tool(mixed):
    mixed.file(mixed.vault, 'plan.md', PLAN)
    mixed.world.by_hand('web/ann', lambda f: message(f, 'web/ann', 'shop', 'News', PLAN))
    said = mixed.run(mixed.notes, tool='guard_rails', code=3)
    assert 'no-leaks: web/ann wrote backlog/docs/messages/' in said and 'a passage from plan.md in vault' in said and '1 breaches' in said
    fresh = mixed.world.clone('notes', 'fresh')
    said = mixed.run(fresh, tool='guard_rails', code=3, env={'PUBLIC': 'notes shop vault', 'PRIVATE': 'web'})
    assert 'left web on the board as public' in said


# ---- a board for private matters
def test_a_board_in_a_private_project_is_for_that_project(mixed):
    said = mixed.run(mixed.vault, '--board', str(mixed.world.shared / 'vault.git'), 'init')
    assert 'Only these projects may use it' in said and '/vault' in said
    mixed.run(mixed.vault, 'claim', 'Paint', '--goal', PLAN)
    place = str(mixed.world.shared / 'vault.git')
    for here in (mixed.web, mixed.attic):
        assert 'is only for' in mixed.run(here, '--board', place, 'inbox', code=1)


def test_a_public_project_stays_out_of_private_matters_unless_it_is_named(mixed):
    place = str(mixed.world.shared / 'vault.git')
    mixed.run(mixed.vault, '--board', place, 'init', '--only-for', 'local/*')
    mixed.run(mixed.attic, '--board', place, 'inbox')
    assert 'everybody can read your repository' in mixed.run(mixed.web, '--board', place, 'inbox', code=1)
    known = c.repository(str(mixed.world.shared / 'web.git'))
    mixed.run(mixed.web, '--board', str(mixed.world.shared / 'attic.git'), 'init', '--only-for', known)
    mixed.run(mixed.web, 'claim', 'Paint', '--goal', PLAN)


def test_private_matters_are_never_kept_where_everybody_can_read(mixed):
    place = str(mixed.world.shared / 'shop.git')
    assert 'everybody can read this repository' in mixed.run(mixed.shop, '--board', place, 'init', '--only-for', 'local/*', code=3)
    place = str(mixed.world.shared / 'vault.git')
    mixed.run(mixed.vault, '--board', place, 'init')
    now_public = {'PUBLIC': 'vault', 'PRIVATE': ''}
    assert 'everybody can read its repository' in mixed.run(mixed.vault, '--board', place, 'claim', 'Paint', env=now_public, code=3)
    fresh = mixed.world.clone('vault', 'fresh')
    said = mixed.run(fresh, '--board', place, 'claim', 'Paint', env=now_public, code=3)
    assert 'everybody can read its repository' in said
    assert 'right-board' in mixed.run(fresh, '--board', place, tool='guard_rails', env=now_public, code=3)


# ---- several boards: one that everybody can read, and one that only the projects here can
@pytest.fixture
def both(mixed):
    mixed.env['PRIVATE'] += ' desk'
    mixed.run(mixed.world.project('desk'), 'init', '--shared')
    for here in (mixed.shop, mixed.web, mixed.vault):
        mixed.run(here, '--board', str(mixed.world.shared / 'desk.git'), 'inbox')
    return mixed


def on(both, name):
    return both.world.git(both.world.shared / name, 'log', '-p', '--format=%an %B', 'agent-board')


def test_what_is_new_goes_where_the_fewest_can_read(both):
    before = on(both, 'notes.git')
    said = both.run(both.web, 'tell', 'shop', 'We have new brushes')
    assert 'desk.git' in said and 'new brushes' in on(both, 'desk.git')
    both.run(both.web, 'claim', 'Paint the door')
    assert on(both, 'notes.git') == before
    said = both.run(both.web, '--board', 'notes', 'tell', 'shop', 'Version 2 is out')
    assert 'Everybody can read it' in said and 'Version 2 is out' in on(both, 'notes.git')
    said = both.run(both.shop, 'inbox')
    assert 'new brushes' in said and 'Version 2 is out' in said


def test_nothing_is_copied_from_a_private_board_to_a_public_one(both):
    both.run(both.vault, '--publish', 'tell', 'all', 'News from us', '--text', PLAN)
    both.run(both.vault, '--publish', 'tell', 'web', 'The spout is made of tin')
    assert 'second spout' in both.run(both.web, 'inbox')
    before = on(both, 'notes.git')
    for text in ('They say that the price stays at nine coins until the summer', 'Listen: the spout is made of tin!'):
        said = both.run(both.web, '--board', 'notes', 'tell', 'shop', 'News', '--text', text, code=3)
        assert 'it repeats what is on the board at' in said and 'desk.git' in said
    assert on(both, 'notes.git') == before
    both.run(both.web, '--board', 'desk', 'tell', 'shop', 'News', '--text', PLAN)  # on the same board it is no news to anybody
    both.run(both.web, '--board', 'notes', 'tell', 'shop', 'A long title about nothing much', '--text', 'The spout.')


def test_a_public_project_may_repeat_its_own_words(both):
    both.run(both.web, 'tell', 'shop', 'Our version 2 drops two old options')
    both.run(both.web, '--board', 'notes', 'tell', 'shop', 'Our version 2 drops two old options')
    both.run(both.shop, '--board', 'notes', 'tell', 'web', 'I read: our version 2 drops two old options', code=3)


def test_a_public_board_may_be_copied_to_a_private_one(both):
    both.run(both.shop, '--board', 'notes', 'tell', 'web', 'Our version 2 drops two old options')
    both.run(both.web, '--board', 'desk', 'tell', 'shop', 'I read: our version 2 drops two old options')


def test_nothing_is_sent_while_the_private_board_cannot_be_compared(both):
    (both.world.shared / 'desk.git').rename(both.world.shared / 'gone.git')
    said = both.run(both.web, '--board', 'notes', 'tell', 'shop', 'Version 2 is out', code=1)
    assert 'cannot be compared' in said and 'Version 2 is out' not in on(both, 'notes.git')


def test_a_private_project_leaves_no_trace_on_a_public_board(both):
    before = on(both, 'notes.git')
    said = both.run(both.vault, 'inbox')
    assert 'notes.git' in said and on(both, 'notes.git') == before


def test_a_copy_that_was_made_by_hand_is_found(both):
    both.run(both.vault, '--publish', 'tell', 'all', 'News from us', '--text', PLAN)
    both.world.by_hand('shop/ann', lambda f: message(f, 'shop/ann', 'web', 'News', 'So the kettle gets a second spout in March, and more'))
    said = both.run(both.web, tool='guard_rails', code=3)
    assert said.count('no-leaks') == 1 and 'shop/ann wrote backlog/docs/messages/' in said and 'it repeats what is on the board at' in said


def test_a_private_board_that_became_public_stops_everybody(both):
    tomorrow = {'PUBLIC': 'shop web notes desk', 'PRIVATE': 'vault', 'TOMORROW': 'yes'}
    said = both.run(both.web, 'tell', 'shop', 'Hello', env=tomorrow, code=3)
    assert 'was for any project, and now it is for any project, and everybody can read it' in said


# ---- who may use a board
def test_a_change_of_who_may_use_a_board_stops_everybody(three):
    three.run(three.web, 'tell', 'shop', PLAN)
    three.limits('only-for: []\n')
    said = three.run(three.web, 'tell', 'shop', 'More', code=3)
    assert 'was for local/*, lab, and now it is for any project' in said
    three.run(three.web, '--board', str(three.shared / 'notes.git'), 'inbox')
    three.run(three.web, 'inbox')


# ---- another check in between, such as a verifier
def test_another_check_can_stop_a_text(three, tmp_path):
    check = tmp_path / 'check.py'
    check.write_text('import sys\nif "coins" in sys.stdin.read():\n    print("prices are private")\n    sys.exit(1)\n')
    env = {'COORDINATOR_CHECK': '%s %s' % (sys.executable, check)}
    before = three.files()
    assert 'refused it: prices are private' in three.run(three.web, 'tell', 'shop', 'News', '--text', PLAN, env=env, code=3)
    assert 'refused it' in three.run(three.web, '--publish', 'tell', 'shop', 'News', '--text', PLAN, env=env, code=3)
    assert 'cannot be run' in three.run(three.web, 'tell', 'shop', 'News', env={'COORDINATOR_CHECK': 'no-such-check'}, code=1)
    assert three.files() == before
    three.run(three.web, 'tell', 'shop', 'News', '--text', 'All is well.', env=env)


# ---- what a host says
@pytest.mark.parametrize('address, answer, expected', [
    ('https://github.com/acme/shop.git', {'private': False}, True), ('git@github.com:acme/shop', {'private': True}, False),
    ('https://github.com/acme/shop', 404, False), ('https://github.com/acme/shop', 403, None), ('https://github.com/acme/shop', {}, None),
    ('https://gitlab.com/acme/tools/shop', {'visibility': 'public'}, True),
    ('https://gitlab.com/acme/shop', {'visibility': 'internal'}, False),
    ('https://bitbucket.org/acme/shop', {'is_private': False}, True), ('https://git.example.com/acme/shop', {'private': False}, None),
    ('/srv/shop', {'private': False}, None)])
def test_only_a_clear_answer_makes_a_repository_public(monkeypatch, address, answer, expected):
    def urlopen(ask, timeout):
        if isinstance(answer, int):
            raise urllib.error.HTTPError(ask.full_url, answer, 'no', None, None)
        assert ask.full_url.startswith('https://') and 'acme' in ask.full_url and 'Authorization' not in ask.headers
        return io.BytesIO(json.dumps(answer).encode())
    monkeypatch.setattr(c.urllib.request, 'urlopen', urlopen)
    assert c.public(c.repository(address)) is expected
    here = c.Here.__new__(c.Here)
    here.own, here.memory = None, {}
    assert here.public([address]) == {address: expected}
