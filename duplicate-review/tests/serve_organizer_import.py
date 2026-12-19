"""Disposable Workbench and Library with one membership conflict and one queued image."""
import json
from pathlib import Path
import sys

from test_individual_imports import IndividualHTTPTests

fixture = IndividualHTTPTests()
fixture.setUp()
try:
    state = fixture.request('state')
    job, owner = state['job'], fixture.owner['id']
    conflict, fresh, solo = fixture.ids[6:9]
    path = Path(fixture.server.organizer.catalog[conflict]['path'])
    image, _ = fixture.store.import_bytes(path.read_bytes(), path.name, owner, [], {}, 'image/jpeg')
    fixture.store.create_set(owner, 'Previous shoot', [image['id']])
    state = fixture.request('save', dict(job=job, revision=state['state']['revision'],
                                        name='New shoot', ids=[conflict, fresh]))
    fixture.request('queue_individuals', dict(job=job, revision=state['state']['revision'],
                                             ids=[solo], options={'destination': 'main'}, character_id=owner))
    print(json.dumps({'url': f'http://127.0.0.1:{fixture.server.server_port}/organizer'}), flush=True)
    sys.stdin.readline()
finally:
    fixture.tearDown()
