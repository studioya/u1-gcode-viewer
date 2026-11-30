/* No orphans. Text: the last two words of every text block are joined with a no-break space
   (a trailing "· 2023" rides with the word before it), backing up text-wrap: pretty.
   Tags: if a tag list ends with one tag alone on its row, the nearest tag that fixes it moves to the end. */
(() => {
  const W = /[\p{L}\p{N}]/u;
  const skip = 'svg,script,style,.sk-tag,.sk-tape,button,#dock,#warn';
  function glue(el) {
    const nodes = [], tw = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    let n; while ((n = tw.nextNode())) if (!n.parentElement.closest(skip)) nodes.push(n);
    const map = []; let s = '';
    nodes.forEach((nd) => { for (let i = 0; i < nd.textContent.length; i++) { map.push([nd, i]); s += nd.textContent[i]; } });
    const toks = []; const re = /\S+/g; let m; while ((m = re.exec(s))) toks.push([m.index, m.index + m[0].length, m[0]]);
    let words = 0, k = -1;
    for (let i = toks.length - 1; i >= 0; i--) if (W.test(toks[i][2]) && ++words === 2) { k = i; break; }
    if (k < 0) return;
    const fix = new Map();
    for (let c = toks[k][1]; c < s.length; c++) if (s[c] === ' ') { const [nd, i] = map[c]; (fix.get(nd) || fix.set(nd, []).get(nd)).push(i); }
    fix.forEach((idx, nd) => { const a = nd.textContent.split(''); idx.forEach((i) => { a[i] = '\u00a0'; }); nd.textContent = a.join(''); });
  }
  const blocks = () => [...document.querySelectorAll('#app *')].filter((e) => !e.closest(skip)
    && [...e.childNodes].some((c) => c.nodeType === 3 && c.textContent.trim())
    && getComputedStyle(e).display !== 'inline' && !(e.parentElement && e.parentElement.closest('.nw')));
  function tagRows(g) {
    const kids = g.__order || (g.__order = [...g.children]);
    kids.forEach((c) => g.appendChild(c));
    const lastRow = () => { const t = [...g.children].map((c) => Math.round(c.getBoundingClientRect().top)), mx = Math.max(...t); return [new Set(t).size, t.filter((x) => x === mx).length]; };
    const [rows, last] = lastRow();
    if (rows < 2 || last > 1) return;
    for (let i = kids.length - 2; i >= 0; i--) { g.appendChild(kids[i]); if (lastRow()[1] > 1) return; kids.forEach((c) => g.appendChild(c)); }
    for (let i = kids.length - 2; i >= 0; i--) for (let j = i - 1; j >= 0; j--) {
      g.appendChild(kids[j]); g.appendChild(kids[i]); if (lastRow()[1] > 1) return; kids.forEach((c) => g.appendChild(c));
    }
  }
  const tags = () => new Set([...document.querySelectorAll('.sk-tag')].map((t) => t.parentElement)).forEach(tagRows);
  blocks().forEach(glue);
  tags();
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(tags);
  let tm; addEventListener('resize', () => { clearTimeout(tm); tm = setTimeout(tags, 120); });
})();
