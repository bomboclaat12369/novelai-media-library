"""Read hand-picked Set artwork and expose the sides or forms a career can view."""
import hashlib
import re


MASTERY_LEVELS = {3: (0, 2, 5), 4: (0, 1, 3, 5)}
DUO_SIDES = ('front', 'back')
CARD_SIDES = {'duo': DUO_SIDES, 'trio': ('first', 'second', 'third')}
SET_CARDS = ('evolution', *CARD_SIDES)


def selected_ids(group, kind, recipe, media):
    if not isinstance(recipe, dict) or type(recipe.get('version')) is not int or recipe['version'] != 1:
        return []
    if kind == 'evolution' and recipe.get('status') != 'ready':
        return []
    ids = recipe.get('media_ids')
    lengths = (len(CARD_SIDES[kind]),) if kind in CARD_SIDES else MASTERY_LEVELS
    if not isinstance(ids, list) or len(ids) not in lengths or not all(isinstance(i, str) and i for i in ids):
        return []
    members = group.get('media_ids')
    if not isinstance(members, list) or len(set(ids)) != len(ids) or not all(i in members for i in ids):
        return []
    for mid in ids:
        item = media.get(mid, {})
        if item.get('character_id') != group['character_id'] or item.get('media_type', 'image') != 'image':
            return []
        if any(item.get(flag) for flag in ('in_review', 'in_purgatory', 'flagged_for_removal')):
            return []
    if kind == 'trio':
        if set(recipe) != {'version','media_ids','name','card_number','crops'} or not all(
                isinstance(recipe.get(k), str) and recipe[k].strip() and len(recipe[k]) <= limit
                for k, limit in (('name',80),('card_number',20))):
            return []
        crops = recipe.get('crops')
        if not isinstance(crops, dict) or set(crops) != set(ids):
            return []
        for crop in crops.values():
            if not isinstance(crop, dict) or set(crop) != {'x','y','zoom'} or any(type(crop.get(k)) not in (int,float) or not low <= crop[k] <= high
                    for k, low, high in (('x',0,1),('y',0,1),('zoom',1,4))):
                return []
    return ids


def form_key(ident, media_id):
    return hashlib.sha256((ident + '\0' + media_id).encode()).hexdigest()


def selected_forms(ids, kind, ident, media, paths_for):
    forms = []
    for mid in ids:
        item = media[mid]
        paths = paths_for(item)
        if kind in CARD_SIDES and not paths['original']:
            return []
        # Exports keep acquisition order without disclosing source filenames or trusting imported paths.
        key = form_key(ident, mid)
        forms.append({'key': key, 'media_id': mid, 'name': item.get('original_name') or item.get('filename') or mid,
                      **paths})
    return forms


def set_rarity(forms, cards, kind):
    photos = (cards.get(f.get('media_id')) for f in forms)
    return max((p['rarity'] for p in photos if p and p.get('source') == 'library' and p.get('available')),
               default=2 if kind=='evolution' else 0)


def set_selections(groups, media, people):
    used_photos = set()
    additional = []
    for group in groups:
        if not isinstance(group, dict) or group.get('kind', 'set') != 'set' or group.get('in_purgatory'):
            continue
        owner, sid = group.get('character_id'), group.get('id')
        if not isinstance(owner, str) or owner not in people or not isinstance(sid, str) or not sid:
            continue
        for kind in ('evolution','duo'):
            ident = kind + ':' + sid
            if ident in media:
                continue
            ids = selected_ids(group, kind, group.get('after_hours_' + kind), media)
            if not ids:
                continue
            if kind == 'duo':
                if not used_photos.isdisjoint(ids):
                    continue
                used_photos.update(ids)
            yield group, kind, ident, ids, group['after_hours_'+kind]
        for kind in CARD_SIDES:
            recipes = group.get('after_hours_'+kind+'s')
            if isinstance(recipes, dict):
                for key, recipe in recipes.items():
                    if isinstance(key, str) and re.fullmatch('[0-9a-f]{32}', key):
                        additional.append((kind, sid, key, group, recipe))
    # Existing Duos have first claim. Stable keys settle malformed overlaps
    # independently of the editor's object order.
    for kind, sid, key, group, recipe in sorted(additional, key=lambda row: row[:3]):
        ident = ('duo-pair:' if kind == 'duo' else 'trio:') + sid + ':' + key
        ids = selected_ids(group, kind, recipe, media)
        if ident in media or not ids or not used_photos.isdisjoint(ids):
            continue
        used_photos.update(ids)
        yield group, kind, ident, ids, recipe


def ready_cards(selections, media, paths_for, specialty_for, ordinary_cards):
    for group, kind, ident, ids, recipe in selections:
        forms = selected_forms(ids, kind, ident, media, paths_for)
        if forms:
            extra = {}
            if kind == 'trio':
                extra = {'name':recipe['name'], 'card_number':recipe['card_number']}
                for form in forms:
                    form['crop'] = {k:recipe['crops'][form['media_id']][k] for k in ('x','y','zoom')}
            yield {'id': ident, 'owner': group['character_id'], 'name': group.get('name') or ('Duo' if kind == 'duo' else 'Evolution Set'),
                   'source': kind, 'forms': forms, 'rarity': set_rarity(forms, ordinary_cards, kind),
                   'rarity_schema': 2, 'specialty': specialty_for(ident), 'categories': [], 'source_categories': [],
                   'available': all(f['original'] for f in forms), 'ranked': False, 'rating': 1200,
                   'image': None, 'original': None, **extra}


def form_keys(forms, kind='evolution'):
    """The only part of a saved form that can be brought into a new catalog."""
    if not isinstance(forms, list) or len(forms) not in ((len(CARD_SIDES[kind]),) if kind in CARD_SIDES else MASTERY_LEVELS):
        return []
    keys = [f.get('key') if isinstance(f, dict) else None for f in forms]
    if not all(isinstance(k, str) and len(k) == 64 and all(c in '0123456789abcdef' for c in k) for k in keys):
        return []
    return keys if len(set(keys)) == len(keys) else []


def earned_forms(card, owned):
    forms = card.get('forms', [])
    if card.get('source') != 'evolution' or not owned or len(forms) not in MASTERY_LEVELS:
        return []
    return forms[:sum(level <= owned['mastery'] for level in MASTERY_LEVELS[len(forms)])]


def hidden_discoveries(state):
    pack = state.get('pending_pack')
    if not pack:
        return set()
    new = {r['id'] for r in pack['results'] if r['new']}
    return new - {pack['results'][i]['id'] for i in pack.get('revealed', [])}


def visible_owned(state):
    hidden = hidden_discoveries(state)
    return {k:v for k,v in state['owned'].items() if k not in hidden} if hidden else state['owned']


def proves_photo(card, owned, photo):
    if card['source'] == 'library':
        return card['id'] == photo
    forms = card.get('forms', []) if card['source'] in CARD_SIDES else earned_forms(card, owned)
    return any(form.get('key') == form_key(card['id'],photo) for form in forms)


def public_art(form):
    return {'media_id': form.get('media_id'), 'name': form.get('name'),
            'original_available': bool(form.get('original')), 'image_available': bool(form.get('image'))}


def side_views(catalog, owned, kind):
    result = {}
    for ident in owned:
        card = catalog['cards'][ident]
        if card.get('source') == kind:
            result[ident] = {side: {'side': side, **public_art(form), **({'crop':form['crop']} if 'crop' in form else {})}
                             for side, form in zip(CARD_SIDES[kind], card['forms'])}
    return result


def progress(catalog, owned):
    result = {}
    for ident, item in owned.items():
        card = catalog['cards'][ident]
        earned = earned_forms(card, item)
        if earned:
            count = len(card['forms'])
            result[ident] = {
                'total': count,
                'next_mastery': MASTERY_LEVELS[count][len(earned)] if len(earned) < count else None,
                'forms': [{'number': i, **public_art(form)}
                          for i, form in enumerate(earned, 1)]}
    return result
