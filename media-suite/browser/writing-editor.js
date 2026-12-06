'use strict';

// Each run owns its native selection and undo stack. Offsets count only prose,
// so several instructions can occupy a single insertion point.
function manuscriptEditor() {
  const root = make('div');
  root.className = 'manuscript-input';
  let current, layout = '';
  const fields = () => Array.from(root.querySelectorAll(':scope > textarea, :scope > .instruction > textarea'));
  function read() {
    let text = '';
    const blocks = [];
    for (const field of fields()) {
      if (field.classList.contains('prose')) text += field.value;
      else blocks.push({offset:text.length, text:field.value});
    }
    return {text, blocks};
  }
  function position() {
    let offset = 0, blockIndex = 0;
    for (const field of fields()) {
      if (field === current && field.classList.contains('prose')) {
        return {offset:offset + field.selectionStart, blockIndex};
      }
      if (field.classList.contains('prose')) offset += field.value.length;
      else blockIndex++;
      if (field === current) break;
    }
    return {offset, blockIndex};
  }
  function focus(field, at) {
    if (!field) return;
    field.focus({preventScroll:true});
    field.setSelectionRange(at, at);
    fitBoundary(field);
    showCursor(field, true);
  }
  function showCursor(field, reveal = false) {
    const tool = el('cursor-tool');
    tool.hidden = true;
    if (!root.isConnected || document.activeElement !== field) return;
    let top = field.getBoundingClientRect().top;
    if (field.classList.contains('prose')) {
      const measure = make('div', field.value.slice(0,field.selectionStart));
      const style = getComputedStyle(field);
      measure.className = 'caret-measure';
      measure.style.font = style.font; measure.style.lineHeight = style.lineHeight;
      measure.style.width = field.clientWidth + 'px';
      const caret = make('span','\u200b');
      measure.append(caret); document.body.append(measure);
      top += caret.offsetTop;
      measure.remove();
      tool.style.top = (top + window.scrollY) + 'px';
      tool.hidden = false;
    }
    if (reveal && (top < 68 || top > innerHeight - 195)) window.scrollBy(0, top - innerHeight * .45);
  }
  function focusAt({offset, blockIndex}) {
    let start = 0, index = 0;
    for (const field of fields()) {
      if (!field.classList.contains('prose')) { index++; continue; }
      if (index === blockIndex && offset <= start + field.value.length) {
        focus(field, Math.max(0, offset - start));
        return;
      }
      start += field.value.length;
    }
  }
  // An instruction already starts and ends its own line. Keep the actual
  // newlines in the textarea for saving, selection and cursor offsets.
  function fitBoundary(field) {
    if (!field.classList.contains('prose')) return;
    const before = field.previousElementSibling?.classList.contains('instruction');
    const after = field.nextElementSibling?.classList.contains('instruction');
    const editing = document.activeElement === field;
    field.classList.toggle('join-start', Boolean(before && field.value.startsWith('\n') &&
      !(editing && field.selectionStart === 0)));
    field.classList.toggle('join-end', Boolean(after && field.value.endsWith('\n') &&
      !(editing && field.selectionEnd === field.value.length)));
    field.classList.toggle('between-boxes', Boolean(before && after && !field.value));
  }
  function fitBoundaries() {
    for (const field of root.querySelectorAll(':scope > .prose')) fitBoundary(field);
  }
  function change() {
    fitBoundaries();
    root.dispatchEvent(new Event('input', {bubbles:true}));
  }
  function insert(field, initial = '') {
    const at = field.selectionStart;
    const after = field.value.slice(at);
    field.value = field.value.slice(0, at);
    const box = instruction(initial);
    field.after(box, prose(after));
    change();
    focus(box.firstElementChild, initial.length);
  }
  function remove(box) {
    const left = box.previousElementSibling, right = box.nextElementSibling;
    const at = left.value.length;
    left.value += right.value;
    box.remove(); right.remove(); change(); focus(left, at);
  }
  function fieldFor(value, label) {
    const field = make('textarea');
    field.rows = 1;
    field.value = value;
    field.setAttribute('aria-label', label);
    field.onfocus = () => { current = field; fitBoundary(field); showCursor(field); };
    field.onblur = () => { fitBoundary(field); el('cursor-tool').hidden = true; };
    field.onselectionchange = () => { fitBoundary(field); showCursor(field, true); };
    return field;
  }
  function instruction(value) {
    const box = make('div'), field = fieldFor(value, 'Instruct Block');
    box.className = 'instruction';
    field.placeholder = 'What should the AI write?';
    field.maxLength = 12000;
    field.onkeydown = e => {
      if (e.isComposing || e.ctrlKey || e.metaKey || e.altKey) return;
      if ((e.key === 'Enter' && !e.shiftKey) || e.key === '}' || e.key === 'Escape') {
        e.preventDefault();
        if (field.value) focus(box.nextElementSibling, 0);
        else remove(box);
      } else if (e.key === 'Backspace' && !field.value) {
        e.preventDefault(); remove(box);
      }
    };
    const close = make('button', '\uE711');
    close.className = 'icon'; close.title = 'Remove instruction';
    close.setAttribute('aria-label', close.title);
    close.onclick = () => remove(box);
    box.append(field, close);
    return box;
  }
  function prose(value) {
    const field = fieldFor(value, 'Edit accepted passage');
    field.className = 'prose';
    field.oninput = () => fitBoundary(field);
    field.onbeforeinput = e => {
      if (e.inputType === 'insertText' && e.data === '{' && !e.isComposing) {
        e.preventDefault(); insert(field);
      }
    };
    field.onpaste = e => {
      const pasted = e.clipboardData.getData('text/plain').replace(/\r\n?/g, '\n');
      if (!/[{}]/.test(pasted)) return;
      e.preventDefault();
      const parts = pasted.split(/\{([^{}]*)\}/g);
      if (parts.some((part,i) => i % 2 === 0 && /[{}]/.test(part))) {
        warn('Close each pasted instruction with a matching brace.'); return;
      }
      const suffix = field.value.slice(field.selectionEnd);
      field.value = field.value.slice(0, field.selectionStart) + parts[0];
      let last = field;
      for (let i = 1; i < parts.length; i += 2) {
        const next = prose(parts[i+1]);
        last.after(instruction(parts[i].trim()), next);
        last = next;
      }
      const at = last.value.length;
      last.value += suffix; change(); focus(last, at);
    };
    field.onkeydown = e => {
      if (e.isComposing || e.ctrlKey || e.metaKey || e.altKey || field.selectionStart !== field.selectionEnd) return;
      const previous = field.previousElementSibling, next = field.nextElementSibling;
      if (!e.shiftKey) {
        const section = root.parentElement;
        const back = !previous && !field.selectionStart && ['ArrowLeft','ArrowUp'].includes(e.key);
        const forward = !next && field.selectionEnd === field.value.length && ['ArrowRight','ArrowDown'].includes(e.key);
        const target = back ? section.previousElementSibling?.querySelector('.manuscript-input > .prose:last-child') :
          forward ? section.nextElementSibling?.querySelector('.manuscript-input > .prose:first-child') : null;
        if (target) {
          e.preventDefault();
          focus(target, back ? target.value.length : 0);
          return;
        }
      }
      if (!field.selectionStart && previous?.classList.contains('instruction') && ['Backspace','ArrowLeft','ArrowUp'].includes(e.key)) {
        e.preventDefault();
        const box = previous.firstElementChild;
        if (e.key === 'Backspace' && !box.value) remove(previous);
        else focus(box, box.value.length);
      } else if (field.selectionEnd === field.value.length && next?.classList.contains('instruction') && ['ArrowRight','ArrowDown'].includes(e.key)) {
        e.preventDefault(); focus(next.firstElementChild, 0);
      }
    };
    return field;
  }
  function draw({text, blocks}, jobs = []) {
    for (const card of root.querySelectorAll(':scope > .draft')) el('drafts').append(card);
    root.replaceChildren();
    current = null;
    let start = 0;
    for (let index = 0; index <= blocks.length; index++) {
      const block = blocks[index];
      for (const job of jobs.filter(j => j.blockIndex === index)) {
        root.append(prose(text.slice(start, job.offset)), cards.get(job.id).node);
        start = job.offset;
      }
      root.append(prose(text.slice(start, block?.offset ?? text.length)));
      if (block) { root.append(instruction(block.text)); start = block.offset; }
    }
    fitBoundaries();
  }
  function place(jobs) {
    const signature = jobs.map(j => j.id).join(',');
    if (signature === layout) return;
    const point = current && position(), active = current === document.activeElement;
    layout = signature;
    draw(read(), jobs);
    if (active && point) focusAt(point);
  }
  return {root, read, position, focusAt, place, write(data) { layout = ''; draw(data); }};
}
