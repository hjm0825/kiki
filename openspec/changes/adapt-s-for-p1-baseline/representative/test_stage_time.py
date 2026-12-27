"""从冻结清单构造第三段时限反例，不依赖实采目录。"""
import pytest

import stage_review as review


HOUR = 3_600_000_000_000


@pytest.fixture
def sample():
    grant = review.read(review.HERE/'time-extension.json')
    anchor = grant['anchor']
    ready = review.read(review.HERE/'integration-ready.json')
    ticket = dict(stage_index=2, selection=review.digest(review.read(review.HERE/'selection.json')),
                  scope=sorted(row['cid'] for row in ready['records'] if row['category'] >= 'S05'),
                  blocked=ready['blocked'], time_extension=grant, preview_only=False, used_ns=28*HOUR-1)
    return (ticket, [dict(elapsed_ns=5)], dict(time_limit_ns=28*HOUR, time_approval=review.digest(grant),
                                             used_ns=28*HOUR+4),
            {(anchor['source'], anchor['budget'], anchor['used_ns'])})


@pytest.mark.parametrize('fault', ['anchor','stage','scope','blocked','marker','limit','elapsed',
                                   'after','reset','closing','preview','grant'])
def test_last_dispatch_cannot_be_followed_by_another(sample, fault):
    assert review.check_time(*sample)==28
    ticket, cars, summary, closures = sample
    if fault=='anchor':
        closures.clear()
    if fault=='stage':
        ticket['stage_index']=1
    if fault=='scope':
        ticket['scope'].pop()
    if fault=='blocked':
        ticket['blocked'].pop()
    if fault=='marker':
        summary['time_approval']='changed'
    if fault=='limit':
        summary['time_limit_ns']+=1
    if fault=='elapsed':
        cars[0]['elapsed_ns']=0
        summary['used_ns']-=5
    if fault=='after':
        cars.append(dict(elapsed_ns=1))
        summary['used_ns']+=1
    if fault=='reset':
        ticket['used_ns']=0
        summary['used_ns']=5
    if fault=='closing':
        summary['used_ns']+=1
    if fault=='preview':
        ticket['preview_only']=True
    if fault=='grant':
        ticket['time_extension']['added_hours']=5
    with pytest.raises(ValueError):
        review.check_time(*sample)


def test_historical_ticket_keeps_24_hours():
    ticket = dict(used_ns=24*HOUR-1)
    cars = [dict(elapsed_ns=1)]
    summary = dict(used_ns=24*HOUR)
    assert review.check_time(ticket, cars, summary, set())==24
    with pytest.raises(ValueError):
        review.check_time(ticket, cars, dict(summary, time_limit_ns=28*HOUR), set())
    with pytest.raises(ValueError):
        review.check_time(dict(used_ns=24*HOUR), cars, dict(used_ns=24*HOUR+1), set())
