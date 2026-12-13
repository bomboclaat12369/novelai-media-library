"""A seven-night engagement, resolved only by work the career actually performed."""
from . import management

# Coverage applies to one shift. Signed reservations always take priority.
ROUTES = {
    'host': ('The regulars’ table', ('lounge', 'lounge', 'lounge'),
             ('Host a table', 'Bring the regulars back', 'Host the weekend reception')),
    'talent': ('The talent showcase', ('train', 'room', 'room'),
               ('Spend a night in rehearsal', 'Trial a private showcase', 'Headline the weekend showcase')),
    'studio': ('From set to stage', ('studio', 'lounge', 'room'),
               ('Back a booked shoot', 'Host the preview', 'Take the headline booking')),
    'resort': ('The guest list', ('resort', 'lounge', 'lounge'),
              ('Back a booked stay', 'Meet the returning guests', 'Host the weekend reception')),
}
OFFSETS = (0, 2, 6, 7)
FEES = ((30, 30), (55, 95), (95, 170))


def options(state, owner):
    role = management.assignment(state, owner)
    return [route for route in ROUTES if route in ('host', 'talent') or route == role]


def step_offer(route, step, term, recovery):
    step = min(2,step)
    role = ROUTES[route][1][step]
    if recovery:
        role = 'train'
    target = 60 if term == 'stretch' else 1
    if role in ('train', 'studio', 'resort'):
        target = 0
    fee = (35 if step == 1 else 65) if recovery else FEES[step][term == 'stretch']
    if term == 'album':
        fee = 25
    title = ('Rehearse a replacement set' if step == 1 else 'Play the makeup date') if recovery else ROUTES[route][2][step]
    if recovery and step == 2:
        role, target = 'lounge', 1
    return dict(title=title, role=role, target=target, fee=fee, voucher=term=='album')


def current(state):
    week = state.get('engagement')
    if not week or len(week['receipts']) == len(OFFSETS) or (len(week['receipts'])==3 and week['receipts'][2]['met']):
        return None
    step = len(week['receipts'])
    recovery = step > 0 and not week['receipts'][-1]['met']
    due = max(week['start'] + OFFSETS[step], week['receipts'][-1]['day'] + 1 if step else 0)
    return dict(step=step, due=due, recovery=recovery,
                terms={term: step_offer(week['route'], step, term, recovery)
                       for term in (('standard',) if step == 0 or recovery else
                                    ('standard','stretch','album') if step==2 else ('standard','stretch'))})


def planner(state):
    week = state.get('engagement')
    roster = {p:management.assignment(state,p) for p in state['people']}
    positions = {role:[p for p,r in roster.items() if r==role] for role in ('room','lounge')}
    return {
        'date': current(state),
        'leads': {p: {'shift':shift,'routes':[r for r in ROUTES if r in ('host','talent',shift)],
                      'coverage': {r: coverage(state,p,r,roster,positions) for r in ('room','train','lounge','studio','resort')}
                                  if not week or p==week['owner'] else {}}
                  for p,shift in roster.items()},
        'routes': {key: {'name':route[0], 'dates':route[2], 'opening':step_offer(key,0,'standard',False)}
                   for key,route in ROUTES.items() if not week or week['route']==key},
    }


def coverage(state, owner, role, roster=None, positions=None):
    shift = roster[owner] if roster else management.assignment(state,owner)
    if shift == role:
        return {}
    if {shift,role} & {'studio','resort'}:
        return None
    changes = {owner:role}
    if role in ('room','lounge'):
        others = positions[role] if positions is not None else [p for p in state['people'] if management.assignment(state,p) == role]
        capacity = state['facilities']['rooms' if role == 'room' else 'lounge']
        if len(others) > capacity:
            return None
        if len(others) == capacity:
            changes[others[0]] = shift
    return changes


def commit(state, owner, route, term, approved_shifts):
    from .engine import RuleError, prep_only, record
    prep_only(state)
    week = state.get('engagement')
    if not week:
        if owner not in state['people'] or route not in options(state, owner):
            raise RuleError('Choose an available lead and a route.')
        week = state['engagement'] = dict(start=state['day'], owner=owner, route=route, receipts=[], pending=None)
    elif owner != week['owner'] or route != week['route']:
        raise RuleError('This date belongs to the lead you booked.')
    stage = current(state)
    if not stage or week['pending'] or state['day'] < stage['due'] or term not in stage['terms']:
        raise RuleError('This calendar date is not available to book.')
    offer = stage['terms'][term]
    shifts = coverage(state,week['owner'],offer['role'])
    if shifts is None or shifts != approved_shifts:
        raise RuleError('The staffing changed. Review the current date and its coverage.')
    week['pending'] = dict(day=state['day'], term=term, shifts=shifts)
    record(state, 'engagement_accepted', owner=week['owner'], route=week['route'], step=stage['step'], term=term)


def settle(state):
    from .engine import record
    week = state.get('engagement')
    if not week or not week['pending']:
        return None
    stage = current(state)
    night, pending = state['night'], week['pending']
    offer = stage['terms'][pending['term']]
    owner = week['owner']
    earned = night['earnings'].get(owner, 0)
    role = night['assignments'][owner]
    worked = role == 'train' or night['energy_spent'].get(owner, 0) > 0
    met = pending['day'] == state['day'] and role == offer['role'] and worked and earned >= offer['target']
    amount = offer['fee'] if met else 0
    covers = [p for p,r in pending['shifts'].items() if p != owner and night['assignments'][p] == r]
    receipt = dict(day=state['day'], term=pending['term'], role=role, earnings=earned, met=met, paid=amount, covers=covers)
    week['receipts'].append(receipt)
    week['pending'] = None
    night['revenue'] += amount
    night['earnings'][owner] += amount
    if met and offer['voucher']:
        state['pack_vouchers'] += 1
        state['milestones'].append('weekend_album')
        night.setdefault('voucher_rewards',[]).append({'source':'milestone','milestone':'weekend_album','amount':1})
        record(state,'milestone_earned',milestone='weekend_album',standard_vouchers=1)
    if role in ('studio','resort'):
        night['department_revenue'] += amount
    record(state, 'engagement_settled', owner=owner, route=week['route'], step=stage['step'], **receipt)
    return dict(owner=owner, title=offer['title'], **receipt)


def validate(state):
    w = state.get('engagement')
    if 'engagement' not in state:
        return
    if (not isinstance(w, dict) or w['owner'] not in state['people'] or w['route'] not in ROUTES
            or type(w['start']) is not int or not 1 <= w['start'] <= state['day']
            or not isinstance(w['receipts'], list) or len(w['receipts']) > 4
            or len(w['receipts'])==4 and w['receipts'][2]['met']):
        raise ValueError('Invalid engagement.')
    prev = w['start'] - 1
    for i, r in enumerate(w['receipts']):
        recovery = i > 0 and not w['receipts'][i-1]['met']
        if (type(r['day']) is not int or not max(prev+1,w['start']+OFFSETS[i]) <= r['day'] < state['day']
                or type(r['met']) is not bool or r['term'] not in ('standard','stretch','album')
                or r['term']=='album' and i!=2
                or (i == 0 or recovery) and r['term'] != 'standard'
                or r['role'] not in ('room','lounge','studio','resort','rest','train')
                or type(r['earnings']) is not int or r['earnings'] < 0
                or not isinstance(r.get('covers'),list) or len(r['covers'])>1 or any(p not in state['people'] for p in r['covers'])
                or r['paid'] != (step_offer(w['route'], i, r['term'], recovery)['fee'] if r['met'] else 0)):
            raise ValueError('Invalid engagement receipt.')
        prev = r['day']
    if w['pending'] is not None:
        stage = current(state)
        if not stage or w['pending']['day'] != state['day'] or state['day'] < stage['due'] or w['pending']['term'] not in stage['terms']:
            raise ValueError('Invalid engagement date.')
        shifts = w['pending']['shifts']
        if not isinstance(shifts,dict) or len(shifts)>2 or any(p not in state['people'] or r not in ('room','lounge','train','rest') for p,r in shifts.items()):
            raise ValueError('Invalid engagement coverage.')
