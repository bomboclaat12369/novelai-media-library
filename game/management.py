"""Shared calendar, department contracts and configurable business progression.

All choices here are game rules, never attributes inferred from library photos.
Department reservations are inclusive day ranges on the club's one clock.
"""
from __future__ import annotations
import copy
import random
from .catalog import stable
from . import department_ops as ops, evolution, flavor

PROFILES = {
    'host': {'name': 'Welcoming', 'focus': 'club', 'bonus': .04},
    'creator': {'name': 'Methodical', 'focus': 'studio', 'bonus': .04},
    'concierge': {'name': 'Attentive', 'focus': 'resort', 'bonus': .04},
}
PROJECTS = {
    'portrait': {'name': 'Portrait session', 'days': 1, 'fee': 45, 'pay': 205, 'packs': 0, 'energy': 30, 'risk': .05},
    'editorial': {'name': 'Editorial series', 'days': 2, 'fee': 110, 'pay': 480, 'packs': 1, 'energy': 30, 'risk': .12},
    'campaign': {'name': 'Feature campaign', 'days': 3, 'fee': 240, 'pay': 850, 'packs': 1, 'energy': 32, 'risk': .18},
    'solo_film': {'name': 'Solo film', 'days': 2, 'fee': 125, 'pay': 520, 'packs': 1, 'energy': 32, 'risk': .14},
    'feature_film': {'name': 'Adult feature', 'days': 3, 'fee': 255, 'pay': 900, 'packs': 1, 'energy': 35, 'risk': .20},
    'commission': {'name': 'High-budget commission', 'days': 4, 'fee': 350, 'pay': 1450, 'packs': 2, 'energy': 36, 'risk': .22},
}
STAYS = {
    'retreat': {'name': 'Quiet retreat', 'days': 2, 'fee': 60, 'rate': 155, 'energy': 27, 'expectation': 55},
    'weekend': {'name': 'Signature weekend', 'days': 3, 'fee': 110, 'rate': 190, 'energy': 32, 'expectation': 65},
    'residence': {'name': 'Private residence', 'days': 4, 'fee': 220, 'rate': 240, 'energy': 38, 'expectation': 78},
    'vip': {'name': 'VIP stay', 'days': 3, 'fee': 240, 'rate': 300, 'energy': 38, 'expectation': 82},
}
BOOKING_GOALS = {'commission': ('studio', 6, 'successful Studio shoots'), 'vip': ('resort', 3, 'completed return visits')}
DEPARTMENTS = {
    'studio': {'name': 'Studio', 'price': 650, 'upkeep': 14, 'capacity': 1},
    'resort': {'name': 'Resort', 'price': 1250, 'upkeep': 24, 'capacity': 1},
}
RESERVATION_HORIZON = 14
DECISIONS = {
    'booking': {'title': 'A last-minute sex booking', 'detail': "A customer's here for pussy and has $55 ready. Taking the booking costs one working club host 10 energy.",
                'revenue': 55, 'energy': 10, 'roles': ('room', 'lounge'),
                'options': [{'id': 'accept', 'label': 'Accept · +$55, −10 energy'}, {'id': 'decline', 'label': 'Keep the prepared schedule'}], 'default': 'decline'},
    'hospitality': {'title': 'Put something back into the team', 'detail': 'A $25 refreshment break restores 12 energy to everyone working. Or keep cash available for tomorrow.',
                    'cost': 25, 'restore_energy': 12,
                    'options': [{'id': 'refresh', 'label': 'Host a break · −$25, +12 energy'}, {'id': 'decline', 'label': 'Keep the cash reserve'}], 'default': 'decline'},
    'promotion': {'title': 'A local showcase invitation', 'detail': 'Spend $35 on a feature to add two reputation and improve demand for the next three nights.',
                  'cost': 35,
                  'options': [{'id': 'promote', 'label': 'Book the feature · −$35'}, {'id': 'decline', 'label': 'Grow by word of mouth'}], 'default': 'decline'},
}
for _kind, _pay, _energy, _roles in (
    ('anal_extra', 65, 12, ('room',)),
    ('creampie_extra', 70, 14, ('room',)),
    ('extension', 85, 18, ('room', 'lounge')),
    ('lounge_round', 40, 6, ('lounge',)),
):
    _title, _detail = flavor.EVENTS[_kind][0]
    DECISIONS[_kind] = {'title': _title, 'detail': _detail, 'revenue': _pay, 'energy': _energy, 'roles': _roles,
        'options': [{'id': 'accept', 'label': f'Accept · +${_pay}, −{_energy} energy'}, {'id': 'decline', 'label': 'Pass on the extra'}], 'default': 'decline'}
for _kind, _title, _pay, _energy in (
    ('second_round', 'The client wants a second round', 45, 8),
    ('third_round', 'The client wants a third round', 60, 12),
):
    DECISIONS[_kind] = {'title': _title, 'detail': 'Another round for the same client.',
        'revenue': _pay, 'energy': _energy, 'roles': ('room',), 'default': 'decline',
        'options': [{'id': 'accept', 'label': f'Accept · +${_pay}, −{_energy} energy'},
                    {'id': 'decline', 'label': 'Finish the booking'}]}
for _kind, _title, _pay, _energy in (
    ('second_worker', 'A client wants a second worker', 95, 8),
    ('second_client', 'Another client wants to join', 75, 10),
):
    DECISIONS[_kind] = {'title': _title, 'detail': _title, 'revenue': _pay, 'energy': _energy,
        'partner_energy': 10 if _kind=='second_worker' else 0, 'default': 'decline', 'roles': ('room',),
        'options': [{'id':'accept','label':f'Accept · +\u0024{_pay}'},{'id':'decline','label':'Keep this booking private'}]}
for _kind, _cost, _energy, _loyalty in (('team_meal', 40, 20, 0), ('regular_perk', 20, 0, 4)):
    _title, _detail = flavor.EVENTS[_kind][0]
    DECISIONS[_kind] = {'title': _title, 'detail': _detail, 'cost': _cost, 'restore_energy': _energy, 'loyalty': _loyalty,
        'options': [{'id': 'refresh' if _energy else 'perk', 'label': f'Order food · −${_cost}, +{_energy} energy' if _energy else f'Offer perk · −${_cost}, +{_loyalty} repeat business'},
                    {'id': 'decline', 'label': 'Keep the cash reserve'}], 'default': 'decline'}

OPPORTUNITIES = ('booking', 'promotion', 'anal_extra', 'extension', 'creampie_extra', 'lounge_round')
DECISIONS.update(ops.EVENTS)
TEAM_CHOICES = ('hospitality', 'regular_perk', 'team_meal')


def ensure(state):
    """Add schema-2 fields without overwriting any earned schema-1 values."""
    state.setdefault('departments', {'studio': 0, 'resort': 0})
    state.setdefault('contracts', [])
    state.setdefault('contract_counter', 0)
    state.setdefault('reputation', 0)
    state.setdefault('loyalty', 0)
    state.setdefault('promotion_until', 0)
    state.setdefault('preferred_night_speed', (state.get('night') or {}).get('speed', 1))
    state.setdefault('saved_plans', {})
    state.setdefault('pack_vouchers', 0)
    state.setdefault('milestones', [])
    state.setdefault('narrative', {'schema': 1, 'characters': {}, 'events': [], 'choices': {}})
    state['totals'].setdefault('studio_completed', 0)
    state['totals'].setdefault('resort_completed', 0)
    state['totals'].setdefault('contract_revenue', 0)
    for owner, worker in state['people'].items():
        worker.setdefault('profile', tuple(PROFILES)[stable(owner) % len(PROFILES)])
        worker.setdefault('skills', {'club': 0, 'studio': 0, 'resort': 0})
        worker.setdefault('training', 'club')
    if state.get('night'):
        state['night'].setdefault('decisions', [])
        state['night'].setdefault('department_revenue', 0)
        state['night'].setdefault('decision_costs', 0)
        state['night'].setdefault('activities', {})
    return state


def reservations(state, owner=None, day=None):
    day = state['day'] if day is None else day
    return [c for c in state['contracts'] if c['status'] == 'active' and day in ops.reservation_nights(c)
            and (owner is None or owner in ops.cast(c))]


def assignment(state, owner, day=None):
    booked = reservations(state, owner, day)
    if booked:
        return booked[0]['department']
    date = state.get('engagement',{}).get('pending')
    if date and date['day'] == (state['day'] if day is None else day):
        if owner in date['shifts']:
            return date['shifts'][owner]
    if day in (None,state['day']) and owner in (state.get('night') or {}).get('suggested_rest',[]):
        return 'rest'
    return state['people'][owner]['role']


def club_staffing_conflicts(state):
    reserved = {p for contract in reservations(state) for p in ops.cast(contract)}
    conflicts = []
    for role, facility in (('room', 'rooms'), ('lounge', 'lounge')):
        owners = [owner for owner in state['people'] if owner not in reserved and assignment(state,owner) == role]
        capacity = state['facilities'][facility]
        if len(owners) > capacity:
            conflicts.append({'role': role, 'capacity': capacity, 'owners': owners})
    return conflicts


def skill_bonus(worker, department):
    profile = PROFILES.get(worker.get('profile'), PROFILES['host'])
    return min(.16, worker.get('skills', {}).get(department, 0) / 1500) + (profile['bonus'] if profile['focus'] == department else 0)


def opening_progress(state):
    return {'studio': {'night': (state['day'], 4), 'bookings': (state['totals']['services'], 18)},
            'resort': {'studio': (state['departments']['studio'], 1), 'projects': (state['totals']['studio_completed'], 2)}}


def unlocks(state):
    return {department: all(current >= target for current, target in goals.values())
            for department, goals in opening_progress(state).items()}


def booking_goals(state):
    counts = dict.fromkeys(BOOKING_GOALS, 0)
    tonight = counts.copy()
    for contract in state['contracts']:
        if contract['status'] != 'completed':
            continue
        if contract['department'] == 'studio' and contract.get('success') is True:
            kind = 'commission'
        elif contract['department'] == 'resort' and contract.get('guest', {}).get('visit', 0) > 1:
            kind = 'vip'
        else:
            continue
        counts[kind] += 1
        if contract['end'] == state['day']:
            tonight[kind] += 1
    return {kind: {'department': dept, 'current': counts[kind], 'target': target, 'unit': unit,
                   'earned_tonight': counts[kind] - tonight[kind] < target <= counts[kind]}
            for kind, (dept, target, unit) in BOOKING_GOALS.items()}


def department_upkeep(state):
    return sum(DEPARTMENTS[k]['upkeep'] * level for k, level in state.get('departments', {}).items())


def resort_checkout_bonus(spec, satisfaction=None):
    """The quoted bonus is paid only when the guest meets the saved target."""
    if satisfaction is not None and satisfaction < spec['expectation']:
        return 0
    return round(spec['rate'] * .3)


def contract_quote(state, department, kind, owner, options=None):
    from .engine import RuleError
    table = PROJECTS if department == 'studio' else STAYS if department == 'resort' else {}
    if kind not in table or owner not in state['people']:
        raise RuleError('Choose a project/package and a member of your team.')
    spec = dict(table[kind])
    ops.configure_quote(state, department, kind, owner, spec, options or {})
    worker = state['people'][owner]
    bonus = skill_bonus(worker, department)
    quote = {**spec, 'quality_bonus': round(bonus, 3),
             'success_chance': round(min(.99, 1 - spec.get('risk', 0) + bonus / 2), 3),
             'estimated_pay': round(spec.get('pay', spec.get('rate', 0) * spec['days']) * (1 + bonus))}
    if department == 'resort':
        quote['checkout_bonus'] = resort_checkout_bonus(spec)
    return quote


def reservation_options(state, department, owner, spec, kind=None):
    """First conflict in each possible stay, including nights beyond the last start."""
    first = state['day']
    last = first + RESERVATION_HORIZON
    final_night = last + spec['days'] - 1
    capacity = state['departments'][department]
    assigned, used = {}, {}
    for contract in state['contracts']:
        if contract['status'] != 'active':
            continue
        same_worker = any(p in ops.cast(contract) for p in (owner, spec.get('costar')) if p)
        same_department = contract['department'] == department
        if not same_worker and not same_department:
            continue
        for night in ops.reservation_nights(contract):
            if not first <= night <= final_night:
                continue
            if same_worker:
                assigned[night] = contract['id']
            if same_department:
                used[night] = used.get(night, 0) + 1
    conflicts = {}
    for start in range(first, last + 1):
        for night in range(start, start + spec['days']):
            if night in assigned:
                conflicts[start] = {'night': night, 'contract': assigned[night]}
                break
            if used.get(night, 0) >= capacity:
                conflicts[start] = {'night': night}
                break
    return {'first': first, 'last': last, 'conflicts': conflicts,
            'goal': booking_goals(state)[kind] if kind in BOOKING_GOALS else None,
            'low_energy': state['people'][owner]['energy'] < spec['energy'],
            'low_costar_energy': bool(spec.get('costar') and state['people'][spec['costar']]['energy'] < spec['energy']),
            'low_cash': state['cash'] < spec['fee']}


def schedule(state, department, body):
    from .engine import RuleError, budget_check, record
    if not state['departments'].get(department):
        raise RuleError('Open this department in Expansion first.')
    owner, kind = body.get('owner'), body.get('kind')
    spec = contract_quote(state, department, kind, owner, body)
    start = body.get('start', state['day'])
    options = reservation_options(state, department, owner, spec, kind)
    goal = options['goal']
    if goal and goal['current'] < goal['target']:
        raise RuleError(f"{spec['name']} requires {goal['target']} {goal['unit']} ({goal['current']}/{goal['target']}).")
    if type(start) is not int or not options['first'] <= start <= options['last']:
        raise RuleError('Schedule within the next fourteen nights.')
    conflict = options['conflicts'].get(start)
    if conflict and 'contract' in conflict:
        raise RuleError(f"A selected worker is already reserved on night {conflict['night']}.")
    if conflict:
        raise RuleError(f"The department is at capacity on night {conflict['night']}.")
    if options['low_energy'] or options['low_costar_energy']:
        raise RuleError('Rest this person before reserving a new project or stay.')
    budget_check(state, spec['fee'])
    end = start + spec['days'] - 1
    state['cash'] -= spec['fee']
    state['totals']['expenses'] += spec['fee']
    state['contract_counter'] += 1
    contract = {'id': state['contract_counter'], 'department': department, 'operations': 1,
        'kind': kind, 'owner': owner, 'start': start, 'end': end, 'status': 'active',
        'spec': spec, 'quality': 0, 'nights': 0, 'revenue': 0, 'satisfaction': 65,
        'last_day': None, 'card': None}
    if department == 'resort':
        contract['guest'] = spec.pop('guest_offer')
        contract['satisfaction'] = min(100, spec['expectation'] + (6 if contract['guest']['visit'] > 1 else 3))
    state['contracts'].append(contract)
    record(state, 'contract_scheduled', department=department, project_kind=kind, owner=owner,
           start=start, end=end, cost=spec['fee'], contract=state['contract_counter'])


def command(state, catalog, action, body):
    from .engine import RuleError, prep_only, budget_check, record
    if action == 'decision':
        if state['phase'] != 'night': raise RuleError('This opportunity has ended.')
        decision = next((d for d in state['night']['decisions'] if d['id'] == body.get('decision')), None)
        if not decision or decision.get('choice') or not decision['at'] <= state['night']['elapsed'] < decision['until']:
            raise RuleError('This opportunity has already resolved or is not yet available.')
        resolve_decision(state, decision, body.get('choice'), False)
        state['night']['paused'] = False
        return True
    handled = {'schedule', 'cancel_contract', 'department', 'save_plan', 'load_plan', 'delete_plan', 'profile', 'training', 'marketing'}
    if action not in handled: return False
    prep_only(state)
    if action == 'schedule': schedule(state, body.get('department'), body)
    elif action == 'cancel_contract':
        c = next((c for c in state['contracts'] if c['id'] == body.get('contract') and c['status'] == 'active'), None)
        if not c: raise RuleError('Choose an active reservation.')
        # Deposits are sunk; cancellation frees the shared worker immediately.
        c['status'] = 'cancelled'
        record(state, 'contract_cancelled', contract=c['id'], refund=0)
    elif action == 'department':
        kind = body.get('kind')
        if kind not in DEPARTMENTS: raise RuleError('Unknown department.')
        level = state['departments'][kind]
        if not unlocks(state)[kind]: raise RuleError('Complete this department’s milestone first.')
        if level >= 6: raise RuleError('This department has all six positions.')
        price = DEPARTMENTS[kind]['price'] * (level + 1)
        budget_check(state, price)
        state['cash'] -= price; state['departments'][kind] += 1
        record(state, 'department_expanded', department=kind, level=level + 1, cost=price)
    elif action in ('save_plan', 'load_plan', 'delete_plan'):
        name = str(body.get('name', '')).strip()[:40]
        if not name: raise RuleError('Name this plan.')
        if action == 'save_plan':
            if name not in state['saved_plans'] and len(state['saved_plans']) >= 12: raise RuleError('Keep up to twelve plans; replace or remove one first.')
            state['saved_plans'][name] = {'pricing': state['pricing'], 'people': {p: {k: w[k] for k in ('role', 'card', 'training')} for p, w in state['people'].items()}}
        elif name not in state['saved_plans']: raise RuleError('This plan is no longer available.')
        elif action == 'delete_plan': del state['saved_plans'][name]
        else:
            plan = state['saved_plans'][name]
            state['pricing'] = plan['pricing']
            for p, values in plan['people'].items():
                if p in state['people']:
                    state['people'][p].update({k: v for k, v in values.items() if k in ('role','card','training') and (k != 'card' or v in state['owned'])})
        record(state, action, name=name)
    elif action in ('profile', 'training'):
        worker = state['people'].get(body.get('owner'))
        if not worker: raise RuleError('Choose a team member.')
        value = body.get('value')
        if value not in (PROFILES if action == 'profile' else ('club', 'studio', 'resort')): raise RuleError('Choose an available game focus.')
        worker[action] = value
        record(state, action + '_changed', owner=body['owner'], value=value)
    elif action == 'marketing':
        if state['promotion_until'] >= state['day'] + 3: raise RuleError('Your current campaign is still running.')
        budget_check(state, 150)
        state['cash'] -= 150; state['promotion_until'] = state['day'] + 3
        state['reputation'] += 3
        record(state, 'marketing_campaign', cost=150, through=state['promotion_until'])
    return True


def prepare_night(state):
    ensure(state)
    n = state['night']
    n['assignments'] = {p: assignment(state, p) for p in state['people']}
    if n.get('stage_tracking') == 2:
        from .bookings import prepare_events
        n['decisions'] = prepare_events(state)
    else:
        # Restoring an early prototype's active shift uses its original clock.
        opportunities = tuple(kind for kind in OPPORTUNITIES if 'roles' not in DECISIONS[kind] or
            any(n['assignments'][p] in DECISIONS[kind]['roles'] and w['energy'] >= DECISIONS[kind]['energy'] for p, w in state['people'].items()))
        n['decisions'] = []
        for i, (pool, at) in enumerate(((opportunities, 100), (TEAM_CHOICES, 200))):
            occurrence, index = divmod(state['day'] - 1, len(pool))
            kind = pool[index]
            n['decisions'].append({'id': f"{state['day']}-{i}", 'kind': kind, 'at': at, 'until': at + 50,
                                  'choice': None, 'copy': flavor.event(kind, state, occurrence)})
    n['department_revenue'] = 0; n['decision_costs'] = 0; n['activities'] = {}
    for c in reservations(state):
        c['card'] = state['people'][c['owner']]['card']
        if c['spec'].get('costar'):
            c['costar_card'] = state['people'][c['spec']['costar']]['card']


def resolve_decision(state, decision, choice, automatic=False):
    from .engine import RuleError, record
    if state['night'].get('stage_tracking') == 2 and decision.get('meeting_id'):
        from .bookings import resolve_request
        return resolve_request(state, decision, choice, automatic)
    spec = DECISIONS[decision['kind']]
    if choice not in [o['id'] for o in spec['options']]: raise RuleError('Choose one of the offered options.')
    if decision['kind'] in ops.EVENTS:
        return ops.resolve_offer(state, decision, choice, automatic)
    n = state['night']
    if choice == 'accept':
        team = [(p, w) for p, w in state['people'].items() if assignment(state, p) in spec['roles'] and w['energy'] >= spec['energy']]
        if not team: raise RuleError('No club host has the energy for this booking.')
        owner, worker = max(team, key=lambda item: item[1]['energy'])
        worker['energy'] -= spec['energy']
        decision['worker'] = owner
        if n.get('stage_tracking') and n['assignments'][owner] == 'room':
            from .meetings import identity
            decision['meeting_id'] = identity(state, owner, min(6, int(n['elapsed'] // 50) + 1))
        n['revenue'] += spec['revenue']
        n['earnings'][owner] += spec['revenue']
        n['energy_spent'][owner] += spec['energy']
        decision['host_credit'] = {'revenue': spec['revenue'], 'energy': spec['energy']}
    if choice in ('refresh', 'promote', 'perk'):
        cost = spec['cost']
        if state['cash'] + n['revenue'] - n['decision_costs'] < cost: raise RuleError('Keep enough cash for this decision.')
        n['decision_costs'] += cost
        if choice == 'refresh':
            for p, w in state['people'].items():
                if assignment(state, p) not in ('rest', 'train'): w['energy'] = min(100, w['energy'] + spec['restore_energy'])
        elif choice == 'promote':
            state['reputation'] += 2; state['promotion_until'] = max(state['promotion_until'], state['day'] + 3)
        else:
            state['loyalty'] = min(100, state['loyalty'] + spec['loyalty'])
    decision['choice'] = choice; decision['automatic'] = automatic
    title = decision.get('copy', {}).get('title', spec['title'])
    n['log'].append(title + ': ' + next(o['label'] for o in spec['options'] if o['id'] == choice))
    record(state, 'business_decision', decision=decision['id'], opportunity=decision['kind'], choice=choice,
           automatic=automatic, title=title, worker=decision.get('worker'), meeting_id=decision.get('meeting_id'))


def advance_wave(state, catalog, wave):
    """Resolve each of the six scheduled shifts at its boundary on the shared clock."""
    from .engine import record, draw
    n = state['night']
    for decision in n['decisions']:
        if n.get('stage_tracking') != 2 and not decision['choice'] and wave * 50 >= decision['until']:
            resolve_decision(state, decision, DECISIONS[decision['kind']]['default'], True)
    for c in reservations(state):
        spec = c['spec']; department = c['department']
        cast = ops.cast(c)
        stage = ops.stage_name(c, state['day'], wave)
        private = next((m for m in reversed(c.get('private_bookings', ())) if m['day'] == state['day']
                        and m['start'] <= n['elapsed'] < m['end']), None)
        samples = []
        for owner in cast:
            worker = state['people'][owner]
            card = catalog['cards'][c['card'] if owner == c['owner'] else c['costar_card']]
            energy = spec['energy'] / 6 * (.92 if card['specialty'] == 'efficiency' else 1)
            worked = worker['energy'] >= energy
            if private:
                # The host and energy are already committed to the paid visit.
                samples.append((.75, True))
                stage = 'Private booking in the suite'
                n['activities'][owner] = {'department': department, 'label': spec['name'], 'status': stage, 'round': wave}
                continue
            if worked:
                worker['energy'] = round(worker['energy'] - energy, 2)
                worker['xp'] += 4; worker['skills'][department] += 3
                own = state['owned'][card['id']]; own['xp'] += 3; own['uses'] += 1; own['mastery'] = min(5, own['xp'] // 90)
                n['energy_spent'][owner] += energy
            quality = (1 + skill_bonus(worker, department) + (.05 if card['specialty'] in ('service', 'loyalty') else 0)) if worked else .3
            if worked and card['specialty'] == spec.get('preferred_specialty'):
                quality += .06
            samples.append((quality, worked))
            status = stage if worked else 'Resting · missed this part of the shift'
            n['activities'][owner] = {'department': department, 'label': spec['name'], 'status': status, 'round': wave}
        quality = sum(q for q, _ in samples) / len(cast)
        worked = all(active for _, active in samples)
        c['quality'] += quality
        if department == 'resort':
            value = round(spec['rate'] / 6 * quality)
            c['revenue'] += value; n['revenue'] += value; n['department_revenue'] += value; n['earnings'][c['owner']] += value
            if c.get('guest'):
                match = spec['service_plan'] == c['guest']['preference']
                change = 2 if match else 1
                if not match and wave in (2, 5):
                    change = -2 if spec['service_plan'] == 'standard' else -3
                if private:
                    change = -2
            else:
                change = 2 + skill_bonus(state['people'][c['owner']], department) * 8
            c['satisfaction'] = max(0, min(100, round(c['satisfaction'] + (change if worked else -9))))
        if c.get('operations'):
            entry = {'day': state['day'], 'elapsed': n['elapsed'], 'wave': wave, 'stage': stage, 'worked': worked}
            if department == 'resort':
                entry.update(earned=value, satisfaction=c['satisfaction'])
            c.setdefault('work_log', []).append(entry)
        if wave != 6: continue
        if c['last_day'] == state['day']: continue
        c['last_day'] = state['day']; c['nights'] += 1
        if state['day'] != c['end']: continue
        c['status'] = 'completed'
        if department == 'studio':
            rng = random.Random(stable((state['seed'], 'project', c['id'])))
            success = rng.random() <= ops.delivery_chance(c) and c['quality'] / (6 * c['nights']) >= .65
            payout = round(spec['pay'] * min(1.25, c['quality'] / (6 * c['nights'])) * (1 if success else .55)) + c.get('delivery_extra', 0) + c.get('license_fee', 0)
            if 'cover_fee' in c:
                c['cover_bonus_paid'] = c['cover_fee'] if success else 0
                payout += c['cover_bonus_paid']
            c['revenue'] = payout; c['success'] = success
            n['revenue'] += payout; n['department_revenue'] += payout; n['earnings'][c['owner']] += payout
            if spec.get('costar'):
                split = payout // 3
                n['earnings'][c['owner']] -= split
                n['earnings'][spec['costar']] += split
            vouchers = c.get('delivery_vouchers', spec['packs'])
            if success and vouchers:
                state['pack_vouchers'] += vouchers
                n.setdefault('voucher_rewards', []).append({'source':'studio','contract':c['id'],'amount':vouchers})
            if success and spec['days'] >= 2 and rng.random() < .2:
                pool = [x for x in catalog['cards'].values() if x['owner'] == c['owner'] and x.get('available')
                        and x.get('source') not in evolution.SET_CARDS]
                if pool:
                    special = draw(pool, rng)['id']
                    item = state['owned'].setdefault(special, {'copies': 0, 'mastery': 0, 'xp': 0, 'uses': 0, 'acquired_day': state['day']})
                    item['copies'] += 1; item['studio_award'] = True; c['special_card'] = special
            n['log'].append(spec['name'] + f": {'delivered' if success else 'reworked at reduced fee'} · ${payout}")
        else:
            bonus = resort_checkout_bonus(spec, c['satisfaction'])
            c['checkout_bonus_paid'] = bonus
            farewell = 0
            if 'farewell_fee' in c:
                farewell = c['farewell_fee'] if c['satisfaction'] >= c['farewell_target'] else 0
                c['farewell_bonus_paid'] = farewell
            if c.get('guest'):
                c['return_invited'] = c['satisfaction'] >= spec['expectation']
            n['revenue'] += bonus + farewell; n['department_revenue'] += bonus + farewell; c['revenue'] += bonus + farewell
            n['earnings'][c['owner']] += bonus + farewell
            state['loyalty'] = max(0, min(100, state['loyalty'] + (3 if bonus else -1)))
            summary = spec['name'] + f": checkout · satisfaction {c['satisfaction']}/100 · bonus ${bonus}"
            if 'farewell_fee' in c:
                summary += f' · farewell ${farewell}'
            n['log'].append(summary)
        state['totals'][department + '_completed'] += 1
        record(state, 'contract_completed', contract=c['id'], department=department, revenue=c['revenue'], satisfaction=c['satisfaction'], special_card=c.get('special_card'))


def after_settle(state, report):
    from .engine import record
    state['totals']['contract_revenue'] += report.get('department_revenue', 0)
    unlocked = [kind for kind, goal in booking_goals(state).items() if goal['earned_tonight']]
    if unlocked:
        report['booking_unlocks'] = unlocked
        for kind in unlocked:
            record(state, 'booking_unlocked', booking=kind)
    if report['profit'] > 0: state['reputation'] += 1
    if report['served'] >= 6: state['loyalty'] = min(100, state['loyalty'] + 1)
    goals = [('first_service', state['totals']['services'] >= 30),
             ('studio_delivery', state['totals']['studio_completed'] >= 1),
             ('resort_checkout', state['totals']['resort_completed'] >= 1)]
    awards = [(ident, 1) for ident, done in goals if done]
    season = state['totals']['services'] // 250
    awards.extend((f'bookings-{number * 250}', 2) for number in range(1, season + 1))
    for ident, amount in awards:
        if ident not in state['milestones']:
            state['milestones'].append(ident); state['pack_vouchers'] += amount
            report['voucher_rewards'].append({'source':'milestone','milestone':ident,'amount':amount})
            record(state, 'milestone_earned', milestone=ident, standard_vouchers=amount)


def derived(state):
    ensure(state)
    return {'unlocks': unlocks(state), 'opening_progress': opening_progress(state), 'reservations': reservations(state),
            'booking_goals': booking_goals(state),
            'reservation_nights': {c['id']: ops.reservation_nights(c) for c in state['contracts'] if c['status'] == 'active'},
            'delivery_chances': {c['id']: ops.delivery_chance(c) for c in state['contracts'] if c['status']=='active' and c['department']=='studio'},
            'staffing_conflicts': club_staffing_conflicts(state) if state['phase']=='prepare' else [],
            'assignments': {p: assignment(state, p) for p in state['people']},
            'department_upkeep': department_upkeep(state), 'returning_guests': ops.returning_guests(state) if state['departments'].get('resort') else {},
            'department_costs': {k: v['price'] * (state['departments'][k] + 1) for k, v in DEPARTMENTS.items()},
            'quotes': {d: {p: {k: contract_quote(state, d, k, p) for k in table} for p in state['people']}
                       for d, table in (('studio', PROJECTS), ('resort', STAYS))}}
