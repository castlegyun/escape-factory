/* 서버 없이 노는 공개 페이지용. game.py 의 Play 와 app.py 의 응답을 그대로 옮겼다. 같은지는 tests/pages_browser.py 가 견준다. */
const localApi = (() => {
  const norm = s => s.replace(/[\s\-_.,:·/]+/g, '').toLowerCase(), plays = {};
  const load = async p => { const r = await fetch(p); if (!r.ok) throw Error('게임을 불러오지 못했습니다. 새로고침해 주세요.'); return r.json() };
  class Play {
    constructor(g) { Object.assign(this, { g, have: [], seen: new Set, opened: new Set, hinted: {}, wrong: 0, acts: 0, t: Date.now(), escaped: false }); this.names = Object.fromEntries(g.plan.items.map(i => [i.id, i.name])) }
    has(ids) { return ids.every(i => this.have.includes(i)) }
    plan(r) { return this.g.plan.rooms.find(x => x.id == r) }
    done(r, id) { const t = this.g.rooms[r].things.find(x => x.id == id); return !!t && (t.lock ? this.opened : this.seen).has(r + '/' + id) }
    visible(r) { return this.plan(r) && this.g.rooms[r] && this.has(this.plan(r).needs) ? this.g.rooms[r].things.filter(t => t.hidden_in == null || this.done(r, t.hidden_in)) : [] }
    find(r, id) { return this.visible(r).find(t => t.id == id) }
    take(t) { if (t.item && !this.have.includes(t.item)) this.have.push(t.item) }
    look(r, id) {
      const t = this.find(r, id); if (!t) return '그런 것은 보이지 않습니다.';
      this.seen.add(r + '/' + id);
      if (t.lock && !this.opened.has(r + '/' + id)) return t.look;
      this.take(t); return t.look + (t.lock ? '\n' + t.inside : '')
    }
    answer(r, id, given) {
      const t = this.find(r, id), k = r + '/' + id; if (!t?.lock) return '잠긴 것이 아닙니다.';
      if (this.opened.has(k)) return '이미 열었습니다.';
      if (['number', 'word'].includes(t.lock.kind)) given = [given.join('')];
      if (given.map(norm).join('\n') != t.lock.answer.map(norm).join('\n')) { this.wrong++; return '맞지 않습니다. ' + t.lock.wrong }
      this.opened.add(k); this.take(t); return '열렸습니다!\n' + t.inside
    }
    hint(r, id) {
      const t = this.find(r, id), k = r + '/' + id; if (!t?.lock || !this.seen.has(k)) return '먼저 잠긴 것을 살펴보세요.';
      this.hinted[k] = Math.min((this.hinted[k] || 0) + 1, t.lock.hints.length); return t.lock.hints.slice(0, this.hinted[k]).join('\n')
    }
    escape(c) {
      const f = this.g.plan.final; if (!this.has(this.g.plan.exit_needs)) return '아직 나갈 수 없습니다.';
      if (f && c != f.answer) { if (!f.options.includes(c)) return '답을 골라 주세요.'; this.wrong++; return f.wrong_ending }
      this.escaped = true; return this.g.plan.ending
    }
    view() {
      const p = this.g.plan, f = p.final, ready = this.has(p.exit_needs);
      return { title: p.title, notes: p.rooms.filter(r => this.have.includes(r.gives)).map(r => ({ room: r.name, text: r.reveals })), final: f && ready ? { question: f.question, options: f.options } : null, goal: p.goal,
        rooms: p.rooms.map(r => { const ok = this.has(r.needs) && !!this.g.rooms[r.id];
          return { id: r.id, name: r.name, open: ok, needs: r.needs.filter(i => !this.have.includes(i)).map(i => this.names[i] ?? i), intro: ok ? this.g.rooms[r.id].intro : '',
            things: this.visible(r.id).map(t => { const k = r.id + '/' + t.id, seen = this.seen.has(k), opened = this.opened.has(k), L = seen ? t.lock : null;
              return { id: t.id, name: t.name, locked: !!t.lock && !opened, opened, spot: t.spot, face: seen ? t.face : null, seen, kind: L ? L.kind : null, options: L ? L.options : [], size: L ? (['number', 'word'].includes(L.kind) ? norm(L.answer[0]).length : L.answer.length) : 0 } }) } }),
        escaped: this.escaped, have: this.have.map(i => ({ id: i, name: this.names[i] ?? i })), can_escape: ready }
    }
  }
  const slots = g => { const o = {}; for (const [r, x] of Object.entries(g.rooms)) for (const s of ['wall', 'floor']) { const a = x.things.filter(t => t.spot == s); a.forEach((t, i) => o[r + '/' + t.id] = +((i + .5) / a.length).toFixed(4)) } return o };
  return async (u, b) => {
    if (u == '/api/games') return load('data/games.json');
    const [, what, id] = u.match(/^\/api\/(\w+)\/?([\w-]*)/);
    if (what == 'record') return load(`data/${id}-record.json`);
    if (what == 'play') { const g = await load(`data/${id}.json`), sid = String(Math.random()).slice(2), p = plays[sid] = new Play(g); return { sid, story: g.plan.story, view: p.view(), slots: slots(g), pics: g.pics } }
    if (what != 'act') throw Error('이 페이지에서는 할 수 없는 일입니다.');
    const p = plays[b.sid], room = b.room || '', thing = b.thing || '', v = b.value || [], was = [p.opened.size, p.have.length]; p.acts++;
    const text = b.do == 'look' ? p.look(room, thing) : b.do == 'answer' ? p.answer(room, thing, v) : b.do == 'hint' ? p.hint(room, thing) : p.escape(v[0] || '');
    const t = thing ? p.find(room, thing) : null, out = { text: text.trim(), question: t?.lock && !p.opened.has(room + '/' + thing) ? t.lock.question : '', opened: p.opened.size > was[0], got: p.have.length > was[1] ? p.names[p.have.at(-1)] : null, view: p.view() };
    if (p.escaped) out.score = { seconds: Math.round((Date.now() - p.t) / 1000), acts: p.acts, hints: Object.values(p.hinted).reduce((a, c) => a + c, 0), wrong: p.wrong };
    return out
  }
})();
