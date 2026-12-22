"""Runs coordinator.py or guard_rails.py as if a git host had said which repositories are public.  No test asks a real host.

PUBLIC and PRIVATE hold names of repositories.  The host does not know any other.  ASKED is a file that notes each question.
With TOMORROW it is a day later.
"""
import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import coordinator  # noqa: E402
import guard_rails  # noqa: E402


def public(address):
    name = coordinator.repository(address).rpartition('/')[2]
    with open(os.environ['ASKED'], 'a', encoding='utf-8') as f:
        f.write(name + '\n')
    return True if name in os.environ['PUBLIC'].split() else False if name in os.environ['PRIVATE'].split() else None


today = coordinator.now()
if 'TOMORROW' in os.environ:
    coordinator.now = lambda: today + coordinator.datetime.timedelta(days=1)
coordinator.HOSTS['local'] = coordinator.HOSTS['github.com']  # so that it is asked at all
coordinator.public = public
sys.exit((guard_rails if sys.argv[1] == 'guard_rails' else coordinator).main(sys.argv[2:]))
