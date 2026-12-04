"""Create the disposable cross-product Trio fixture using actual Set save logic."""
import io
import json
from pathlib import Path
import runpy
import sys
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
SLOT = 'a315a315a315a315a315a315a315a315'

def seed(destination):
    destination.mkdir(parents=True, exist_ok=True)
    if any(destination.iterdir()):
        raise ValueError('Use an empty fixture folder.')
    runtime = runpy.run_path(str(ROOT/'runtime-src/companion-runtime.pyw'))
    store = runtime['LibraryStore'](destination)
    owner = store.add_character('Monte Fixture')['id']
    ids = []
    for i, size in enumerate([(720,960),(1000,640),(630,1100),(600,800)]):
        photo = Image.new('RGB',size,['darkcyan','sienna','indigo','seagreen'][i])
        draw = ImageDraw.Draw(photo)
        for y in range(0,size[1],80):
            for x in range(0,size[0],80):
                draw.text((x+4,y+4),f'{i+1} {x}/{y}',fill='white')
        buf = io.BytesIO()
        photo.save(buf,'PNG')
        m,_ = store.import_bytes(buf.getvalue(),f'Monte {i+1}.png',owner,[],{'kind':'fixture'},'image/png')
        store.set_categories(m['id'],[],in_all=i in (0,3))
        ids.append(m['id'])
    group = store.create_set(owner,'Card table',ids,preserve_placement=True)
    order = [ids[2],ids[0],ids[1]]
    recipe = dict(version=1,name='Evening Deal',card_number='TR-017',media_ids=order,
                  crops=dict(zip(order,[dict(x=.2,y=.7,zoom=1.4),dict(x=.65,y=.35,zoom=1.15),dict(x=.8,y=.4,zoom=1.8)])))
    store.set_trio(group['id'],SLOT,{'expected':None,'trio':recipe})
    if store._thumbnail_worker:
        store._thumbnail_queue.put(None)
        store._thumbnail_worker.join()
    assert json.loads((destination/'library.json').read_text(encoding='utf8'))['sets'][0]['after_hours_trios'][SLOT] == recipe
    print(json.dumps({'character':owner,'set':group['id'],'slot':SLOT,'trio':recipe}))

if __name__ == '__main__':
    seed(Path(sys.argv[1]))

