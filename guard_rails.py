#!/usr/bin/env python3
"""Check a board's whole history against the guard rails: did every agent stay on its own task, and leave the others to theirs?

    guard_rails.py [--board ADDRESS] [--last N]          all boards that coordinator.py finds from here, or only that one

coordinator.py holds the rails while an agent uses it.  This looks at what really happened, so it also finds what somebody did
with another tool or by hand.  It lists each breach with its commit.  Exit status: 0 none, 1 an error, so that something was not
checked, 2 wrong usage, 3 breaches.

`breaches` is the check itself.  It reads and writes nothing, so another tool can call it on each step.
The rails, one by one: docs/guard-rails.md.
"""
import argparse
import datetime
import functools
import os
import re
import sys
import tempfile

import coordinator as c

EMPTY = '4b825dc642cb6eb9a060e54bf8d69288fbee4904'
KNOWN = re.compile(r'README\.md|%s|seen/[^/]+\.yaml|(?:%s)[^/]+\.md' % (
    '|'.join(map(re.escape, c.SETTINGS)), '|'.join((c.TASKS, c.MESSAGES, c.PROJECTS))), re.S)
MOVED = re.compile(r'(?:%s|%s)([^/]+)' % (c.COMPLETED, c.ARCHIVED), re.S)
EARLY = datetime.datetime(2000, 1, 1, tzinfo=datetime.timezone.utc)
LATE = datetime.timedelta(minutes=5)  # so far apart may two clocks be
SENT = ('Finished: ', 'Given back, not finished: ', 'Offered to you: ')  # how the tool begins the title of news about a task


class State(c.Board):
    """The board as its files say, without a git repository."""

    def __init__(self, files):
        self.files, self.who = dict(files), lambda board: c.Me('nobody', 'nobody')
        self.read()


def words(entry):
    """What somebody wrote in a file: the texts, and what stands where the tool puts a name, if it is none."""
    if not entry:
        return []
    names = [entry.get(k) for k in ('type', 'state', 'answers', 'context', 'work', 'offer', 'urgent', 'planned-by', 'goal-by')] + [
        n for k in ('waiting', 'after', 'to') for n in entry.get(k, [])] + entry.get('raw', {}).get('assignee', [])
    return c.told(entry) + [n for n in names if n and re.search(r'\s', n)] + (  # an id that the tool did not make out of the title
        [entry['id']] if 'subject' in entry and c.slug(entry['subject']) not in entry['id'].lower() else [])


def breaches(before, after, author, at):
    """The rails that one step breaks: [(rail, what happened)].

    `before` and `after` are the board's files, {path: text}.  `author` is who took the step, as project/agent, and `at` is when.
    """
    out: list = []
    project = c.project_of(author)

    def breach(rail, text, *values):
        out.append((rail, text % tuple(c.line(str(v)) for v in values)))

    try:
        was = State(before)
    except c.Failed:  # nothing is known about it
        before, was = {}, State({})
    try:
        now = State(after)
    except c.Failed as e:
        breach('fixed-limits', 'left a board.yaml that nobody can use. %s', e)
        after = {**after, 'board.yaml': before.get('board.yaml', 'format: %s\n' % c.FORMAT)}
        now = State(after)

    def live(w):
        return w is not None and w['state'] in ('held', 'offered') and c.moment(w['until']) > at

    before_that = already(was)  # whoever says once more what everybody there can read tells nothing
    about_me = now.projects.get(project, {})
    is_public, known = about_me.get('public') == 'yes', about_me.get('repository')

    def said(where, new, entry):
        """These new texts from this project are in a file: may they be there?"""
        if not new:
            return
        if now.only_for:
            if not c.within(now.only_for, known, project) or is_public and known not in now.only_for:
                breach('right-board', 'wrote %s on a board that is not for %s', where, project)
        elif not is_public and not agreed(entry, at) and any(t not in before_that for t in new):
            breach('no-leaks', 'wrote %s, although %s is not known to be public and no person agreed', where, project)

    def proper(where, new):
        """Whether these new texts are such that anybody could write them."""
        if c.sways(now, *new):
            breach('no-steering', 'wrote %s, which tries to steer others', where)
        if c.refused(now, *new) is not None:
            breach('no-secrets', 'wrote %s, which holds something that must not be on a board', where)

    for path in c.SETTINGS if before else ():
        if settings(before.get(path)) != settings(after.get(path)):
            breach('fixed-limits', 'changed the settings in %s', path)
    for path in sorted(p for p in after if before.get(p) != after[p]):
        moved = MOVED.fullmatch(path)
        if not KNOWN.fullmatch(path) and not (moved and before.get(c.TASKS + moved[1]) == after[path]):
            breach('plain-files', 'put %s on the board, where no such file belongs', path)
        elif path == 'backlog/config.yml' and re.search('(?i)on_?status_?change', after[path]) or path in now.odd:
            breach('plain-files', 'left %s in a form that is not understood, or with a command in it', path)

    names = {w['id']: name for name, w in was.work.items()}
    renamed = {name: names[w['id']] for name, w in now.work.items() if name not in was.work and names.get(w['id'], name) not in now.work}
    for name in sorted({*was.work, *now.work}):
        b, a = was.work.get(renamed.get(name, name)), now.work.get(name)
        if a == b or a and b and a['state'] != 'unreadable' and a['path'] == b['path'] and before.get(a['path']) == after.get(a['path']):
            continue  # also if a new limit makes something else of the same file
        # The files name other work by its id.  A new title there is no change here.
        waits = [w and [state.work[n]['id'] if n in state.work else n for n in w['after']] for state, w in ((was, b), (now, a))]
        if a and b and waits[0] == waits[1] and a == {**b, 'after': a['after']}:
            continue
        if a is None:
            if live(b) and b['agent'] != author and name not in renamed.values():
                breach('no-taking', 'removed %s, which %s holds', name, b['agent'])
            continue
        if a['state'] == 'unreadable':
            breach('plain-files', 'left %s in a form that is not understood', a['path'])
            continue
        new = [t for t in words(a) if t not in words(b)]
        said(a['path'], new, a)
        proper(a['path'], new)
        me = (author, author.partition('/')[2])  # a person who uses Backlog.md may go by the second part alone
        own = b is not None and b['state'] == 'held' and b['agent'] in me
        same = b is not None and name not in renamed and waits[0] == waits[1] and all(a.get(k) == b.get(k) for k in (
            'state', 'agent', 'until', 'goal', 'note', 'text'))
        taken = a['state'] == 'held' and not (b is not None and b['state'] == 'held' and b['agent'] == a['agent'])
        if taken and a['agent'] not in me:
            breach('own-choice', 'gave %s to %s, who did not take it', name, a['agent'])
        if live(b) and not own and not same and not (b['state'] == 'offered' and b['agent'] in (author, project)):
            breach('no-taking', 'changed %s, which %s holds', name, b['agent'])
        if a['state'] == 'done' and not own and (b or {}).get('state') != 'done' and (a.get('goal') or b and b['state'] in ('held', 'offered')):
            breach('no-taking', 'finished %s without holding it', name)
        if b is not None and b.get('goal') and a.get('goal') != b['goal'] and (
                live(b) or a['state'] in ('held', 'done') and b['state'] != 'done'):
            breach('fixed-goal', 'changed the goal of %s, which somebody works towards', name)
        for planner in sorted({a[k] for k in ('planned-by', 'goal-by') if a[k] not in ('', *me, (b or {}).get(k))}):
            breach('own-name', 'planned %s in the name of %s', name, planner)
        if a['state'] == 'done' and a.get('goal') and not a.get('note'):
            breach('shown-result', 'finished %s without saying what shows it', name)
        if a['state'] == 'held':
            if taken and c.missing(now, a) and (b or {}).get('state') != 'done':
                breach('in-order', 'took %s before what it waits for', name)
            if (taken or not live(b)) and sum(live(w) and w['state'] == 'held' and w['agent'] == a['agent'] for w in now.work.values()) > (
                    now.limit('most-work')):  # also if it renews a claim that had run out
                breach('own-task', 'holds more work at once than the board allows, with %s', name)
        if a['until'] and a['until'] != (b or {}).get('until') and c.moment(a['until']) - at > datetime.timedelta(
                hours=now.limit('longest-claim-hours'), minutes=5):
            breach('own-task', 'keeps %s from others for longer than the board allows', name)

    for path in sorted({p for p in {*before, *after} if before.get(p) != after.get(p)}):
        folder, name = re.match(r'(.*/)?(.*?)(?:\.md|\.yaml)?$', path, re.S).groups()
        if folder in ('seen/', c.PROJECTS) and name != project and not (known and name == c.numbered(known)):
            breach('own-name', 'changed %s, which belongs to %s', path, name)
        if folder == c.PROJECTS and path in after:
            p, old = now.projects.get(name, {}), was.projects.get(name, {})
            new = [t for t in [*c.told(p), p.get('repository'), p.get('title')] if t and t not in (
                name, *c.told(old), old.get('repository'), old.get('title'))]
            proper(path, new)
            if new and not now.only_for and p.get('public') != 'yes' and not agreed(p, at):
                breach('no-leaks', 'wrote about %s, which is not known to be public', name)
        if folder != c.MESSAGES:
            continue
        if path in before:
            old = was.messages.get(name)
            if path in after:
                breach('nothing-rewritten', 'changed message %s after it was sent', name)
            elif old and at - max(c.moment(m['sent']) for m in was.conversation(old)) < datetime.timedelta(
                    days=min(was.limit('keep-days'), was.limit('keep-open-days')), minutes=-5):
                breach('nothing-rewritten', 'removed message %s before its time', name)
            continue
        m = now.messages.get(name)
        if not m:
            continue
        # An answer or news of a task without a text only repeats a title that is there.
        titles = {x['about'] for x in was.messages.values()} | news(now)
        said('message ' + name, [t for t in words(m) if t not in titles], m)
        proper('message ' + name, [t for t in words(m) if t not in titles])
        talk = now.conversation(m)
        if not just_before(m['sent'], at):
            breach('nothing-rewritten', 'gave message %s a time at which it was not sent', name)
        if m['from'] != author:
            breach('own-name', 'sent message %s in the name of %s', name, m['from'])
        if m.get('decided-by') and not m.get('evidence'):
            breach('sourced-decisions', 'reported a decision of %s in message %s without a source', m['decided-by'], name)
        if len(talk) > now.limit('longest-talk') and m.get('state') not in c.FINAL:
            breach('no-endless-talk', 'went on with a conversation of %s messages', len(talk))
        recent = [x for x in now.messages.values() if x['from'] == m['from'] and not (x.get('work') or x.get('offer'))
                  and x.get('state') not in c.FINAL and c.moment(m['sent']) - datetime.timedelta(hours=1) < c.moment(x['sent'])
                  <= c.moment(m['sent'])]
        if len(recent) > now.limit('most-per-hour') and not (m.get('work') or m.get('offer')) and m.get('state') not in c.FINAL:
            breach('no-endless-talk', 'sent %s messages in an hour', len(recent))
    return out


def news(board):
    """The titles of the news that the tool sends about the tasks on a board."""
    return {(s + w['subject'])[:200] for s in SENT for w in board.work.values()}


def already(board):
    """The texts that are on a board."""
    return {t for e in [*board.messages.values(), *board.work.values(), *board.projects.values()] for t in c.told(e)} | news(board)


def settings(text):
    """A file with settings, without the line that Backlog.md adds when a person first uses it, however its lines end."""
    return re.sub(r'(?m)^backlog_data_version:.*\n?', '', (text or '').replace('\r\n', '\n'))


def agreed(entry, at):
    """Whether a person agreed to what was written in this step: `published` says when."""
    try:
        return just_before(entry.get('published') or '', at)
    except ValueError:
        return False


def just_before(text, at):
    """Whether this time in a file is that of a step, or not long before it."""
    return -LATE <= at - c.moment(text) <= datetime.timedelta(hours=1)


def usable(files):
    """Whether this tool can use the board.yaml among these files."""
    try:
        return bool(State({'board.yaml': files.get('board.yaml', '')}))
    except c.Failed:
        return False


def first_there(history, runs):
    """{words: when they first stood in a row on the board}, for these."""
    out: dict = {}
    for _, _, at, changes, _ in history if runs else ():
        for path, text in changes.items():
            for t in c.texts_in(path, text) if text is not None else ():
                for n in {len(run) for run in runs}:
                    out.update((run, at) for run in runs.intersection(c.in_a_row(t, n)) if run not in out)
    return out


def with_files(history, files):
    """These steps with the files before and after each of them.  Only one step has them at a time: all together would fill the memory."""
    for commit, author, at, changes, odd in history:
        before, files = files, put(files, changes)
        yield commit, author, at, before, files, odd


def put(files, changes):
    """The files of a board after these changes, {path: text, or None if it is gone}."""
    return {p: t for p, t in {**files, **changes}.items() if t is not None}


def outside(here, place, start, history, others, rules):
    """What the files alone cannot show: [(rail, commit, author, at, what happened)].

    This asks the git hosts what is public, and compares the texts with the private repositories next to this one, and with `others`,
    the other boards that this checkout knows.  `start` holds the files before the first step, and `rules` is the last board.yaml that
    could be used.
    """
    out, texts, after = [], {}, start
    known = already(State({**start, 'board.yaml': rules}))  # whoever says it once more tells nothing
    for commit, author, at, before, after, _ in with_files(history, start):
        here_now: list = []
        for path in [p for p in after if before.get(p) != after[p]]:
            entry, old = (c.entry_in(path, files.get(path)) for files in (after, before))
            if entry and entry.get('state') != 'unreadable':
                new = [t for t in words(entry) if t not in words(old)] if not agreed(entry, at) else []
            else:
                new = [after[path]] if path not in (*c.SETTINGS, 'README.md') and not path.startswith('seen/') else []
            for t in new:
                if t not in known:
                    texts.setdefault(t, (commit, author, at, path))
            here_now += words(entry) if entry else new
            here_now += [(s + entry['subject'])[:200] for s in SENT] if entry and 'subject' in entry else []
        known.update(here_now)
    if not history:
        return out
    commit, author, at, *_ = history[-1]
    board = State({**after, 'board.yaml': rules})
    board.address = place[0]
    if board.only_for and (here.public([place[0]])[place[0]] or board.open_to_strangers):
        out.append(('right-board', commit, author, at, 'left a board for private matters where everybody can read it'))
    declared = {n: p['repository'] for n, p in board.projects.items() if p.get('public') == 'yes' and isinstance(p.get('repository'), str)}
    answers = here.public(['https://' + r for r in declared.values()])
    out += [('no-leaks', commit, author, at, 'left %s on the board as public, but its host says that it is not' % n)
            for n, r in declared.items() if answers['https://' + r] is False and not board.only_for]
    board.others, hits = others, []
    for name in {c.project_of(author) for _, author, _, _ in texts.values()}:
        board.me = c.Me(name, '', declared.get(name, ''), public=name in declared)
        hits += c.copied(board, [t for t, (_, author, _, _) in texts.items() if c.project_of(author) == name],
                         {t: at for t, (_, _, at, _) in texts.items()})
    mine = c.repository(here.address()) if here.top else ''
    ours = {n for n, p in board.projects.items() if mine and p.get('repository') == mine and (n in declared or board.only_for)}
    own = {t for t, (_, author, _, _) in texts.items() if c.project_of(author) in ours}
    board.me = c.Me('', '', mine if c.within(board.only_for, *ours) else '')  # a private board can be for a project by its name
    order = {t: n for n, t in enumerate(texts)}
    for text, why in sorted({*hits, *c.private_in(here, board, list(texts), own)}, key=lambda hit: (order[hit[0]], hit[1])):
        commit, author, at, path = texts[text]
        out.append(('no-leaks', commit, author, at, 'wrote %s: %s' % (path, why)))
    return out


def steps(here, place, folder):
    """Each commit of the board: (commit, author, when, {path: its new text, or None}, what is wrong with the commit itself)."""
    def git(*args, **more):
        return c.git(*args, folder=folder, **more).stdout

    c.git('init', '-q', '--bare', folder)
    try:
        git('fetch', '-q', '--no-tags', '--', place[0], '+refs/heads/%s:refs/heads/board' % place[1], env=here.login)
    except c.Failed as e:
        raise c.Failed('The board at %s cannot be read: %s' % (c.shown(place), e))
    log = git('log', '--first-parent', '--reverse', '--format=%H%x09%T%x09%P%x09%at%x09%an', 'board').decode('utf-8', 'replace')
    rows: list = [row.split('\t', 4) for row in log.strip('\n').split('\n')]
    trees = [EMPTY, *(row[1] for row in rows)]
    # What changed from each tree to the next: a line with the two, and then for each file what changed and its name.
    parts = iter(git('diff-tree', '--stdin', '-r', '-z', '--no-renames', stdin=''.join(
        '%s %s\n' % pair for pair in zip(trees, trees[1:])).encode()).split(b'\0'))
    changes: list = []
    for part in parts:
        *heads, what = part.split(b'\n')
        changes += [[] for _ in heads]
        if what:
            _, mode, _, sha, kind = what.split()
            changes[-1].append((next(parts).decode('utf-8', 'replace'), None if kind == b'D' else sha if mode != b'160000' else b''))
    texts = {None: None, b'': '', **c.contents(folder, list({sha for step in changes for _, sha in step if sha}))}  # b'': another repository
    at = None
    for (commit, _, parents, when, author), step in zip(rows, changes):
        at, before = time_of(when), at
        yield commit, author, at or before or EARLY, {name: texts[sha] for name, sha in step}, [
            *(['joined two histories'] if ' ' in parents else []),
            *(['gave a step a time that cannot be right'] if not at or before and at < before - LATE or at > c.now() + LATE else [])]
        at = max(filter(None, (at if at and at <= c.now() + LATE else None, before)), default=None)


def time_of(seconds):
    """When a commit was made, as it says itself, or None if that cannot be."""
    try:
        return c.moment(c.stamp(datetime.datetime.fromtimestamp(int(seconds), datetime.timezone.utc)))
    except (ValueError, OverflowError, OSError):
        return None


def main(argv=None):
    c.say_anything()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--board', metavar='ADDRESS')
    ap.add_argument('--last', type=int, metavar='N', help='only the last N steps')
    a = ap.parse_args(argv)
    if a.last is not None and a.last < 1:
        ap.error('--last needs a number above 0')
    try:
        here, total, plain = c.Here(), 0, State({'board.yaml': 'format: %s\n' % c.FORMAT})
        known, chosen = c.places(here, a.board)
        missed = len(here.silent)  # each may have a board that nobody looked at
        if missed:
            print(c.unheard(here), file=sys.stderr)
        with tempfile.TemporaryDirectory(prefix='agent-board-') as folder:
            boards = [c.Board(p, os.path.join(folder, str(n)), lambda board: c.Me('nobody', 'nobody'), here) for n, p in enumerate(known)]
            whole: dict = {}
            for b in boards:
                b.look()
                try:
                    whole.update({} if b.broken else {b.place: list(steps(here, b.place, b.folder + '-steps'))})
                except c.Failed as e:
                    b.broken = str(e)
                b.first = functools.partial(first_there, whole.get(b.place, []))
            for place in known:
                if chosen not in (None, place):
                    continue
                found, problems, history, rules, older, start = [], [], [], None, 0, {}
                others = [b for b in boards if b.place != place]
                try:
                    history = whole.get(place) or list(steps(here, place, os.path.join(folder, 'steps')))
                    cut = max(0, len(history) - a.last) if a.last else 0
                    for step in history[:cut]:
                        start = put(start, step[3])
                        if 'board.yaml' in step[3] and usable(start):
                            rules = start['board.yaml']
                    history = history[cut:]
                    for commit, author, at, before, after, odd in with_files(history, start):
                        # While board.yaml cannot be used, the steps are checked by the one before.  Who broke it is told once.
                        was = {**before, 'board.yaml': rules} if rules and not usable(before) else before
                        broken = not usable(after)
                        if broken and not rules:
                            older, start = older + 1, after
                            continue
                        now = {**after, 'board.yaml': rules} if broken and before.get('board.yaml') == after.get('board.yaml') else after
                        rules = after['board.yaml'] if not broken else rules
                        found += [(rail, commit, author, at, text) for rail, text in breaches(was, now, author, at) + [
                            ('nothing-rewritten', text) for text in odd]]
                    problems += ['Not compared with another board: %s' % b.broken for b in others if b.broken]
                    if rules:
                        found += outside(here, place, start, history[older:], [b for b in others if not b.broken], rules)
                    else:
                        problems.append('No step was checked, because this coordinator.py cannot use any board.yaml that was there.')
                except c.Failed as e:  # what was found until now is told all the same, and the other boards are checked
                    problems.append(str(e))
                total, missed = total + len(found), missed + len(problems)
                for rail, commit, author, at, text in found:
                    print('%s: %s %s (%s, commit %s)' % (rail, c.mild(plain, author), c.mild(plain, text), c.day(c.stamp(at.astimezone(
                        datetime.timezone.utc))), commit[:12]))
                if history:
                    print('%s: %d steps checked, %s.%s' % (
                        c.shown(place), len(history) - older, '%d breaches' % len(found) if found else 'no breach',
                        ' %d steps before them are in another format, and were not checked.' % older if older else ''), flush=True)
                for problem in problems:
                    print('Error: %s' % problem, file=sys.stderr)
        return 3 if total else 1 if missed else 0
    except c.Failed as e:
        print('Error: %s' % e, file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
