// Use the selected source part. Default ordering also drives Set navigation.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const read = p => fs.readFileSync(path.resolve(__dirname, '..', p), 'utf8');
const config = JSON.parse(read('release-standalone.json'));
const source = read(config.parts.find(p => p.endsWith('.part01.txt')));
const sample = (id,day,type='image') => ({id,created_at:`2025-01-${String(day).padStart(2,'0')}`,media_type:type});
const group = (...media_ids) => ({kind:'set',media_ids});

function fixture(media,sets){
  const state={library:{media,sets},categoryId:'all',mediaMode:'images',sortMode:'default',sortDirection:'asc'};
  const shadow={};
  vm.runInNewContext(source.slice(source.indexOf('  function categoryAdded('),source.indexOf('  function categoryName(')),{state,shadow});
  return {state, order:items=>Array.from(shadow.naiSortLibraryMedia(items),m=>m.id)};
}

test('Set links can run through hidden members. Other kinds and media types cannot bridge them',()=>{
  const [a,b,c,d,v]=[sample('a',7),sample('b',1),sample('c',3),sample('d',2),sample('v',1,'video')];
  const sets=[group('a','b'),group('b','c'),group('a','v'),group('v','d'),{...group('a','d'),kind:'duo'}];
  const {state,order}=fixture([a,b,c,d,v],sets);
  const view=[d,c,a];
  assert.deepEqual(order(view),['c','a','d']);
  assert.deepEqual(view.map(m=>m.id),['d','c','a']);
  state.sortDirection='desc';
  assert.deepEqual(order(view),['d','a','c']);
  state.categoryId='favorites';
  b.featured=true;
  assert.deepEqual(order(view),['d','a','c']); // hidden favorites don't promote the group
  c.featured=true;
  assert.deepEqual(order(view),['a','c','d']);
  state.sortMode='imported';
  assert.deepEqual(order(view),['c','a','d']);
});

test('changes to Set order, media and dates take effect even inside the same snapshot',()=>{
  const [a,b,c,d]=['a','b','c','d'].map(id=>sample(id,1));
  const items=[c,d,b,a],sets=[group('d','a')];
  const {state,order}=fixture(items,sets);
  assert.deepEqual(order(items),['b','c','a','d']);
  sets[0].media_ids.reverse();
  assert.deepEqual(order(items),['a','d','b','c']);
  sets[0].media_ids[1]='c';
  assert.deepEqual(order(items),['a','c','b','d']);
  sets[0].kind='collection';
  assert.deepEqual(order(items),['a','b','c','d']);
  sets[0]=group('c','b');
  b.created_at='missing';
  assert.deepEqual(order(items),['b','c','a','d']);
  b.media_type='video';
  assert.deepEqual(order([a,c,d]),['a','c','d']);
  state.mediaMode='videos';
  state.categoryId='videos';
  c.media_type=d.media_type='video';
  d.created_at='2024-01-01';
  assert.deepEqual(order([d,b,c]),['b','c','d']);
});

test('reverse legacy overlap chains do not exhaust the JavaScript call stack',()=>{
  const media=Array.from({length:30000},(_,i)=>sample('f'+i,1+i%20));
  const sets=media.slice(1).map((m,i)=>group(m.id,media[i].id));
  const {order}=fixture(media,sets);
  assert.deepEqual(order([media[999],media[0]]),['f0','f999']);
});
