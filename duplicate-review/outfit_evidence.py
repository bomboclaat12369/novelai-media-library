"""Compare visible garment colors within one open group. Never download or store images."""
from collections import defaultdict
from contextlib import ExitStack
from itertools import combinations, product
from pathlib import Path
import hashlib
import json
import math
import os
import subprocess
import sys

VERSION = 'outfit-regions-v1'
POSE = '5134a3aad27a58b93da0088d431f366da362b44e3ccfbe3462b3827a839011b1'
FACE = '64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff'
CLOTHES = 'c6748b1253a99067ef71f7e26ca71096cd449baefa8f101900ea23016507e0e0'


def visible(rows, region):
    return [r[region]['palette'] for r in rows if r.get(region,{}).get('area',0)>=.035]


def contrast(left, right, region):
    """Require at least two consistent views on each side."""
    def similarity(x,y):
        return sum(math.sqrt(a*b) for a,b in zip(x,y))
    a,b=visible(left,region),visible(right,region)
    if min(len(a),len(b))<2:
        return False
    if any(similarity(x,y)<.72 for side in (a,b) for x,y in combinations(side,2)):
        return False
    return all(similarity(x,y)<.33 for x,y in product(a,b))


def conflicts(groups, evidence):
    result=[]
    for p,q in combinations(groups,2):
        left,right=([evidence.get(i,{}) for i in groups[k]] for k in (p,q))
        zones=[zone for zone in ('upper','lower') if contrast(left,right,zone)]
        if zones:
            result.append(dict(posts=[p,q],regions=zones))
    return result


def sources(organizer, row):
    """Resolve the paths under the lock. Run the worker after releasing it."""
    from set_matching import independent_photos, post_ids
    groups=defaultdict(list)
    for ident in row['members']:
        post=row['posts'].get(ident)
        if post and post_ids(organizer.catalog[ident])=={post}:
            groups[post].append(ident)
    groups={p:g for p,g in groups.items() if len(g)>=2}
    ids=[i for g in groups.values() for i in g]
    if len(groups)<2 or len(ids)>12 or not independent_photos(organizer.catalog,ids):
        return None
    paths={}
    for i in ids:
        try:
            path=organizer.original_path(i,organizer.bound[0],organizer.scope)
        except (OSError,ValueError):
            continue
        paths[i]=[str(path),organizer.catalog[i]['sha']]
    return groups,paths


def run_local(groups, paths):
    signals=analyze(paths)
    comparable=any(sum(len(visible([signals.get(i,{}) for i in ids],region))>=2
                       for ids in groups.values())>=2 for region in ('upper','lower'))
    return dict(rule=VERSION,checked=list(signals),conflicts=conflicts(groups,signals),
                available=bool(signals),comparable=comparable)


def analyze(paths):
    local=os.environ.get('LOCALAPPDATA') or os.environ.get('XDG_CACHE_HOME')
    cache=(Path(local) if local else Path.home()/'.cache')/'NovelAI Media Library'/'card-crop-engine'
    version=f'{sys.implementation.cache_tag}-{sys.platform}-{64 if sys.maxsize>2**32 else 32}bit'
    deps=cache/('mediapipe-0.10.32-'+version)
    if not paths or not deps.is_dir() or not all((cache/'models'/(h+ext)).is_file()
            for h,ext in ((POSE,'.task'),(FACE,'.task'),(CLOTHES,'.tflite'))):
        return {}
    try:
        result=subprocess.run([sys.executable,'-I','-S','-B',str(Path(__file__).resolve()),str(deps)],
            input=json.dumps(paths).encode(),stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=25,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),check=True)
        return json.loads(result.stdout)
    except (OSError,subprocess.SubprocessError,ValueError):
        return {}


# Only regional color bins leave the isolated worker.
def palette(pixels):
    rgb=pixels.astype(float)/255
    mx=rgb.max(1); mn=rgb.min(1); ch=mx-mn
    sat=ch/np.maximum(mx,1e-6)
    r,g,b=rgb.T
    h=np.where(mx==r,(g-b)/np.maximum(ch,1e-6),np.where(mx==g,2+(b-r)/np.maximum(ch,1e-6),4+(r-g)/np.maximum(ch,1e-6)))%6*60
    color=np.digitize(h,[14,42,68,161,194,253,300,348])+3
    color[color==11]=3
    warm=(h>=7)&(h<44)
    color[warm&(mx<.66)]=11
    color[warm&(mx>=.66)&(sat<.43)]=12
    color[(h<14)&(mx>=.76)&(sat<.69)]=10
    color[(sat<.175)|(ch<.057)]=1
    color[((mx>.76)&(sat<.16))|((mx>.85)&(sat<.21))]=2
    color[mx<.235]=0
    swatches=np.bincount(color,minlength=13).astype(float)/len(color)
    return np.round(swatches,5).tolist()


def describe(original,workers):
    face,seg,pose=workers
    with Image.open(original) as im:
        if im.width*im.height>40000000 or getattr(im,'n_frames',1)!=1:raise ValueError('Unexpected input')
        im.draft('RGB',(560,560))
        im=ImageOps.exif_transpose(im).convert('RGB')
        im.thumbnail((640,640))
        rgb=np.asarray(im)
    frame=mp.Image(image_format=mp.ImageFormat.SRGB,data=np.ascontiguousarray(rgb))
    found=pose.detect(frame).pose_landmarks
    if len(found)!=1 or len(face.detect(frame).face_landmarks)>1:
        return dict(skip='uncertain subject count')
    lm=found[0]
    height,width=rgb.shape[:2]
    pts=np.array([(l.x*width,l.y*height) for l in lm])
    top=pts[[11,12]].mean(0);bottom=pts[[23,24]].mean(0)
    axis=bottom-top;span=np.linalg.norm(axis)
    if span<height*.135 or min(lm[i].visibility for i in (11,12))<.45:return dict(skip='framing')
    result=seg.segment(frame)
    cloth=result.confidence_masks[4].numpy_view().squeeze()
    if cloth.shape!=(height,width):raise ValueError('Unexpected fabric mask size')
    yy,xx=np.ogrid[:height,:width]
    t=((xx-top[0])*axis[0]+(yy-top[1])*axis[1])/span**2
    side=np.abs((xx-top[0])*axis[1]-(yy-top[1])*axis[0])/span**2
    # Exclude background, uncertain pixels and material outside the central body.
    keep=(cloth>.68)&(side<.5)
    info={}
    for region,lo,hi in [('upper',-.04,.61),('lower',.64,1.38)]:
        mask=keep&(t>lo)&(t<hi)
        size=int(mask.sum())
        if size<max(.018*span**2,95):continue
        info[region]=dict(palette=palette(rgb[mask]),area=round(size/span**2,4))
    return info or dict(skip='no reliable fabric signal')


def worker(deps):
    global np,mp,Image,ImageOps
    def offline(event,args):
        if event in ('socket.connect','socket.getaddrinfo','socket.bind','socket.sendto'):
            raise PermissionError('Local clothing check only')
    sys.addaudithook(offline)
    os.environ['MPLCONFIGDIR']=str(deps.parent/'matplotlib-cache')
    sys.path.insert(0,str(deps))
    import numpy as np
    import mediapipe as mp
    from PIL import Image,ImageOps
    if mp.__version__!='0.10.32':
        raise ValueError('Unexpected pose runtime')
    vis=mp.tasks.vision
    def model(h,ext='.task'):
        raw=(deps.parent/'models'/(h+ext)).read_bytes()
        if hashlib.sha256(raw).hexdigest()!=h:
            raise ValueError('Model changed')
        return mp.tasks.BaseOptions(model_asset_buffer=raw)
    paths=json.load(sys.stdin)
    if len(paths)>12:
        raise ValueError('Too many photos for this group')
    output={}
    with ExitStack() as stack:
        face=stack.enter_context(vis.FaceLandmarker.create_from_options(vis.FaceLandmarkerOptions(base_options=model(FACE),num_faces=3)))
        segment=stack.enter_context(vis.ImageSegmenter.create_from_options(vis.ImageSegmenterOptions(base_options=model(CLOTHES,'.tflite'),output_confidence_masks=True)))
        pose=stack.enter_context(vis.PoseLandmarker.create_from_options(vis.PoseLandmarkerOptions(base_options=model(POSE),num_poses=2)))
        if segment.labels[4]!='clothes':
            raise ValueError('Unexpected segmentation labels')
        for i,(name,digest) in paths.items():
            try:
                path=Path(name)
                if not path.is_absolute() or path.resolve()!=path or not path.is_file():
                    continue
                with path.open('rb') as f:
                    if hashlib.file_digest(f,'sha256').hexdigest()!=digest:
                        continue
                    f.seek(0)
                    output[i]=describe(f,(face,segment,pose))
            except (OSError,ValueError,RuntimeError,Image.DecompressionBombError):
                continue
    print(json.dumps(output,allow_nan=False))


if __name__=='__main__':
    worker(Path(sys.argv[1]))
