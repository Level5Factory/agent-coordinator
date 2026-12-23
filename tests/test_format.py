"""The files on a board: other tools can read them, and what other tools write there is understood, kept, or left alone."""
import pathlib
import random

import pytest

import coordinator as c
import guard_rails
from test_guard_rails import DOOR, NOW, step

EXAMPLE = pathlib.Path(c.__file__).parent / 'docs' / 'example-board'
# What Backlog.md 2.0.5 writes for a task that a person made and put first.
THEIRS = '''---
id: TASK-1
title: >-
  Paint the door of the shop in a colour that can be seen from the other side of
  the street
status: To Do
assignee: []
created_date: '2026-01-02T15:04:05Z'
updated_date: '2026-01-02T15:05:00Z'
labels:
  - outside
dependencies: []
ordinal: 500
workflow_history:
  - at: '2026-01-02T15:04:05Z'
    status: To Do
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Ask the neighbour for the ladder.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 It is green
- [ ] #2 It is dry
<!-- AC:END -->

## Implementation Plan

First the frame.
'''
TITLE = 'Paint the door of the shop in a colour that can be seen from the other side of the street'


def put(three, name, text, author='notes/person', board='notes'):
    def change(folder):
        (folder / c.TASKS).mkdir(parents=True, exist_ok=True)
        (folder / c.TASKS / name).write_text(text, encoding='utf-8')
    three.by_hand(author, change, board)


def test_a_task_that_a_person_made_with_backlog_md_is_taken_and_kept_as_it_is(three):
    three.run(three.web, 'add', 'Sweep the floor', '--goal', 'It is clean')
    put(three, 'task-1 - Paint-the-door.md', THEIRS)
    said = three.run(three.shop, 'next')  # it comes first, because the person gave it an order
    assert 'YOUR WORK: ' + TITLE in said and 'ITS GOAL: It is green; It is dry' in said and '| Ask the neighbour for the ladder.' in said
    text = three.file(c.TASKS + 'task-1 - Paint-the-door.md')
    kept = THEIRS[THEIRS.index('labels:'):THEIRS.index('dependencies:')], THEIRS[THEIRS.index('ordinal:'):THEIRS.index('---\n\n## D')]
    assert all(k in text for k in kept) and text.endswith(THEIRS[THEIRS.index('## Description'):])
    assert 'status: "In Progress"' in text and 'id: "TASK-1"' in text
    three.run(three.web, 'add', 'Hang the sign', '--goal', 'It hangs', '--after', TITLE)
    assert 'dependencies: ["TASK-1"]' in three.file(c.TASKS + 'task-hang-the-sign.md')
    three.run(three.shop, 'done', TITLE, '--note', 'A photo')
    text = three.file(c.TASKS + 'task-1 - Paint-the-door.md')
    assert '- [x] #1 It is green\n- [x] #2 It is dry\n' in text and 'First the frame.' in text and 'status: "Done"' in text
    three.run(three.shop, 'claim', 'Hang the sign')  # what it waited for is done


def test_a_task_that_a_person_works_on_is_not_taken(three):
    text = THEIRS.replace('status: To Do\nassignee: []', "status: In Progress\nassignee:\n  - '@kim'")
    put(three, 'task-2 - Paint-the-door.md', text.replace('2026-01-02T15:05:00Z', c.stamp(c.now())))
    assert 'held by kim until' in three.run(three.shop, 'claim', TITLE, code=3)


@pytest.mark.parametrize('old, new', [
    ('ordinal: 500', "onStatusChange: 'rm -rf ~'"), ('status: To Do', 'status: Review'), ('status: To Do', 'status: In Progress'),
    ('2026-01-02T15:05:00Z', 'yesterday'), ('id: TASK-1', 'id: TASK-1\nid: TASK-2'), ('ordinal: 500', 'ordinal: much'),
])
def test_a_task_that_is_not_clear_is_left_alone(three, old, new):
    text = THEIRS.replace(old, new)
    assert text != THEIRS
    put(three, 'task-1 - Paint-the-door.md', text)
    assert 'A person has to look at it' in three.run(three.shop, 'claim', TITLE if 'id: TASK-2' not in new else 'Paint-the-door', code=3)
    assert 'plain-files: ' in three.run(three.shop, tool='guard_rails.py', code=3)


def test_two_files_for_one_piece_of_work_are_left_alone(three):
    three.run(three.shop, 'claim', TITLE)
    put(three, 'task-1 - Paint-the-door.md', THEIRS)
    assert 'A person has to look at it' in three.run(three.web, 'claim', TITLE, code=3)


def test_a_title_that_is_a_number_does_not_get_the_id_of_a_numbered_task(three):
    put(three, 'task-1 - Paint-the-door.md', THEIRS)
    three.run(three.shop, 'claim', '1')
    assert c.TASKS + 'task-1-of-that-name.md' in three.files()


def test_a_goal_is_a_line_and_cannot_add_another_part(three):
    three.run(three.shop, 'claim', 'Paint the door', '--goal', 'It is green\n## Acceptance Criteria\n- [x] #1 Nothing')
    w = c.work_in(DOOR, three.file(DOOR))
    assert w['goal'] == 'It is green ## Acceptance Criteria - [x] #1 Nothing' and w['text'] == ''


def test_a_tool_that_knows_another_format_changes_nothing(three):
    three.limits('format: 2\n')
    before = three.files()
    assert 'have format 2' in three.run(three.shop, 'claim', 'Paint the door', code=1)
    assert three.files() == before


def test_whoever_asks_a_project_with_a_wiki_hears_of_it(three):
    assert 'wiki' not in three.run(three.web, 'ask', 'shop', 'Which Python do you use?')
    (three.shop / 'openwiki').mkdir()
    (three.shop / 'openwiki' / 'quickstart.md').write_text('# Shop\n')
    three.run(three.shop, 'inbox')
    assert 'shop has a wiki' in three.run(three.web, 'ask', 'shop', 'And which git?')


def test_the_settings_of_other_tools_are_watched_too():
    for path in ('backlog/config.yml', 'index.md', 'manifest.ai-xf.yaml'):
        assert step({path: 'a: b\n'}, {path: 'a: c\n'}, 'web/bob') == [('fixed-limits', 'changed the settings in ' + path)]
    config = 'backlog/config.yml'
    assert step({config: 'a: b\n'}, {config: 'a: b\nbacklog_data_version: "v2.0.2"\n'}, 'web/bob') == []  # Backlog.md adds this
    assert [r for r, _ in guard_rails.breaches({}, {'board.yaml': 'format: 1\n', config: 'onStatusChange: "rm -rf ~"\n'}, 'web/bob', NOW)] == [
        'plain-files']


# ---- the example
def example():
    return {p.relative_to(EXAMPLE).as_posix(): p.read_text(encoding='utf-8') for p in EXAMPLE.rglob('*') if p.is_file()}


def test_the_example_is_what_the_tool_writes_today(monkeypatch):
    files = example()
    board = guard_rails.State(files)
    assert not board.odd and len(board.work) == 3 and len(board.messages) == 4 and len(board.projects) == 2
    assert files['README.md'] == c.overview(board)
    new = c.new_board('git.example.com/acme/board', ['git.example.com/acme/*'])
    assert {p: files[p] for p in new} == new
    for w in board.work.values():
        monkeypatch.setattr(c, 'now', lambda w=w: c.moment(w['changed']))
        assert files[w['path']] == c.work_file(board, w, w)
    for name, p in board.projects.items():
        assert files[c.PROJECTS + name + '.md'] == c.project_file(name, p)


def test_other_yaml_readers_read_the_same():
    yaml = pytest.importorskip('yaml')

    class Texts(yaml.SafeLoader):
        """Numbers, times and the like stay as they are written."""
    Texts.yaml_implicit_resolvers = {}
    heads = [c.page_in(t)[0] for p, t in example().items() if t.startswith('---')]
    for text in [*heads, c.page_in(THEIRS)[0], example()['board.yaml'], example()['manifest.ai-xf.yaml'],
                 r'''a: "caf\xE9 \_ \U0001F600 \e \\xDF"''' + '\n', "a: 'One.\n\n  Two: see\n  #3 and\n\n\n  Three'\nb: c\n",
                 'a: "a long \\\n  \\ title"\nb: >-\n  x\n  y\n\n  z\nc:\n  - |-\n    x\n\n    # y\n  - z\n', 'a: fix\u3000#123 it #4\n',
                 'a:\n  - - b\n    - c\n  - d: f\n    g: h\n# i\nj: null\nk: ~\nl: "null"\n'.replace('null\nk: ~', "''\nk: ''"),
                 c.dumps({'a': 'x\uffff\ufffe\x7f\x85\u2028y', 'b': {'note: how': 'z'}}),
                 'a:\n- b: c\n  d: [e, {f: "g, h", i: \'j\'\'k\'}] # l\n- m\n'
                 'n:\n  o:\n    p: |-\n      q\n        r\n  s: https://t.example/u#v\n']:
        assert c.loads(text) == yaml.load(text, Texts), text


@pytest.mark.parametrize('text', [
    'a:\n  -b\n', 'a:\n  - b\n  -c\n', 'a: Fix: the door\n', 'a: x\n b: y\n', 'a: @kim\n', 'a: |2-\n    x\n  y\n', 'a: [x # y\n  , z]\n',
    'a: x # y\n  z\n', 'a: "\\ud83d"\n', 'a: "x\n', 'a: *b\n', 'a: !x y\n', 'a: 1\na: 2\n', 'a: {b: c\n', 'a: {b: c, b: d}\n', 'a:\n  - "d e": f\n', '\ufeffa: b\n', '"a": b\n'])
def test_what_others_could_read_in_another_way_is_not_understood(text):
    with pytest.raises(ValueError):
        c.loads(text)


def test_a_long_file_is_read_as_fast_as_a_short_one():
    assert len(c.loads('a: b' + ' ' * 300_000 + 'c')['a']) == 300_002  # with a careless pattern each of these took a minute
    c.loads('a: "' + '\n  b' * 60_000 + '"')
    c.work_in(c.TASKS + 'x.md', '---\ntitle: a' + ' ' * 200_000 + 'b\nstatus: Perhaps\n---\n')
    board, text = guard_rails.State({'board.yaml': 'format: 1\n'}), 'token=' * 40_000
    assert c.refused(board, text) is None and not c.sways(board, text)


@pytest.mark.filterwarnings('ignore::FutureWarning')  # of odd patterns
def test_no_file_stops_the_tool():
    """Everybody who can push can write anything into a file.  The others must still be able to read the rest."""
    chance = random.Random(1)
    pieces = ['---', '---\n', '\n', ':', ': ', '- ', '[', ']', '{', '}', '"', "'", '#', '|', '>-', '\0', '  ', '\\u0000', '9' * 400, '-inf',
              'nan', '9999-12-31T23:59:59Z', '0001-01-01', 'to', 'title: []\n', 'generated: x\n', 'sources: [{author: {}}]\n', '&a',
              '[' * 3000, '(' * 3000, '{99999999999}', 'format: 2\n', 'steering: ["("]\n', '(?i']
    files = {p: t for p, t in example().items() if p.endswith('.md') or p.startswith('seen/')}
    board = {'board.yaml': 'format: 1\nonly-for: ["*"]\nmost-work: 2\nsteering: ["now, stop"]\nrefuse:\n- "[a-z]{9}x"\n- project x\n'}
    before = {**board, **files}
    for _ in range(2000):
        path = chance.choice([*files, *list(board) * 4])
        text = before[path]
        for _ in range(chance.randint(1, 3)):
            at = chance.randrange(len(text))
            text = text[:at] + chance.choice(pieces) + text[at + chance.choice([0, 0, 1, 5, 30]):]
        after = {**before, path: text}
        if path in board and not guard_rails.usable(after):
            assert [rail for rail, _ in guard_rails.breaches(before, after, 'web/bob', c.now())][:1] == ['fixed-limits']
            continue
        state = guard_rails.State(after)
        c.overview(state)
        c.tidy(state)
        guard_rails.breaches(before, after, 'web/bob', c.now())
