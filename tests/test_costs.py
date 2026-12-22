"""Each call of an agent and each word that it reads costs its person money, so the tool says little, once, and at the right moment."""
import re

import coordinator as c


def test_an_inbox_with_nothing_new_is_two_short_lines(three):
    said = three.run(three.shop, 'inbox')
    assert 'Nothing is new' in said and len(said) < 160 and len(said.strip().splitlines()) == 2
    assert three.run(three.shop, 'inbox', '--quiet') == ''


def test_starting_and_finishing_work_are_the_only_calls_that_are_needed(three):
    three.run(three.web, 'tell', 'all', 'We have new brushes', '--text', 'They are in the shed.')
    before = len(three.git(three.shared / 'notes.git', 'rev-list', 'agent-board').split())
    said = three.run(three.shop, 'claim', 'Paint the door', '--goal', 'It is green')
    assert 'We have new brushes' in said and 'in the shed' not in said and said.rstrip().endswith('only your person can.')
    said = three.run(three.shop, 'done', 'Paint the door', '--note', 'See the photo')
    assert '| They are in the shed.' in said
    said = three.run(three.shop, 'claim', 'Paint the wall', '--goal', 'It is white')
    assert 'brushes' not in said and 'Other agents' not in said and '-web-' in three.file('seen/shop.yaml')
    assert len(three.git(three.shared / 'notes.git', 'rev-list', 'agent-board').split()) == before + 3


def test_nothing_is_shown_twice(three):
    three.run(three.shop, 'claim', 'Paint the door')
    for n in range(2):
        three.run(three.web, 'tell', 'all', 'News number %d' % n)
        said = three.run(three.shop, 'inbox')
        assert 'News number %d' % n in said and said.count('News number') == 1
    assert '  1 more' in said and 'Nothing is new' in three.run(three.shop, 'inbox')
    said = three.run(three.shop, 'done', 'Paint the door')
    assert said.count('News number') == 2 and 'News number' not in three.run(three.shop, 'inbox')
    # a question that somebody waits for is named until it is answered
    ident = three.sent(three.web, 'ask', 'shop', 'Which colour?', '--text', 'For the fence.')
    assert '| For the fence.' in three.run(three.shop, 'inbox')
    for _ in range(2):
        said = three.run(three.shop, 'inbox')
        assert 'Which colour?' in said and 'For the fence.' not in said and '[%s]' % ident in said


def test_what_was_not_shown_is_not_marked(three):
    three.limits('longest-inbox: 300\n')
    for n in range(3):
        three.run(three.web, 'tell', 'shop', 'Part %d' % n, '--text', 'x' * 200)
    assert three.run(three.shop, 'inbox').count('want of room') == 2
    three.run(three.shop, 'claim', 'Paint the door')
    assert three.file('seen/shop.yaml').count('-web-') == 1
    assert three.run(three.shop, 'done', 'Paint the door').count('x' * 200) == 1


def test_whoever_cannot_remember_is_told_how_to_mark(three):
    ident = three.sent(three.web, 'tell', 'shop', 'We have new brushes')
    assert 'seen ' + ident in three.run(three.shop, '--as', 'shop/ann', 'inbox')
    three.run(three.shop, '--as', 'shop/ann', 'seen', ident)
    assert 'brushes' not in three.run(three.shop, '--as', 'shop/ann', 'inbox')


def test_long_news_is_cut_and_a_message_to_me_is_not(three):
    text = 'word ' * 300
    ident = three.sent(three.web, 'tell', 'all', 'A long story', '--text', text)
    three.run(three.web, 'tell', 'shop', 'For you', '--text', text)
    said = three.run(three.shop, 'inbox')
    assert said.count('word') < 450 and re.search(r'\d+ more characters: show ' + ident, said)
    assert three.run(three.shop, 'show', ident).count('word') == 300


def test_what_an_agent_reads_at_its_start_never_changes(world):
    """Providers charge much less for a beginning that stays the same.  A date, a number or a name in it would end that for all that follows."""
    texts = [world.run(world.project(name), 'init').partition('AGENTS.md:')[2] for name in ('shop', 'web')]
    assert texts[0] == texts[1] != '' and len(texts[0]) < 600 and not re.search(r'\d|shop|web', texts[0].replace('python3', ''))
    helps = {world.run(world.work / name, '--help') for name in ('shop', 'web')}
    assert len(helps) == 1 and not re.search('shop|20[0-9][0-9]-', helps.pop())


def test_a_urgent_message_names_one_line_to_send(three):
    three.run(three.shop, 'project', '--wake', 'Write to the shop channel')
    said = three.run(three.web, 'ask', 'shop', 'Is the door open?', '--text', 'We are in front of it.', '--urgent')
    ident = said.partition('[')[2].partition(']')[0]
    assert 'send only that [%s] waits on the board' % ident in said and c.short(ident) == ident
