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
