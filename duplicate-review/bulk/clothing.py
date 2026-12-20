"""Cheap, fallible clothing-cue gate, using existing image features.

These are prompt similarities, not calibrated probabilities or a nudity detector.
Only clear positive clothing evidence unlocks an outfit-only link. Everything
else needs context/source corroboration. No new per-image neural inference.
"""
import json
from functools import lru_cache
from pathlib import Path
import numpy as np

RECIPE = 'garment-cues-1'


@lru_cache(maxsize=1)
def anchors():
    data=json.loads(Path(__file__).with_name('clothing-anchors.json').read_text(encoding='utf-8'))
    if data['recipe'] != RECIPE:raise ValueError('Clothing feature recipe mismatch')
    matrix=np.array([r['vector'] for r in data['rows']],np.float32)
    if matrix.shape != (15,768) or not np.isfinite(matrix).all():raise ValueError('Invalid clothing features')
    return matrix,[r['kind'] for r in data['rows']],data['image_model_sha']


@lru_cache(maxsize=1)
def detail_axes():
    """Center each prompt family before projection so shared wording cancels out."""
    data = json.loads(Path(__file__).with_name('outfit-details.json').read_text(encoding='utf-8'))
    if data['recipe'] != 'outfit-details-1' or data['image_model_sha'] != anchors()[2]:
        raise ValueError('Incompatible outfit detail features')
    axes = []
    # Color is most distinctive. A missing accessory should carry very little weight.
    for kind, count, weight in [('garment',16,.5), ('color',13,1.), ('pattern',11,.6), ('accessory',8,.25)]:
        rows = np.array([r['vector'] for r in data['rows'] if r['kind']==kind], dtype=np.float32) / 32767
        if rows.shape != (count,768) or not np.allclose(np.linalg.norm(rows,axis=1), 1, atol=.001):
            raise ValueError('Invalid outfit detail features')
        axes.append(weight * (rows - rows.mean(axis=0)))
    return np.concatenate(axes)


# Matches the 13 color prompts after the 16 garment prompts in outfit-details-1.
_COLORS = ('black','white','gray','red','pink','orange','yellow','green',
           'blue','teal','purple','brown','beige')


def clear_colors(details, states):
    """Only a distinct winning color on a clearly clothed view is evidence."""
    colors = []
    for row, state in zip(details, states):
        scores = row[16:29]
        if state['state'] != 'present' or len(scores) != len(_COLORS):
            colors.append(None)
            continue
        second, best = scores.argsort()[-2:]
        colors.append(_COLORS[best] if scores[best] >= .05 and scores[best]-scores[second] >= .025 else None)
    return colors


def adjacent_color(first, second, neighbors):
    hues = {_COLORS[first],_COLORS[second]}
    return any(hues==set(pair) for pair in neighbors)


def distinct_outfits(details, states, neighbors):
    """Two repeated outfit profiles, with every view confidently on one side."""
    if len(details)<4 or any(s['state']=='limited' for s in states):
        return None
    # Restore most garment-type weight. Ignore accessories that can come off.
    features = details[:,:40].copy()
    features[:,:16] *= 1.6
    distance = np.linalg.norm(features[:,None]-features[None,:],axis=2)
    i,j = np.unravel_index(distance.argmax(),distance.shape)
    left,right = features[i],features[j]
    # Start at the two most different views. Never force an uncertain photo
    # into a split or use a singleton to establish a second outfit.
    previous = None
    for _ in range(6):
        a = np.linalg.norm(features-left,axis=1)
        b = np.linalg.norm(features-right,axis=1)
        mask = a<=b
        if min(mask.sum(),(~mask).sum())<2:
            return None
        if np.array_equal(mask,previous):
            break
        previous = mask
        left,right = features[mask].mean(axis=0),features[~mask].mean(axis=0)
    else:
        return None
    span = np.linalg.norm(left-right)
    if span<.11 or np.abs(a-b).min()<.30*span or np.abs(a-b).mean()<.65*span:
        return None
    # Shape alone cannot distinguish a new outfit from a removed layer.
    x,y = left[16:29],right[16:29]
    p,q = x.argmax(),y.argmax()
    if min(x[p],y[q])<.045 or min(x[p]-y[p],y[q]-x[q])<.04 or np.linalg.norm(x-y)<.11:
        return None
    return None if adjacent_color(p,q,neighbors) else mask


def check_outfit(refs, candidates, neighbors):
    """Flag conflicting views for separate review. Never discard a photo."""
    def contrast(start, end, scale, lead, strength):
        a,b = refs[:,start:end]*scale,candidates[:,start:end]*scale
        anchor = a.mean(axis=0).argmax()
        other = b.argmax(axis=1)
        diff = a[:,anchor,None]-a[:,other]
        # Two independent votes and no reference that favors the alternative.
        return ((np.partition(diff,-2,axis=0)[-2]>=lead) & (diff.min(axis=0)>=-.01)
                & (np.partition(a[:,anchor],-2)[-2]>=strength)
                & (b.max(axis=1)>=strength) & (b.max(axis=1)-b[:,anchor]>=lead))
    color = contrast(16,29,1.,.04,.045)
    kind = contrast(0,16,2.,.025,.04)
    result = color | (kind & contrast(16,29,1.,.02,.035))
    anchor = refs[:,16:29].mean(axis=0).argmax()
    for i in np.flatnonzero(result):
        if adjacent_color(anchor,candidates[i,16:29].argmax(),neighbors):
            result[i] = False
    return result


def classify(vectors,model_sha=None):
    matrix,kinds,image_sha=anchors()
    if model_sha is not None and model_sha!=image_sha:raise ValueError('Clothing cues require a matching image-model version.')
    scores=vectors @ matrix.T
    result=[]
    for row in scores:
        best={k:float(max(row[j] for j,kind in enumerate(kinds) if kind==k)) for k in ('clothing','limited','partial')}
        margin=best['clothing']-max(best['limited'],best['partial'])
        state='present' if margin>=.025 else ('limited' if best['limited']-best['clothing']>=.015 else 'uncertain')
        result.append({'state':state,'margin':round(margin,4),'recipe':RECIPE,
                       'scores':{k:round(v,4) for k,v in best.items()}})
    return result
