"""Runs coordinator.py or guard_rails.py as if a git host had said which repositories are public.  No test asks a real host.

PUBLIC and PRIVATE hold names of repositories.  The host does not know any other.  ASKED is a file that notes each question.
A stranger can read those in STRANGERS.  With TOMORROW it is a day later.
"""
import io
import json
import os
import pathlib
import sys
import threading
import urllib.error

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import coordinator  # noqa: E402
import guard_rails  # noqa: E402


one_at_a_time = threading.Lock()  # the tool asks for several at once, and on Windows one note can then overwrite another


def urlopen(ask, timeout):
    name = ask.full_url.rpartition('/')[2]
    with one_at_a_time, open(os.environ['ASKED'], 'a', encoding='utf-8') as f:
        f.write(ask.full_url + '\n')
    if name not in os.environ['PUBLIC'].split() + os.environ['PRIVATE'].split():
        raise urllib.error.HTTPError(ask.full_url, 403, 'not now', None, None)
    return io.BytesIO(json.dumps({'private': name not in os.environ['PUBLIC'].split()}).encode())


today = coordinator.now()
if 'TOMORROW' in os.environ:
    coordinator.now = lambda: today + coordinator.datetime.timedelta(days=1)
coordinator.HOSTS['local'] = ('https://host.example.com/%s', coordinator.HOSTS['github.com'][1])  # where the tests keep repositories
setattr(coordinator.urllib.request, 'urlopen', urlopen)
coordinator.stranger = lambda url: coordinator.folder_name(url) in os.environ.get('STRANGERS', '').split()
sys.exit((guard_rails if sys.argv[1] == 'guard_rails' else coordinator).main(sys.argv[2:]))
