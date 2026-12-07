"""Locally estimate clothing colors, keeping uncertain evidence optional."""
import io
import queue
import re
import subprocess
import sys
import uuid
from collections import Counter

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


def color_adjustment(group, colors):
    """A repeated clothing hue boosts matching tags. Never remove a candidate."""
    labels = ' '.join([group['name'],*map(str,group.get('colors') or [])]).lower()
    tags = {WORDS[word] for word in re.findall('[a-z]+',labels) if word in WORDS}
    if not tags or not colors:
        return 0., ''
    for hue, weight in colors:
        if hue in tags:
            return (.065 if hue in NEUTRALS else .16)*weight, hue.title()+' color match'
    hue, weight = colors[0]
    if any(hue in pair and tags.intersection(pair) for pair in NEIGHBORS):
        return .065*weight,'Similar to '+hue
    if weight>=.7 and hue not in NEUTRALS and tags-NEUTRALS:
        return -.12*weight, 'Different color'
    return 0., ''


def region(image, poses):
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
            return mask
        mask.paste(0,(0,0,w,h))
    ImageDraw.Draw(mask).rectangle((w*.28,h*.27,w*.72,h*.76),fill=255)
    return mask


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

    def analyze(self, jpeg):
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
        mask=region(im,poses)
        colors=color_votes(im,mask)
        left,top,right,bottom=mask.getbbox()
        pad=round(max(right-left,bottom-top)*.16)
        crop=im.crop((max(0,left-pad),max(0,top-pad),min(im.width,right+pad),min(im.height,bottom+pad)))
        buf=io.BytesIO()
        crop.save(buf,'JPEG',quality=92)
        buf.seek(0)
        return colors,buf


def summarize(votes):
    totals=Counter()
    for frame in votes:
        totals.update(frame)
    return [(key,round(min(1.,value/len(votes)*1.5),3)) for key,value in totals.most_common(2)
            if value>=max(.28,len(votes)*.12)]
