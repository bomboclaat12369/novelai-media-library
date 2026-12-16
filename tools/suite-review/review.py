"""Local-only evidence sheets, review receipts and regression comparisons."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import subprocess
import sys

def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))

def require(test, reason):
    if not test:
        raise ValueError(reason)

def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()

def inside(root, name):
    path = Path(name)
    require(not path.is_absolute() and '..' not in path.parts, "Use project-relative paths")
    target = (root / path).resolve(strict=True)
    require(target.is_relative_to(root) and target.is_file(), "Source outside project")
    return target

def ratio_values(points):
    pairs = {"head / shoulders":("head","shoulders"), "waist / hips":("waist","hips"),
             "shoulders / hips":("shoulders","hips"), "torso / legs":("torso","legs"),
             "chin gap / head height":("chinGap","headHeight")}
    out = {}
    for name, (m,n) in pairs.items():
        if m in points and n in points:
            def length(key):
                x,y,u,v = points[key]
                return ((x-u)**2 + (y-v)**2)**0.5
            require(length(m)>0 and length(n)>0, "Empty measurement")
            out[name]=round(length(m)/length(n),3)
    return out

def reference_catalog(root, required=False):
    """Read the current atomic Library snapshot. Never reuse a cached eligibility decision."""
    config = root / '.suite-private/art/reference-library.json'
    if not config.exists():
        require(not required, 'Connect the private reference Library before selecting photos')
        return {}, set(), {}
    link = read(config)
    data = read(Path(link['file']))
    require(link.get('store') and link['store'] == data.get('_tracking_store'),
            'Reference Library changed. Verify the connection.')
    images = {m['id']:m for m in data['media'] if m.get('media_type') == 'image'}
    old, changes = set(), defaultdict(list)
    for m in [*images.values(), *data.get('rapid_queue',[])]:
        if m.get('reference_old'):
            old.add(m['sha256'])
        if m.get('reference_change'):
            changes[m['sha256']].append(m['reference_change'])
    return images, old, changes

def candidate(m, old):
    return (m.get('sha256') and m['sha256'] not in old and not m.get('source',{}).get('organizer_pending')
            and not any(m.get(k) for k in ('in_purgatory','in_review','flagged_for_removal','needs_replacement')))

def reference_pool(root, character_id):
    """Metadata only. The detector must still verify availability, bytes, owner, holds and angle."""
    images, old, _ = reference_catalog(root, required=True)
    return [m for m in images.values() if m['character_id']==character_id and candidate(m,old)]

def reference_check(plan, root, book=None):
    items = [r for r in plan['items'] if r['use'] not in ('history','hold')]
    images, old, changes = reference_catalog(root, any('library_media_id' in r for r in items))
    related = defaultdict(set)
    for row in (book or {}).get('rows',[]):
        family = {row['sha256'], *(a['sha256'] for a in row.get('aliases',[]))}
        for sha in family:
            related[sha].update(family)
    stamp = []
    for r in items:
        h = r['sha256']
        hashes = related[h] | {h}
        if isinstance(r.get('source'),str):
            hashes.add(r['source'])
        require(not old.intersection(hashes), 'Old photo excluded from character references: '+r['id'])
        if 'library_media_id' in r:
            m = images.get(r['library_media_id'])
            require(m and m['sha256']==h and m['character_id']==plan.get('library_character_id')
                    and candidate(m, old), 'Library photo changed or no longer eligible: '+r['id'])
            stamp.append([m['character_id'],m['id'],h])
        for sha in sorted(hashes):
            if changes.get(sha):
                stamp.append([sha,sorted(changes[sha])])
    return old, stamp

def grade_summary(book):
    """Validate the human assessment. Do not infer a grade from filenames or pose."""
    axes = book.get('axes', [])
    rows = book.get('rows', [])
    require(book.get('version') == 1 and book.get('subject') and axes and rows,
            'Missing grade book, subject, features or sources')
    require(len(set(axes)) == len(axes) and all('.' in a for a in axes),
            'Use unique feature.angle keys')
    seen, hashes = set(), set()
    result = {a: {g: [] for g in 'SABC'} for a in axes}
    for row in rows:
        key, h = row['id'], row['sha256']
        require(key and key not in seen and h not in hashes, 'Group duplicate sources first')
        require(len(h) == 64 and all(c in '0123456789abcdef' for c in h), 'Invalid source hash')
        seen.add(key)
        hashes.add(h)
        require(row.get('family') and row.get('why','').strip() and set(row['grades']) == set(axes),
                'Missing family, assessment or grade for '+key)
        for axis, g in row['grades'].items():
            require(g in result[axis], 'Unknown grade for '+key)
            result[axis][g].append(key)
    return {a:dict(primary=g['S'], counts={k:len(v) for k,v in g.items()}) for a,g in result.items()}

def shortlist(plan, root, evidence):
    spec = plan.get('grading') or {}
    require(spec.get('file') and spec.get('targets'), 'Grade the requested features before selection')
    book = read(inside(root, spec['file']))
    require(book['subject'] == plan['subject'], 'Grade book is for a different subject')
    _, stamp = reference_check(plan, root, book)
    summary = grade_summary(book)
    targets = set(spec['targets'])
    require(targets <= summary.keys(), 'Unknown grading target')
    require(all(a.split('.',1)[1] == plan.get('view') for a in targets),
            'Use grades for the requested view')
    missing = sorted(a for a in targets if not summary[a]['primary'])
    require(not missing, 'Request a primary photo for '+', '.join(missing))
    rows = {r['sha256']: r for r in book['rows']}
    omitted = {r['sha256'] for r in book.get('excluded', [])}
    omitted.update(a['sha256'] for row in rows.values() for a in row.get('aliases', [])
                   if a['sha256'] not in rows)
    items = {r['id']:r for r in plan['items']}
    checked = {rows[r['sha256']]['family'] for r in items.values()
               if r['use'] == 'check' and r['sha256'] in rows}
    primary = set()
    for entry, source in zip(plan['send'], evidence):
        ref = items[entry['ref']]
        require(not {source['source'], source['supplied']} & omitted,
                'Excluded source or duplicate. Check the grade book.')
        row = rows.get(ref['sha256'])
        if ref.get('kind') == 'artwork':
            require(not row and source['supplied'] not in rows, 'Known photograph marked as artwork')
            continue
        require(row and row['id'] == ref['id'], 'Use a graded original for '+ref['id'])
        require(source['supplied'] not in rows or source['supplied'] == ref['sha256'],
                'A different original cannot stand in for a crop')
        require(row['family'] not in checked, 'Photo family reserved for verification')
        mapped = entry.get('axes', {})
        require(set(mapped) == set(entry['for']), 'Grade each proposed role for '+ref['id'])
        source['grades'] = {}
        for role, axis in mapped.items():
            require(axis in targets, 'Unexpected grading target for '+role)
            feature = {'identity':'face', 'jaw':'face', 'marks':'marks',
                       'garment':'garment', 'style':'style'}.get(role, 'body')
            require(axis.split('.',1)[0] == feature, 'Wrong feature for '+role)
            grade = row['grades'][axis]
            require(grade in ('S','A'), f"{ref['id']} is {grade} for {axis}")
            source['grades'][role] = [axis,grade]
            if grade == 'S':
                primary.add(axis)
    require(primary == targets, 'Shortlist lacks S for '+', '.join(sorted(targets-primary)))
    # The reviewed selection binds order, actual crops, role assignments and source hashes.
    payload = [plan['subject'], plan.get('view'), sorted(targets), evidence]
    if stamp:
        payload.append(stamp)
    return hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()

def routing(plan, root, *, history=False, preview=False):
    """Validate planned photo use separately from historical records."""
    byid = {r['id']:r for r in plan['items']}
    require(len(byid)==len(plan['items']), 'Duplicate ID')
    holds = root / '.agents/skills/media-suite-character-likeness/references/revision-holds.json'
    known = read(holds) if holds.is_file() else {}
    used=set()
    conflicts={
        'close':{'headScale','build','height','legs','shoulders'},
        'lean':{'headScale','height','shoulders','legs'},
        'armsUp':{'shoulders','torso','build','chinGap'},
        'kneeling':{'height','legs','stance','build'},
        'seated':{'height','legs','stance','build'},
        'heels':{'height','legs'}, 'crossed':{'legs','hips','height'},
        'mirrorUnknown':{'marks','leftRight'}, 'hiddenJaw':{'chinGap','jaw'},
        'tilt':{'headScale','height'},'covered':{'waist','hips','build'}
    }
    blocked=set(plan.get('exclude',[]))
    if not history:
        blocked.update(known)
        blocked.update(reference_check(plan, root)[0])
    else:
        require(plan.get('sent'), 'History requires recorded supplied hashes')
    reserved=set()
    for r in plan['items']:
        if r['use'] in ('hold','history','check') or r.get('issue'):
            blocked.add(r['sha256'])
            if r.get('family'):
                reserved.add(r['family'])
    evidence=[]
    for entry in plan['send']:
        r=byid[entry['ref']]
        require(r['subject']==plan['subject'] and r['use'] in ('input','target'), 'Ineligible input')
        allowed={'identity','headScale','build','chinGap','height','legs','shoulders','stance','torso','hips','waist','marks','leftRight','jaw','garment','style'}
        require(r.get('avoid') and r.get('role') and isinstance(entry['for'],list) and entry['for'] and
                set(entry['for'])<=set(r['allows'])<=allowed, 'Role conflict for '+r['id'])
        require(r.get('family') not in reserved,'Overlaps a reserved source family')
        require(isinstance(r.get('risks'),list) and set(r['risks'])<=conflicts.keys(),'Review camera and pose risks')
        for risk in r['risks']:
            require(not set(entry['for']) & conflicts[risk], risk+' conflicts with intended use of '+r['id'])
        original=digest(inside(root,r['file']))
        require(original==r['sha256'] and original not in blocked, 'Source changed or blocked')
        selected=entry.get('frame',r)
        if 'frame' in entry:
            rect=selected.get('box',[])
            require(selected.get('source')==original and len(rect)==4 and all(type(n)==int for n in rect)
                    and min(rect[:2])>=0 and min(rect[2:])>0 and selected.get('file')!=r['file'],'Missing crop origin')
        actual=digest(inside(root,selected['file']))
        require(actual==selected['sha256'] and actual not in blocked and actual not in used,'Invalid supplied file')
        used.add(actual)
        record=dict(id=r['id'],guide=entry['for'],avoid=r['avoid'],source=original,
                    supplied=actual,file=selected['file'])
        if history:
            record.update(history_only=True,known_issues=[known[h] for h in sorted({original,actual}) if h in known])
        evidence.append(record)
    require(evidence,'Empty request')
    if not history:
        # A styling example can never become the second identity source.
        purpose=plan.get('purpose')
        has_garment=any('garment' in e['guide'] for e in evidence)
        identities=[e for e in evidence if 'identity' in e['guide']]
        if purpose in ('outfit','hairstyle') or (has_garment and identities):
            require(len(identities)<=1,'Multiple identity guides in a styling job')
            key=plan['subject'].lower()+'-'+plan.get('view','front')
            require(all(c in 'abcdefghijklmnopqrstuvwxyz0123456789-' for c in key),'Invalid registry key')
            lock=read(inside(root,'.suite-private/art/locks/'+key+'.json'))
            base=lock['base']['sha256']
            require(lock['subject']==plan['subject'].lower() and lock['view']==plan.get('view','front')
                    and base==digest(inside(root,lock['base']['file'])) and base not in blocked,'Wrong or held figure')
            for entry in evidence:
                if entry['source']!=base:
                    require(set(entry['guide'])<={'style','garment'},'Only the registered default can guide identity, scale or anatomy')
    if 'sent' in plan:
        require(plan['sent']==[r['supplied'] for r in evidence], 'Recorded input order or bytes differ')
    if not history and (preview or 'grading' in plan or
                        plan.get('purpose') in ('default','portrait','turnaround')):
        key = shortlist(plan, root, evidence)
        if preview:
            return dict(proposed=evidence, shortlist=key, status='Awaiting user review')
        review = plan['grading'].get('review') or {}
        require(review.get('shortlist') == key and review.get('decision','').strip(),
                'Show the exact shortlist and record the user decision first')
    return evidence

def sheet(plan, root):
    require(plan['mode'] in ('figure','card'), 'Unknown review type')
    if plan['mode']=='figure':
        reference_check(plan,root)
    holds = root / '.agents/skills/media-suite-character-likeness/references/revision-holds.json'
    known = read(holds) if holds.is_file() else {}
    exclusions = set(plan.get('exclude',[]))
    items = plan['items']
    ids = [x['id'] for x in items]
    require(ids and len(set(ids))==len(items), 'IDs must be unique')
    supplied, checks = set(), set()
    for index,item in enumerate(items,1):
        path=inside(root,item['file'])
        require(path.suffix.lower() in ('.png','.webp','.jpg','.jpeg'), "Expected raster image")
        h = digest(path)
        require(h==item['sha256'], 'Changed source '+item['id'])
        require(item.get('subject')==plan['subject'] and item['role'].strip(), 'Check owner and role')
        require(item['use'] in ('input','check','target','review','history','hold'), 'Unknown role')
        require(item['use']=='history' or h not in exclusions, 'Excluded reference')
        issue=item.get('issue') or known.get(h)
        if issue:
            require(item['use'] in ('hold','history'), "Flagged source must be held for diagnosis")
            item['issue']=issue
        if item['use']=='input':
            require(h not in supplied,'Repeated input')
            supplied.add(h)
        if item['use']=='check':
            checks.add(h)
        item['url']=path.as_uri()
        item['ratios']=ratio_values(item.get('lines',{}))
        print(f"\r[{'#'*(index*20//len(items)):<20}] {index}/{len(items)} sources",end='',file=sys.stderr,flush=True)
    print(file=sys.stderr)
    require(not supplied.intersection(checks), 'A review-only image was used as input')
    pairs = plan.get('panels',[])
    require(pairs and all(p['views'] for p in pairs), 'Missing comparison panels')
    for panel in pairs:
        for v in panel['views']:
            require(v['ref'] in ids, 'Missing reference')
            if 'crop' in v:
                x,y,w,h = v['crop']
                require(x>=0 and y>=0 and w>0 and h>0 and x+w<=1.000001 and y+h<=1.000001,'Invalid crop')
    template=Path(__file__).with_name('sheet.html').read_text(encoding='utf-8')
    return template.replace('/*REVIEW_DATA*/',json.dumps(plan,allow_nan=False).replace('<',r'\u003c'))

def decisions(events):
    groups=defaultdict(list)
    for e in events:
        groups[(e['subject'],e['job'],e['kind'])].append(e)
    stats=[]
    for (subject,job,kind),batch in groups.items():
        visual = [e for e in batch if e['result']!='technical']
        require(all(e['result'] in ('pending','approved','revise','technical') for e in batch),'Invalid result')
        require(len(set(e['attempt'] for e in batch))==len(batch), 'Duplicate attempt')
        require(not any(e['result']=='approved' for e in visual[:-1]),'Start a new job after approval')
        first=visual[0] if visual else {}
        total=lambda k:sum(e[k] for e in batch) if all(isinstance(e.get(k),int) and e[k]>=0 for e in batch) else None
        stats.append(dict(subject=subject,job=job,kind=kind,first=first.get('result'),
            first_checks=first.get('checks',{}),technical=len(batch)-len(visual),renders=total('renders'),
            minutes=total('minutes'),local_fixes=total('fixes'),missed_defects=total('escaped'),
            revisions_to_approval=len(visual)-1 if visual and visual[-1]['result']=='approved' else None,
            retry_causes=Counter(e.get('cause','unknown') for e in visual if e['result']=='revise')))
    return stats

def cases(expected,observed):
    def index(rows):
        byid={r['id']:r for r in rows}
        require(byid and len(byid)==len(rows),'Empty or duplicate case IDs')
        return byid
    want,got=index(expected),index(observed)
    require(want.keys()==got.keys(), 'Case IDs differ')
    errors=[]
    for key,case in want.items():
        actual=got[key]
        require(case['kind'] in ('duplicate','set'),'Unknown evaluation type')
        require(len(case['hashes'])>=2 and all(len(h)==64 and all(c in '0123456789abcdef' for c in h) for h in case['hashes']), 'Missing image hashes')
        require(case['hashes']==actual['hashes'] and case['kind']==actual['kind'], 'Evidence changed for '+key)
        require(actual['build'] and case['decision'] and type(actual['match'])==type(case['expected'])==bool,'Provide build, review and boolean results')
        if case['expected']!=actual['match']:
            errors.append(dict(id=key,kind=case['kind'],error='miss' if case['expected'] else 'false positive'))
    return dict(checked=len(want), failures=errors)

def release(paths, root=Path('.')):
    membership=defaultdict(set)
    for component in ('standalone','userscript','runtime'):
        config=root/('release-'+component+'.json')
        if not config.exists():
            continue
        cfg=read(config)
        for path in [*cfg.get('parts',[]),*cfg.get('module_sources',{}).values(),
                     *cfg.get('title_artwork',{}).values(),cfg.get('source'),cfg.get('edition_catalog'),cfg.get('base_catalog')]:
            if isinstance(path,str):
                membership[path].add(component)
        membership[config.name].add(component)
    components=set()
    manual=[]
    for name in paths:
        if name in membership:
            components.update(membership[name])
        elif name.startswith('ui-src/') or name=='release-standalone.json':
            components.add('standalone')
            manual.append(name)
        elif name.startswith('runtime-src/') or name=='release-runtime.json':
            components.update(('runtime','workbench'))
        elif name.startswith('duplicate-review/'):
            components.add('workbench')
        elif name.startswith(('tools/suite-review/','.agents/skills/','docs/')):
            continue
        else:
            manual.append(name)
    if 'runtime' in components:
        components.add('workbench')
    return dict(minimum_components=sorted(components),check_manually=manual,
                note='Inspect actual release configs and shared inputs before publishing.')

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    sub=ap.add_subparsers(dest='job',required=True)
    p=sub.add_parser('sheet')
    p.add_argument('plan')
    p.add_argument('out',type=Path)
    sub.add_parser('route').add_argument('plan')
    sub.add_parser('grades').add_argument('book')
    sub.add_parser('shortlist').add_argument('plan')
    sub.add_parser('history').add_argument('plan')
    sub.add_parser('metrics').add_argument('events')
    p=sub.add_parser('cases')
    p.add_argument('expected')
    p.add_argument('observed')
    p=sub.add_parser('scope')
    p.add_argument('base',nargs='?',default='HEAD')
    a=ap.parse_args()
    if a.job=='sheet':
        result=sheet(read(a.plan),Path.cwd().resolve())
        require(a.out.suffix.lower()=='.html' and a.out.resolve().is_relative_to(Path.cwd().resolve()),'Use a new private HTML path inside the project')
        with a.out.open('x',encoding='utf-8') as f:
            f.write(result)
        print(a.out)
    elif a.job=='grades':
        print(json.dumps(grade_summary(read(a.book)),indent=2))
    elif a.job in ('route','history','shortlist'):
        print(json.dumps(routing(read(a.plan),Path.cwd().resolve(),history=a.job=='history',
                                 preview=a.job=='shortlist'),indent=2))
    elif a.job=='metrics':
        print(json.dumps(decisions(read(a.events)),indent=2))
    elif a.job=='cases':
        result=cases(read(a.expected),read(a.observed))
        print(json.dumps(result,indent=2))
        sys.exit(bool(result['failures']))
    else:
        def files(*args):
            return subprocess.check_output(['git',*args]).decode().split('\0')
        paths=files('diff','--name-only','--no-renames','-z',a.base,'--')+files('ls-files','-o','--exclude-standard','-z')
        print(json.dumps(release(sorted(set(paths)-{''})),indent=2))
