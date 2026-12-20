"""Locally estimate clothing colors, keeping uncertain evidence optional."""
import io
import queue
import re
import subprocess
import sys
import uuid
from collections import Counter
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageOps

FAMILIES = {
    'red':'red burgundy maroon', 'pink':'pink magenta fuchsia rose',
    'orange':'orange coral', 'yellow':'yellow gold golden',
    'green':'green mint emerald olive lime', 'teal':'teal turquoise aqua cyan',
    'blue':'blue navy', 'purple':'purple violet lilac lavender',
    'white':'white ivory cream', 'black':'black', 'gray':'grey gray silver',
}
WORDS = {word:key for key,words in FAMILIES.items() for word in words.split()}
NEIGHBORS = [('green','teal'),('blue','teal'),('red','pink'),('red','orange'),('purple','pink'),('orange','yellow')]
NEUTRALS = {'white','gray','black'}


# Only widely separated, saturated families. Never guess about gray, black,
# navy, warm skin tones, adjacent hues, prints or multi-color outfits.
OPPOSITES = {frozenset(x) for x in (
    ('red','green'),('red','teal'),('red','blue'),('pink','green'),
    ('pink','teal'),('purple','green'),('yellow','blue'),('yellow','purple'))}


def tagged_hues(group):
    labels = ' '.join([group.get('name') or '',*map(str,group.get('colors') or [])]).lower()
    return {WORDS[word] for word in re.findall('[a-z]+',labels) if word in WORDS}


def clear_hue(image):
    # Require center evidence stronger than the surroundings, with fabric in
    # several patches. Tiny accessories and flat backgrounds are unreliable.
    small = image.resize((84,108))
    hsv = np.asarray(small.convert('HSV'), dtype=np.float32)
    h,s,v = hsv[:,:,0]*360/255,hsv[:,:,1]/255,hsv[:,:,2]/255
    vivid = (s > .48) & (v > .32)
    tests = {'red': ((h>=350)|(h<8)) & (s>.68), 'pink': (h>=308)&(h<350),
             'green': (h>=74)&(h<159), 'teal': (h>=159)&(h<189),
             'blue': (h>=189)&(h<247), 'purple': (h>=260)&(h<303),
             'yellow': (h>=41)&(h<66)&(s>.6)}
    scores = []
    for hue, match in tests.items():
        mask = match & vivid
        core = mask[30:84,24:60]
        amount = float(core.mean())
        if amount < .035:
            continue
        border = (mask.sum()-mask[13:96,11:73].sum())/(mask.size-83*62)
        if border > amount*.38 or (core.reshape(6,9,4,9).mean(axis=(1,3))>.19).sum()<2:
            continue
        scores.append((amount, hue))
    scores.sort(reverse=True)
    if not scores or scores[0][0]<.095 or (len(scores)>1 and scores[1][0]>=.22*scores[0][0]):
        return None
    return scores[0][1]


@lru_cache(maxsize=32000)
def _photo_hue(path, stamp, digest):
    from engine import linked, stat_key
    if linked(path) or stat_key(path)!=stamp:
        return None
    with Image.open(path) as raw:
        raw.draft('RGB',(128,128))
        raw.thumbnail((224,224))
        hue = clear_hue(ImageOps.exif_transpose(raw).convert('RGB'))
    return hue if stat_key(path)==stamp else None


def photo_hue(item):
    if not item.get('stamp') or not item.get('path') or item.get('media_type','image')!='image':
        return None
    try:
        return _photo_hue(Path(item['path']),item['stamp'],item.get('analysis_sha') or item.get('sha'))
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        return None


def reference_hue(group, items, refs):
    tags = tagged_hues(group)
    if len(tags)>1 or tags & NEUTRALS:
        return None
    votes = {photo_hue(items[i]) for i in refs[:5] if i in items} - {None}
    evidence = votes | tags
    return next(iter(evidence)) if len(evidence)==1 else None


def clash(hue, other):
    return bool(hue and other and frozenset((hue,other)) in OPPOSITES)


def clothing_clash(a, b):
    # Only the clothing prompts distinguish orange fabric from warm skin.
    return clash(a, b) or {a,b} == {'orange','green'}


def color_adjustment(group, colors):
    """A repeated clothing hue boosts matching tags. Never remove a candidate."""
    tags = tagged_hues(group)
    if not tags or not colors:
        return 0., ''
    for hue, weight in colors:
        if hue in tags:
            return (.065 if hue in NEUTRALS else .16)*weight, hue.title()+' color match'
    hue, weight = colors[0]
    if any(hue in pair and tags.intersection(pair) for pair in NEIGHBORS):
        return .065*weight,'Similar to '+hue
    if weight>=.7 and len(tags)==1 and len(colors)==1 and clash(hue,next(iter(tags))):
        return -.12*weight, 'Different color'
    return 0., ''


def region(image, poses, *, with_pose=False):
    # A shoulder-to-hip polygon follows the person, independent of orientation.
    w,h=image.size
    mask=Image.new('L',image.size)
    for pose in poses:
        p=pose.get('landmarks',[])
        if len(p)<25:
            continue
        pts=[p[i] for i in (11,12,24,23)]
        if any(min(a.get('visibility') or 0,a.get('presence') or 0)<.48 or
               a.get('x') is None or a.get('y') is None for a in pts):
            continue
        xy=np.array([(a['x']*w,a['y']*h) for a in pts])
        if not np.isfinite(xy).all():
            continue
        shoulders,hips=xy[:2].mean(0),xy[2:].mean(0)
        for n in range(4):
            mid=shoulders if n<2 else hips
            xy[n]=mid+(xy[n]-mid)*1.17+(hips-shoulders)*(-.07 if n<2 else .25)
        ImageDraw.Draw(mask).polygon([tuple(a) for a in xy],fill=255)
        if np.count_nonzero(np.asarray(mask))>w*h*.018:
            return (mask, True) if with_pose else mask
        mask.paste(0,(0,0,w,h))
    ImageDraw.Draw(mask).rectangle((w*.28,h*.27,w*.72,h*.76),fill=255)
    return (mask, False) if with_pose else mask


def color_votes(image,mask):
    hsv=np.asarray(image.resize((112,144)).convert('HSV'),dtype=np.float32)
    h,s,v=hsv[:,:,0]*360/255,hsv[:,:,1]/255,hsv[:,:,2]/255
    inside=np.asarray(mask.resize((112,144)))>128
    edge=np.ones_like(inside)
    edge[12:-12,13:-13]=False
    edge &= ~inside
    if not inside.any() or not edge.any():
        return {}
    vivid=(s>.38)&(v>.24)
    tests={'red':((h>=350)|(h<9))&(s>.57),'pink':(h>=303)&(h<350),
           'orange':(h>=9)&(h<38)&(s>.79),'yellow':(h>=38)&(h<68)&(s>.54),
           'green':(h>=68)&(h<162),'teal':(h>=162)&(h<191),
           'blue':(h>=191)&(h<251),'purple':(h>=251)&(h<303),
           'white':(s<.17)&(v>.82),'black':v<.18,'gray':(s<.10)&(v>.28)&(v<.75)}
    out={}
    for hue,match in tests.items():
        neutral=hue in NEUTRALS
        if not neutral:
            match &= vivid
        signal=float(match[inside].mean()-.85*match[edge].mean())
        if signal>(.18 if neutral else .018):
            out[hue]=min(1.,signal/(.45 if neutral else .09))*(.65 if neutral else 1.)
    return out


def visibility(image, mask, located, colors):
    """Prefer a clear, in-frame torso with visible fabric over skin, scenery or blur."""
    size = (112, 144)
    inside = np.asarray(mask.resize(size)) > 128
    if not inside.any():
        return 0.
    small = image.resize(size)
    hsv = np.asarray(small.convert('HSV'), dtype=np.float32)
    hue, sat, value = hsv[:,:,0]*360/255, hsv[:,:,1]/255, hsv[:,:,2]/255
    # A skin-like region alone isn't positive evidence. White and dark fabrics
    # can still qualify when there is visible detail and contrast.
    warm = ((hue < 44) | (hue > 344)) & (sat < .70) & (sat > .11)
    fabric = inside & ~warm & (value > .045) & (value < .992)
    gray = np.asarray(small.convert('L'), dtype=np.float32)
    gy,gx = np.gradient(gray)
    edges = np.hypot(gx,gy)
    clarity = min(1., float(edges[inside].mean()) / 8.)
    coverage = min(1., float(fabric.sum()/inside.sum()) * 2.5)
    localized = max(colors.values(), default=0.)
    exposed = min(1., float(gray[inside].std()) / 32.)
    area = min(1., float(inside.mean()) / .14)
    # When pose detection is unavailable use softer center-region evidence.
    score = (.35*located*area + .26*localized + .21*coverage + .18*clarity)
    return score * (.22 + .78*exposed) * (.48 + .52*clarity)


class Clothing:
    """Reuse an installed crop worker if available, without installing new models."""
    def __init__(self, helpers):
        self.worker=None
        if '_BodyCropWorker' not in helpers:
            return
        cache=helpers['LibraryStore']._crop_engine_cache()
        version=f'{sys.implementation.cache_tag}-{sys.platform}-{64 if sys.maxsize > 2**32 else 32}bit'
        deps=cache/f"mediapipe-{helpers['BODY_CROP_MEDIAPIPE_VERSION']}-{version}"
        model=cache/'models'/(helpers['BODY_CROP_MODEL_SHA256']+'.task')
        if not deps.is_dir() or not model.is_file():
            return
        try:
            if helpers['hashlib'].sha256(model.read_bytes()).hexdigest()==helpers['BODY_CROP_MODEL_SHA256']:
                self.worker=helpers['_BodyCropWorker'](cache)
        except (ValueError,OSError,queue.Empty,subprocess.SubprocessError):
            pass

    def close(self):
        if self.worker:
            self.worker.close()
            self.worker=None

    def analyze(self, jpeg, *, inspect_frame=False):
        with Image.open(io.BytesIO(jpeg) if isinstance(jpeg,bytes) else jpeg) as raw:
            raw.draft('RGB',(640,640))
            im=ImageOps.exif_transpose(raw).convert('RGB')
        im.thumbnail((640,640))
        poses=[]
        if self.worker:
            preview=self.worker.preview_dir/('body-crop-'+uuid.uuid4().hex+'.jpg')
            try:
                im.save(preview,'JPEG',quality=92)
                poses=self.worker.request(preview)
            except (OSError,ValueError,queue.Empty,subprocess.SubprocessError):
                self.close()
            finally:
                preview.unlink(missing_ok=True)
        mask,located=region(im,poses,with_pose=True)
        colors=color_votes(im,mask)
        left,top,right,bottom=mask.getbbox()
        pad=round(max(right-left,bottom-top)*.16)
        crop=im.crop((max(0,left-pad),max(0,top-pad),min(im.width,right+pad),min(im.height,bottom+pad)))
        buf=io.BytesIO()
        crop.save(buf,'JPEG',quality=92)
        buf.seek(0)
        if inspect_frame:
            return colors,buf,visibility(im,mask,located,colors)
        return colors,buf


def summarize(votes):
    totals=Counter()
    for frame in votes:
        totals.update(frame)
    return [(key,round(min(1.,value/len(votes)*1.5),3)) for key,value in totals.most_common(2)
            if value>=max(.28,len(votes)*.12)]
