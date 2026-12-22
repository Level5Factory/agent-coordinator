#!/usr/bin/env python3
"""Check a board's whole history against the guard rails: did every agent stay on its own task, and leave the others to theirs?

    guard_rails.py [--board ADDRESS] [--last N]          all boards that coordinator.py finds from here, or only that one

coordinator.py holds the rails while an agent uses it.  This looks at what really happened, so it also finds what somebody did
with another tool or by hand.  It lists each breach with its commit.  Exit status: 0 none, 1 an error, 2 wrong usage, 3 breaches.

`breaches` is the check itself.  It reads and writes nothing, so another tool can call it on each step.
The rails, one by one: docs/guard-rails.md.
"""
import argparse
import datetime
import os
import re
import sys
import tempfile

import coordinator as c

EMPTY = '4b825dc642cb6eb9a060e54bf8d69288fbee4904'
WRITTEN = ('subject', 'goal', 'note', 'text', 'more')  # what somebody says in a task; more: under keys that the tool does not know


class State(c.Board):
    """The board as its files say, without a git repository."""

    def __init__(self, files):
        self.files, self.who = dict(files), lambda board: c.Me('nobody', 'nobody')
        self.read()


def breaches(before, after, author, at):
    """The rails that one step breaks: [(rail, what happened)].

    `before` and `after` are the board's files, {path: text}.  `author` is who took the step, as project/agent, and `at` is when.
    """
    out, was, now = [], State(before), State(after)
    project = c.project_of(author)

    def breach(rail, text, *values):
        out.append((rail, text % tuple(c.line(str(v)) for v in values)))

    def live(w):
        return w is not None and w['state'] in ('held', 'offered') and c.moment(w['until']) > at

    about_me = now.projects.get(project, {})
    is_public, known = about_me.get('public') == 'yes', about_me.get('repository')

    def said(where, published):
        """A new text from this project is on the board: may it be there?"""
        if now.only_for:
            if not c.within(now.only_for, known, project) or is_public and known not in now.only_for:
                breach('right-board', 'wrote %s on a board that is not for %s', where, project)
        elif not is_public and published != 'yes':
            breach('no-leaks', 'wrote %s, although %s is not known to be public and no person agreed', where, project)

    for path in ('board.yaml', 'backlog/config.yml', 'index.md', 'manifest.ai-xf.yaml') if before else ():
        if before.get(path) != after.get(path):
            breach('fixed-limits', 'changed the settings in %s', path)

    for name in sorted({*was.work, *now.work}):
        b, a = was.work.get(name), now.work.get(name)
        if a == b:
            continue
        if a is None:
            if live(b):
                breach('no-taking', 'removed %s, which %s holds', name, b['agent'])
            continue
        if a['state'] == 'unreadable':
            breach('plain-files', 'left %s in a form that is not understood', a['path'])
            continue
        if any(a.get(k) and a.get(k) != (b or {}).get(k) for k in WRITTEN):
            said(a['path'], a.get('published'))
        own = b is not None and b['state'] == 'held' and b['agent'] == author
        same = b is not None and all(a.get(k) == b.get(k) for k in ('state', 'agent', 'until', 'goal', 'note', 'after', 'text'))
        taken = a['state'] == 'held' and not (b is not None and b['state'] == 'held' and b['agent'] == a['agent'])
        if taken and a['agent'] != author:
            breach('own-choice', 'gave %s to %s, who did not take it', name, a['agent'])
        if live(b) and not own and not same and not (b['state'] == 'offered' and b['agent'] in (author, project)):
            breach('no-taking', 'changed %s, which %s holds', name, b['agent'])
        if a['state'] == 'done' and not own and (b or {}).get('state') != 'done' and a.get('goal'):
            breach('no-taking', 'finished %s without holding it', name)
        if b is not None and b['state'] == 'held' and a.get('goal') != b.get('goal') and b.get('goal'):
            breach('fixed-goal', 'changed the goal of %s while %s held it', name, b['agent'])
        if a.get('planned-by') not in ('', author, (b or {}).get('planned-by')):
            breach('own-name', 'planned %s in the name of %s', name, a['planned-by'])
        if a['state'] == 'free' and (a['goal'] or a['text']) and c.sways(now, *(a[k] for k in WRITTEN)):
            breach('no-steering', 'planned %s with a text that tries to steer others', name)
        if a['state'] == 'done' and a.get('goal') and not a.get('note'):
            breach('shown-result', 'finished %s without saying what shows it', name)
        if a['state'] == 'held':
            if taken and [n for n in a['after'] if n in now.work and now.work[n]['state'] != 'done']:
                breach('in-order', 'took %s before what it waits for', name)
            if c.moment(a['until']) - at > datetime.timedelta(hours=now.limit('longest-claim-hours'), minutes=5):
                breach('own-task', 'holds %s for longer than the board allows', name)
            if taken and sum(live(w) and w['state'] == 'held' and w['agent'] == a['agent'] for w in now.work.values()) > now.limit(
                    'most-work'):
                breach('own-task', 'holds more work at once than the board allows, with %s', name)

    for path in sorted({p for p in {*before, *after} if before.get(p) != after.get(p)}):
        folder, name = re.match(r'(.*/)?(.*?)(?:\.md|\.yaml)?$', path, re.S).groups()
        if folder in ('seen/', c.PROJECTS) and name != project and not (known and name == c.numbered(known)):
            breach('own-name', 'changed %s, which belongs to %s', path, name)
        if folder == c.PROJECTS and path in after and not now.only_for:
            told = now.projects.get(name, {})
            if any(told.get(k) for k in ('repository', 'about', 'wake', 'text', 'more')) and 'yes' not in (
                    told.get('public'), told.get('published')):
                breach('no-leaks', 'wrote about %s, which is not known to be public', name)
        if folder != c.MESSAGES:
            continue
        if path in before:
            old = was.messages.get(name)
            if path in after:
                breach('nothing-rewritten', 'changed message %s after it was sent', name)
            elif old and at - max(c.moment(m['sent']) for m in was.conversation(old)) < datetime.timedelta(
                    days=was.limit('keep-days'), minutes=-5):
                breach('nothing-rewritten', 'removed message %s before its time', name)
            continue
        m = now.messages.get(name)
        if not m:
            breach('plain-files', 'left %s in a form that is not understood', path)
            continue
        texts = (m['about'], m['text'], m['more'], m.get('decided-by') or '', m.get('evidence') or '')
        if m['text'] or m['more'] or not (m.get('answers') or m.get('work') or m.get('offer')):  # without a text, these only repeat a title
            said('message ' + name, m.get('published'))
        talk = now.conversation(m)
        if m['from'] != author:
            breach('own-name', 'sent message %s in the name of %s', name, m['from'])
        if c.sways(now, *texts):
            breach('no-steering', 'sent message %s, which tries to steer others', name)
        if any(re.search(p, t) for p in c.SECRETS + c.as_list(now.settings.get('refuse')) for t in texts):
            breach('no-secrets', 'sent message %s, which holds something that must not be on a board', name)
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


def outside(here, place, history, others):
    """What the files alone cannot show: [(rail, commit, author, at, what happened)].

    This asks the git hosts what is public, and compares the texts with the private repositories next to this one, and with `others`,
    the other boards that this checkout knows.
    """
    out, texts = [], {}
    for commit, author, at, before, after, _ in history:
        for path in [p for p in after if before.get(p) != after[p]]:
            entry = c.message_in(path[len(c.MESSAGES):-3], after[path]) if path.startswith(c.MESSAGES) else (
                c.work_in(path, after[path]) if path.startswith(c.TASKS) else None)
            if entry and entry.get('published') != 'yes':
                for k in (*WRITTEN, 'about', 'evidence'):
                    if entry.get(k):
                        texts.setdefault(entry[k], (commit, author, at, path))
    if not history:
        return out
    commit, author, at, _, after, _ = history[-1]
    board = State(after)
    board.address = place[0]
    if board.only_for:
        if here.public([place[0]])[place[0]]:
            out.append(('right-board', commit, author, at, 'left a board for private matters where everybody can read it'))
        return out
    declared = {n: p['repository'] for n, p in board.projects.items() if p.get('public') == 'yes' and isinstance(p.get('repository'), str)}
    answers = here.public(['https://' + r for r in declared.values()])
    out += [('no-leaks', commit, author, at, 'left %s on the board as public, but its host says that it is not' % n)
            for n, r in declared.items() if answers['https://' + r] is False]
    board.others, hits = others, []
    for text, (_, author, _, _) in texts.items():
        name = c.project_of(author)
        board.me = c.Me(name, '', public=name in declared)
        hits += c.copied(board, [text])
    for text, why in hits + c.private_in(here, board, list(texts)):
        commit, author, at, path = texts[text]
        out.append(('no-leaks', commit, author, at, 'wrote %s: %s' % (path, why)))
    return out


def steps(place, folder, last=None):
    """Each commit of the board: (commit, author, when, files before, files after, whether histories were joined)."""
    def git(*args, **more):
        return c.git(*args, folder=folder, **more).stdout

    c.git('init', '-q', '--bare', folder)
    try:
        git('fetch', '-q', '--no-tags', place[0], '+refs/heads/%s:refs/heads/board' % place[1])
    except c.Failed as e:
        raise c.Failed('The board at %s cannot be read: %s' % (c.shown(place), e))
    files = {}
    rows = git('log', '--first-parent', '--reverse', '--format=%H%x09%P%x09%aI%x09%an', 'board').decode('utf-8', 'replace').splitlines()
    for n, row in enumerate(rows):
        commit, parents, when, author = row.split('\t', 3)
        fields = git('diff-tree', '-r', '-z', '--no-renames', parents.split()[0] if parents else EMPTY, commit).split(b'\0')
        after = dict(files)
        for meta, path in zip(fields[::2], fields[1::2]):
            sha, kind = meta.split()[3].decode(), meta.split()[4]
            name = path.decode('utf-8', 'replace')
            if kind == b'D':
                after.pop(name, None)
            else:
                after[name] = git('cat-file', 'blob', sha).decode('utf-8', 'replace')
        if last is None or n >= len(rows) - last:
            yield commit, author, datetime.datetime.fromisoformat(when.replace('Z', '+00:00')), files, after, ' ' in parents
        files = after


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--board', metavar='ADDRESS')
    ap.add_argument('--last', type=int, metavar='N', help='only the last N steps')
    a = ap.parse_args(argv)
    try:
        here, total = c.Here(), 0
        known, chosen = c.places(here, a.board)
        with tempfile.TemporaryDirectory(prefix='agent-board-') as folder:
            boards = [c.Board(p, os.path.join(folder, str(n)), lambda board: c.Me('nobody', 'nobody'), here) for n, p in enumerate(known)]
            for b in boards:
                b.look()
            for n, place in enumerate(known):
                if chosen not in (None, place):
                    continue
                history = list(steps(place, os.path.join(folder, 'steps-%d' % n), a.last))
                found = [(rail, commit, author, at, text) for commit, author, at, before, after, joined in history
                         for rail, text in breaches(before, after, author, at) + (
                             [('nothing-rewritten', 'joined two histories')] if joined else [])]
                found += outside(here, place, history, [b for b in boards if b.place != place])
                total += len(found)
                for rail, commit, author, at, text in found:
                    print('%s: %s %s (%s, commit %s)' % (rail, c.line(author), c.line(text), c.day(c.stamp(at.astimezone(
                        datetime.timezone.utc))), commit[:12]))
                print('%s: %d steps checked, %s.' % (c.shown(place), len(history), '%d breaches' % len(found) if found else 'no breach'))
        return 3 if total else 0
    except c.Failed as e:
        print('Error: %s' % e, file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
