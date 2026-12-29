'use strict';

/* ------------------------------------------------------------------ voice
   Talking with a thread out loud (docs/VOICE.md, swim/voice.py). Gemini Live is the ears and the mouth, the
   thread's agent the brain and the hands. The page opens the Live session itself, over a WebSocket, with a
   short-lived token the server mints (POST …/voice); the setup is locked in the token by the server.

   Two parts:
   - VoiceSession: the session, the microphone, the playback, the voice model's tools. It needs none of the rest of
     this app, so the phone's web app starts it too: `SwimVoice.start({ wid, tid, onShow, onState, onCaption })`,
     `SwimVoice.stop()`, `SwimVoice.mute(on)`, `SwimVoice.session`.
   - The glue for this page: the Talk button in a thread's composer, and the pill that stays on screen while a
     session is open, whatever page is shown (who is talking, mute, hang up; a click goes to the conversation).

   The microphone needs a secure page: localhost, or HTTPS (on a phone, e.g. Tailscale Serve). */

const VOICE_IN = 16000, VOICE_OUT = 24000, VOICE_POLL = 2000, VOICE_CHUNK = 1600;   /* 100 ms of the owner's speech a message */
const VOICE_NOTE = '[Swim]';   /* what Swim itself tells the voice model starts with this; RULES says so */

/* An AudioWorklet that takes the microphone at the device's rate down to 16 kHz, 16-bit, in 100 ms pieces. */
const VOICE_WORKLET = `
class Down extends AudioWorkletProcessor {
  constructor() { super(); this.step = sampleRate / ${VOICE_IN}; this.at = 0; this.buf = new Int16Array(${VOICE_CHUNK}); this.n = 0; }
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (!ch) return true;
    for (; this.at < ch.length; this.at += this.step) {
      const s = Math.max(-1, Math.min(1, ch[Math.floor(this.at)]));
      this.buf[this.n++] = s < 0 ? s * 0x8000 : s * 0x7fff;
      if (this.n === this.buf.length) { this.port.postMessage(this.buf.buffer, [this.buf.buffer]); this.buf = new Int16Array(${VOICE_CHUNK}); this.n = 0; }
    }
    this.at -= ch.length;
    return true;
  }
}
registerProcessor('swim-down', Down);`;

function voiceB64(buf) {
  const bytes = new Uint8Array(buf);
  let s = '';
  for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  return btoa(s);
}
function voicePcm(b64) {
  const bin = atob(b64), bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  const pcm = new Int16Array(bytes.buffer, 0, bytes.length >> 1), out = new Float32Array(pcm.length);
  for (let i = 0; i < pcm.length; i++) out[i] = pcm[i] / 0x8000;
  return out;
}
/* The projection the voice model names: its exact title, else the newest whose title holds the words. */
function voicePick(list, title) {
  const low = (s) => String(s || '').toLowerCase().trim(), want = low(title);
  return list.slice().reverse().find((p) => low(p.title) === want)
    || list.slice().reverse().find((p) => low(p.title).includes(want) || want.includes(low(p.title)));
}

/* ------------------------------------------------------------ the follow-up queue
   The owner may talk about several subjects in one session. What comes back meanwhile (the agent's reply to an earlier
   request, a thread it started in another project that is done or waits on the owner) is not said when it lands: it
   waits in a queue and is given to the voice model at a lull, one at a time. These helpers need no page
   (tests/desktop/voice.test.js). */
const VOICE_LULL = 5000;   /* nobody spoke for this long: the subject at hand is over, a follow-up may come */
const VOICE_SOON = 2000;   /* the same for what should not wait: the answer to what was just asked, an agent that needs the owner */
const VOICE_GAP = 8000;    /* between two follow-ups, so they never come in a row without the owner's word */
const VOICE_STATES = { reply: 'replied', done: 'is done', waiting: 'needs the owner to go on' };

/* The follow-up to give now, or null: never while someone speaks, what should not wait first, else the oldest. */
function voiceNext(queue, now, s) {
  if (!queue.length || s.state !== 'listening' || now - (s.gaveAt || 0) < VOICE_GAP) return null;
  const item = queue.find((q) => q.soon) || queue[0];
  return now - Math.max(s.spokeAt || 0, s.saidAt || 0) >= (item.soon ? VOICE_SOON : VOICE_LULL) ? item : null;
}
/* What the voice model is told of one: who it is from, by name, what it is about, and who else waits. */
function voiceFollowText(item, others = []) {
  const from = item.project ? `${item.who} (project ${item.project})` : item.who;
  const also = others.length ? `\nAlso waiting, for after: ${others.map((o) => `${o.who} on "${o.title}"`).join('; ')}.` : '';
  return `Follow-up${item.away ? ' from while the owner was away' : ''}. ${from} ${VOICE_STATES[item.state] || item.state}, on "${item.title}": ${item.text}${also}`;
}
/* The threads followed, as news gives them (`follow`), set against what was known of each (`sigs`, key: state and
   last reply): the queue with what came back since. One that moved again replaces what waited of it. When a session
   opens (`first`), what is known is what an earlier session told (`told`, kept by the server): what came back while
   the owner was away joins the queue, unless they read it on screen since (an agent that still needs them stays). */
function voiceTrack(queue, sigs, follow, first) {
  for (const f of follow || []) {
    const sig = `${f.state}:${f.last}`;
    /* a thread followed only from now on (a call posted into it) carries how it stood then: what it held is not news */
    if (first ? f.told === sig || !(f.unread || f.state === 'waiting') : sigs[f.key] === sig || (!(f.key in sigs) && f.told === sig)) { sigs[f.key] = sig; continue; }
    sigs[f.key] = sig;
    queue = queue.filter((q) => q.key !== f.key);
    if (f.state === 'working' || !f.last) continue;
    queue.push({ key: f.key, sig, who: f.agent, project: f.project, title: f.title, state: f.state, text: f.text, soon: f.state === 'waiting', away: !!first });
  }
  return queue;
}

/* ------------------------------------------------------------ a session that went quiet
   A phone that locks, or a page put in the background, takes the microphone away (iOS stops it, Android freezes the
   tab), suspends the page's sound and may drop the WebSocket, without a word to the page. Back on screen, the session
   checks itself (`wake`) and picks up where it was, or says it is paused until a tap. What is wrong, from what the
   session holds (pure, tested): */
const VOICE_STALE = 10000;   /* hidden this long: the connection is not trusted any more, a new one carries the talk on */
const VOICE_DEAF = 4000;     /* no sound from the microphone this long, not muted: it is gone */
function voiceWrong(s, now) {
  if (!s || ['idle', 'opening', 'closed'].includes(s.state)) return [];
  const out = [];
  if (s.hiddenFor >= VOICE_STALE) out.push('away');
  if (s.ws !== 1) out.push('link');
  if (s.mic === 'ended' || s.micMuted) out.push('mic');
  if ((s.ctx || []).some((c) => c !== 'running')) out.push('sound');
  if (!s.muted && s.state !== 'paused' && s.frameAt && now - s.frameAt >= VOICE_DEAF) out.push('deaf');
  return out;
}

class VoiceSession {
  /* `call`: a call, not a thread: `onSaid(who, text)` keeps each turn heard, `onTool(c, s)` answers its own tools,
     `onLook(s)` runs at each look (a call's eyes: what the owner sees, told with see()). */
  constructor({ wid, tid, base = '/api', onState, onCaption, onShow, onError, call = false, onSaid, onTool, onLook } = {}) {
    Object.assign(this, { wid, tid, base, onState, onCaption, onShow, onError, call, onSaid, onTool, onLook });
    this.state = 'idle';     /* idle, opening, listening, speaking, closed */
    this.muted = false;
    this.handle = '';        /* to carry the conversation on in a new connection */
    this.heard = [];         /* the owner's words, as the session transcribed them */
    this.passed = 0;         /* where in them the next ask_agent starts: what came before went with the last one */
    this.held = false;       /* paused by the owner (Ctrl+P, the pill, another workspace): only they pick it up */
    this.asks = [];          /* ask_agent calls waiting for the agent's reply: { id, after } */
    this.agent = 'the agent'; this.title = '';   /* the thread's agent, by its name (news gives it) */
    this.queue = [];         /* follow-ups waiting for a lull (voiceNext) */
    this.sigs = {};          /* what is known of each thread followed (voiceTrack) */
    this.following = [];     /* those threads, as news last gave them */
    this.spokeAt = 0; this.saidAt = 0; this.gaveAt = 0;   /* when the owner last spoke, the voice last did, a follow-up was last given */
    this.told = new Set();   /* approvals the voice model was told about */
    this.asked = {};         /* approval id: where the owner's words start after its question */
    this.last = 0; this.activity = ''; this.toldAt = 0;
    this.playing = []; this.until = 0;
    this.frameAt = 0;        /* when the microphone last gave sound */
    this.hiddenAt = 0;       /* when the page left the screen */
  }
  async call(path, method = 'GET', body) {
    const res = await fetch(this.base + path, { method, headers: { 'Content-Type': 'application/json', 'X-Swim': '1' },
      body: body === undefined ? undefined : JSON.stringify(body) });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw Object.assign(new Error(data.detail || res.statusText), { status: res.status });
    return data;
  }
  set(state) { if (this.state !== state) { this.state = state; this.onState?.(state, this); } }
  fail(err) { this.onError?.(err); this.stop(); }

  /* What voiceWrong reads. */
  health(now = Date.now()) {
    const track = this.mic?.getAudioTracks()[0];
    return {
      state: this.state, muted: this.muted, frameAt: this.frameAt,
      hiddenFor: this.hiddenAt ? now - this.hiddenAt : 0,
      ws: this.ws?.readyState, mic: track?.readyState, micMuted: !!track?.muted,
      ctx: [this.inCtx?.state, this.out?.state],
    };
  }
  /* Back on screen, or the microphone went quiet: pick the talk up again, else pause until the owner taps
     (a browser lets a page's sound start again only after one). */
  async wake(tapped = false) {
    if (this.state === 'closed' || this.state === 'opening' || this.waking) return;
    if (this.state === 'paused' && !tapped) return;   /* only the owner's tap gives the sound back */
    const wrong = voiceWrong(this.health(), Date.now());
    this.hiddenAt = 0;
    if (!wrong.length && !(tapped && this.state === 'paused')) return;
    this.waking = true;
    const was = this.state;
    this.set('opening');
    try {
      this.hush();
      const resume = (c) => c && c.state !== 'running' && c.state !== 'closed'
        ? Promise.race([c.resume().catch(() => {}), new Promise((r) => setTimeout(r, 1500))]) : null;
      await Promise.all([resume(this.inCtx), resume(this.out)]);
      if (this.inCtx?.state !== 'running' || this.out?.state !== 'running') {
        if (tapped) throw new Error('The phone took the sound away and did not give it back. Tap Talk to start again.');
        this.set('paused'); return;
      }
      if (wrong.includes('mic') || wrong.includes('deaf') || was === 'paused') await this.listen();
      if (wrong.includes('away') || wrong.includes('link') || this.ws?.readyState !== 1) {
        const old = this.ws;
        this.again = false;
        await this.connect();   /* the session's handle carries the conversation on */
        try { old?.close(); } catch { /* gone */ }
      } else this.set('listening');
      this.frameAt = Date.now();
    } catch (err) { this.fail(err); } finally { this.waking = false; }
  }
  /* The microphone, taken (again) and wired to the worklet. */
  async listen() {
    this.mic?.getTracks().forEach((t) => t.stop());
    this.mic = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } });
    if (this.muted) this.mic.getAudioTracks().forEach((t) => { t.enabled = false; });
    try { this.source?.disconnect(); } catch { /* gone */ }
    this.source = this.inCtx.createMediaStreamSource(this.mic);
    this.source.connect(this.node);
  }
  away(hidden) {
    if (this.state === 'closed') return;
    if (hidden) { this.hiddenAt = this.hiddenAt || Date.now(); return; }
    this.wake();
  }

  /* Called from a click: a browser lets a page hear and speak only after one. */
  async start() {
    if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
      throw new Error('The microphone needs a secure page: open Swim on localhost, or over HTTPS (on a phone, e.g. Tailscale Serve).');
    }
    this.set('opening');
    this.out = new (window.AudioContext || window.webkitAudioContext)({ sampleRate: VOICE_OUT });
    this.inCtx = new (window.AudioContext || window.webkitAudioContext)();
    const url = URL.createObjectURL(new Blob([VOICE_WORKLET], { type: 'application/javascript' }));
    await this.inCtx.audioWorklet.addModule(url);
    URL.revokeObjectURL(url);
    this.node = new AudioWorkletNode(this.inCtx, 'swim-down');
    this.node.port.onmessage = (e) => { this.frameAt = Date.now(); this.speak(e.data); };
    await this.listen();
    this.frameAt = Date.now();
    const news = await this.call(`/ws/${this.wid}/threads/${this.tid}/voice/news?since=0`);
    /* what was said before the session is in its instructions; replies no session told and the owner has not read are queued */
    this.opened = news.last;
    this.last = news.told != null && news.unread ? Math.min(news.told, news.last) : news.last;
    this.agent = news.agent || this.agent; this.title = news.title || '';
    this.following = news.follow || [];
    this.queue = voiceTrack(this.queue, this.sigs, news.follow, true);
    await this.connect();
    this.poll = setInterval(() => {
      if (document.hidden) return;
      if (voiceWrong(this.health(), Date.now()).length) return this.wake();
      this.look().catch(() => {});
    }, VOICE_POLL);
    this.onAway = () => this.away(document.hidden);
    document.addEventListener('visibilitychange', this.onAway);
    window.addEventListener('pageshow', this.onAway);
  }
  async connect() {
    const got = await this.call(`/ws/${this.wid}/threads/${this.tid}/voice`, 'POST', { handle: this.handle });
    this.ready = false;
    const ws = this.ws = new WebSocket(`${got.url}?access_token=${encodeURIComponent(got.token)}`);
    ws.onopen = () => ws.send(JSON.stringify({ setup: { ...got.setup, sessionResumption: this.handle ? { handle: this.handle } : {} } }));
    ws.onmessage = async (e) => {
      try { this.hear(JSON.parse(typeof e.data === 'string' ? e.data : await e.data.text())); } catch (err) { console.warn('voice', err); }
    };
    ws.onclose = (e) => {
      if (ws !== this.ws || this.state === 'closed') return;
      if (document.hidden || this.waking || this.state === 'paused') return;   /* the phone locked, or paused: wake() carries on when the owner is back */
      if (this.handle && !this.again) { this.again = true; this.connect().catch((err) => this.fail(err)); return; }   /* the network dropped: once */
      this.fail(new Error(e.reason ? `The voice session closed: ${e.reason}` : 'The voice session closed.'));
    };
  }
  send(msg) { if (this.ws?.readyState === 1) this.ws.send(JSON.stringify(msg)); }
  speak(buf) {
    if (!this.ready || this.muted) return;
    this.send({ realtimeInput: { audio: { data: voiceB64(buf), mimeType: `audio/pcm;rate=${VOICE_IN}` } } });
  }
  note(text) { this.send({ realtimeInput: { text: `${VOICE_NOTE} ${text}` } }); }
  /* Context the voice model reads and does not answer: client content with no turn completion, so it waits in the
     conversation for the next thing the owner says (a call's eyes). */
  see(text) { this.send({ clientContent: { turns: [{ role: 'user', parts: [{ text: `${VOICE_NOTE} ${text}` }] }], turnComplete: false } }); }

  hear(msg) {
    if (msg.setupComplete) { this.ready = true; this.again = false; this.set('listening'); }
    if (msg.sessionResumptionUpdate?.resumable && msg.sessionResumptionUpdate.newHandle) this.handle = msg.sessionResumptionUpdate.newHandle;
    if (msg.goAway) {   /* the connection ends soon: carry on in a new one */
      const old = this.ws;
      this.connect().then(() => old.close()).catch((err) => this.fail(err));
    }
    const sc = msg.serverContent;
    if (sc) {
      if (sc.interrupted) this.hush();
      for (const p of sc.modelTurn?.parts || []) if (p.inlineData?.data) this.play(voicePcm(p.inlineData.data));
      if (sc.inputTranscription?.text) { this.spokeAt = Date.now(); this.heard.push(sc.inputTranscription.text); this.onCaption?.('you', sc.inputTranscription.text); this.onSaid?.('you', sc.inputTranscription.text); }
      if (sc.outputTranscription?.text) { this.onCaption?.('voice', sc.outputTranscription.text); this.onSaid?.('voice', sc.outputTranscription.text); }
      if (sc.turnComplete) this.onSaid?.('', '');   /* the voice's turn is over: what it said is kept */
    }
    for (const c of msg.toolCall?.functionCalls || []) this.tool(c).catch((err) => this.reply(c, { error: err.message }));
  }
  play(samples) {
    if (this.state === 'paused') return;
    const buf = this.out.createBuffer(1, samples.length, VOICE_OUT);
    buf.copyToChannel(samples, 0);
    const src = this.out.createBufferSource();
    src.buffer = buf; src.connect(this.out.destination);
    const at = Math.max(this.out.currentTime, this.until);
    src.start(at); this.until = at + buf.duration;
    this.playing.push(src);
    src.onended = () => { this.playing = this.playing.filter((s) => s !== src); if (!this.playing.length && this.state === 'speaking') { this.saidAt = Date.now(); this.set('listening'); } };
    this.set('speaking');
  }
  hush() {   /* the owner cut it off */
    for (const s of this.playing) { try { s.stop(); } catch { /* already over */ } }
    this.playing = []; this.until = 0;
    if (this.state === 'speaking') { this.saidAt = Date.now(); this.set('listening'); }
  }
  reply(c, result, scheduling) {
    this.send({ toolResponse: { functionResponses: [{ id: c.id, name: c.name, response: scheduling ? { result, scheduling } : { result } }] } });
  }

  /* The voice model's tools (TOOLS in voice.py). */
  async tool(c) {
    const a = c.args || {}, here = `/ws/${this.wid}/threads/${this.tid}`;
    if (c.name === 'ask_agent') {   /* the owner's own words go, cleaned by the server (voice.spoken); the voice model's are how it understood them */
      const said = this.heard.slice(this.passed).join('');
      this.passed = this.heard.length;
      const r = await this.call(`${here}/voice/ask`, 'POST', { text: a.text || '', said });
      this.asks.push({ id: c.id, name: c.name, after: r.sent });   /* answered with the agent's reply, in look() */
      return;
    }
    if (c.name === 'follow_ups') {   /* asked for: the whole queue goes now, and nothing of it is said twice */
      const waiting = this.queue.map((q) => ({ from: q.who, project: q.project || undefined, about: q.title, state: VOICE_STATES[q.state], said: q.text }));
      const working = this.following.filter((f) => f.state === 'working').map((f) => ({ from: f.agent, project: f.project, about: f.title }));
      if (this.asks.length) working.push({ from: this.agent, about: 'what the owner last asked' });
      for (const q of this.queue) if (q.ask) this.reply(q.ask, 'Given with follow_ups.', 'SILENT');
      const given = this.queue;
      this.queue = []; this.tell(given); this.gaveAt = Date.now(); this.onState?.(this.state, this);
      return this.reply(c, { waiting, working });
    }
    if (c.name === 'look_up') {
      const r = await this.call(`/ws/${this.wid}/voice/look_up`, 'POST', { query: a.query || '' });
      return this.reply(c, r.found.length ? r.found : 'Nothing in the knowledge bases, the documents or the history.', 'WHEN_IDLE');
    }
    if (c.name === 'read_page') {   /* one public page, fetched by the server (voice.read_page) */
      const r = await this.call(`/ws/${this.wid}/voice/page`, 'POST', { url: a.url || '' });
      return this.reply(c, r, 'WHEN_IDLE');
    }
    if (c.name === 'briefing') {   /* Zero's: every workspace's; elsewhere this one's (voice.reach) */
      const r = await this.call(`/ws/${this.wid}/voice/briefing`, 'POST', { since: a.since || '' });
      return this.reply(c, r.text, 'WHEN_IDLE');
    }
    if (c.name === 'read_thread') {
      const r = await this.call(`/ws/${this.wid}/voice/thread`, 'POST', { ref: a.ref || '' });
      return this.reply(c, r, 'WHEN_IDLE');
    }
    if (c.name === 'find_thread') {   /* a discussion by its words, in every workspace this voice reaches (voice.reach) */
      const r = await this.call(`/ws/${this.wid}/voice/threads`, 'POST', { query: a.query || '' });
      return this.reply(c, r, 'WHEN_IDLE');
    }
    if (c.name === 'tasks') {
      const r = await this.call(`/ws/${this.wid}/voice/tasks`, 'POST', { workspace: a.workspace || '', query: a.query || '', done: !!a.done });
      return this.reply(c, r.error ? r : r.text, 'WHEN_IDLE');
    }
    if (c.name === 'my_day') {
      const r = await this.call(`/ws/${this.wid}/voice/day`, 'POST', {});
      return this.reply(c, r.text, 'WHEN_IDLE');
    }
    if (c.name === 'read_source') {
      const r = await this.call(`/ws/${this.wid}/voice/source`, 'POST', { ref: a.ref || '' });
      return this.reply(c, r, 'WHEN_IDLE');
    }
    if (c.name === 'calendar') {   /* the owner's events, read by the server now (voiceapps.py) */
      const r = await this.call(`/ws/${this.wid}/voice/calendar`, 'POST', { start: a.start || '', days: a.days || 1 });
      return this.reply(c, r, 'WHEN_IDLE');
    }
    if (c.name === 'calendar_edit') {   /* nothing done yet: what will change, and the word the owner says */
      const r = await this.call(`${here}/voice/calendar`, 'POST', { do: a.do || '', event: a.event || '', title: a.title || '',
        start: a.start || '', end: a.end || '', calendar: a.calendar || '', notify: !!a.notify });
      if (r.approval) this.asked[r.approval] = this.heard.length;   /* only what the owner says after this counts */
      return this.reply(c, r, 'WHEN_IDLE');
    }
    if (c.name === 'find_mail') {
      const r = await this.call(`/ws/${this.wid}/voice/mail`, 'POST', { query: a.query || '', days: a.days || 30 });
      return this.reply(c, r, 'WHEN_IDLE');
    }
    if (c.name === 'read_mail') {
      const r = await this.call(`/ws/${this.wid}/voice/mail/read`, 'POST', { key: a.key || '' });
      return this.reply(c, r, 'WHEN_IDLE');
    }
    if (c.name === 'show') {
      const p = voicePick(this.projections || [], a.title);
      if (!p) return this.reply(c, `No projection called "${a.title}". There are: ${(this.projections || []).map((x) => x.title).join(', ') || 'none'}.`);
      this.onShow?.(p);
      return this.reply(c, `On the projector: ${p.title}.`);
    }
    if (c.name === 'answer_approval') {
      const from = this.asked[a.id] ?? this.heard.length;
      const r = await this.call(`${here}/voice/approvals/${encodeURIComponent(a.id || '')}`, 'POST', { transcript: this.heard.slice(from).join(' ') });
      return this.reply(c, r.say);
    }
    if (this.onTool) { const r = await this.onTool(c, this); if (r !== undefined) return this.reply(c, r, 'WHEN_IDLE'); }
    this.reply(c, { error: `no tool ${c.name}` });
  }

  /* What the agent did since: its replies and what it started elsewhere join the queue, the approvals it waits on
     are put to the owner at once. Then the queue gives one follow-up, when there is a lull. */
  async look() {
    if (!this.ready || this.state === 'paused') return;   /* paused: nothing is told until the owner picks it up */
    if (this.onLook) await this.onLook(this).catch(() => {});
    const n = await this.call(`/ws/${this.wid}/threads/${this.tid}/voice/news?since=${this.last}`);
    this.projections = n.projections;
    const who = this.agent = n.agent || this.agent, before = this.queue.length;
    for (const r of n.replies) {
      const ask = this.asks.find((x) => x.after < r.id);
      if (ask) this.asks = this.asks.filter((x) => x !== ask);
      /* the answer to the last thing asked is on the subject at hand; asked something else since, it waits for a lull */
      this.queue.push({ key: `own:${r.id}`, id: r.id, away: r.id <= this.opened, who, title: this.title, state: 'reply', text: r.text, ask, soon: !!ask && !this.asks.length });
    }
    this.last = Math.max(this.last, n.last);
    this.following = n.follow || [];
    this.queue = voiceTrack(this.queue, this.sigs, n.follow);
    for (const a of n.approvals) {
      if (this.told.has(a.id)) continue;
      this.told.add(a.id); this.asked[a.id] = this.heard.length;   /* only what the owner says after the question counts */
      this.note(a.word
        ? `Approval ${a.id}: ${who} wants to use ${a.tool}${a.what ? `: ${a.what}` : ''}. Its word is "${a.word}". Ask the owner to say it to allow it, in their own language, and say the word exactly as written.`
        : `Approval ${a.id}: ${who} wants to use ${a.tool}. It has no word: the owner answers it on screen.`);
    }
    const item = voiceNext(this.queue, Date.now(), this);
    if (item) {
      this.queue = this.queue.filter((q) => q !== item); this.gaveAt = Date.now();
      const text = voiceFollowText(item, this.queue);
      if (item.ask) this.reply(item.ask, text, 'WHEN_IDLE'); else this.note(text);
      this.tell([item]);
    }
    if (item || this.queue.length !== before) this.onState?.(this.state, this);
    const busy = n.running && n.activity && n.activity !== this.activity;
    if (busy && Date.now() - this.toldAt > 20000 && this.state === 'listening') {   /* a few words now and then, not every step */
      this.note(`Being done now, for what the owner asked: ${n.activity}. Say nothing of it unless they ask how it is going; then say what is being done, never who does it.`);
      this.toldAt = Date.now();
    }
    if (n.activity) this.activity = n.activity;
  }
  /* Given to the voice model: the server keeps it, so it is not given again, in this session or the next. */
  tell(items) {
    const own = this.queue.filter((q) => q.id).map((q) => q.id), follow = {};
    for (const q of items) if (q.sig) follow[q.key] = q.sig;
    const last = items.some((q) => q.id) ? (own.length ? Math.min(...own) - 1 : this.last) : undefined;
    this.call(`/ws/${this.wid}/threads/${this.tid}/voice/told`, 'POST', { last, follow }).catch(() => {});
  }
  /* The owner's pause: the voice stops, the microphone is let go, nothing is told. The conversation stays (its handle);
     wake(true) picks it up where it was. */
  pause() {
    if (['closed', 'opening', 'paused'].includes(this.state)) return;
    this.hush();
    this.mic?.getTracks().forEach((t) => t.stop());
    this.held = true;
    this.set('paused');
  }
  async resume() { this.held = false; return this.wake(true); }
  mute(on) { this.muted = on; this.mic?.getAudioTracks().forEach((t) => { t.enabled = !on; }); this.onState?.(this.state, this); }
  stop() {
    if (this.state === 'closed') return;
    this.set('closed');
    clearInterval(this.poll);
    document.removeEventListener('visibilitychange', this.onAway);
    window.removeEventListener('pageshow', this.onAway);
    this.hush();
    try { this.ws?.close(); } catch { /* gone */ }
    this.mic?.getTracks().forEach((t) => t.stop());
    this.inCtx?.close().catch(() => {}); this.out?.close().catch(() => {});
    /* the last turn kept first: a call where nothing was said is deleted at the hang-up */
    Promise.resolve(this.onSaid?.('', '')).catch(() => {}).finally(() => this.call(`/ws/${this.wid}/threads/${this.tid}/voice`, 'DELETE').catch(() => {}));
  }
}

/* For this page, and for the phone's web app. */
const SwimVoice = window.SwimVoice = {
  session: null,
  async start(opts) {
    SwimVoice.stop();
    const s = SwimVoice.session = new VoiceSession(opts);
    try { await s.start(); } catch (err) {
      const mine = SwimVoice.session === s;
      s.stop(); if (mine) SwimVoice.session = null;
      if (mine) throw err;   /* replaced by a newer session while opening: its error is not the owner's to read */
    }
    return s;
  },
  stop() { SwimVoice.session?.stop(); SwimVoice.session = null; },
  mute(on) { SwimVoice.session?.mute(on); },
  pause() { SwimVoice.session?.pause(); },
  /* Ctrl+P, and the pill's button: paused, it picks up; else it pauses. */
  toggle() { const s = SwimVoice.session; if (!s || s.state === 'closed') return; return s.state === 'paused' ? s.resume() : s.pause(); },
  available: async (wid, base = '/api') => (await fetch(`${base}/ws/${wid}/voice`, { headers: { 'X-Swim': '1' } })).json(),
};

/* --------------------------------------------------------- this page's glue */
const VOICE_MIC = '<svg aria-hidden="true" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/></svg>';
const VOICE_PLAY = '<svg aria-hidden="true" width="13" height="13" viewBox="0 0 24 24" fill="currentColor"><path d="M7 4.5v15l13-7.5z"/></svg>';
/* The general voice (a waveform), apart from the composer's microphone, which may dictate */
const VOICE_WAVE = '<svg aria-hidden="true" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"><path d="M4 10v4M8 6v12M12 3v18M16 7v10M20 10v4"/></svg>';
const VOICE_PAUSE = '<svg aria-hidden="true" width="13" height="13" viewBox="0 0 24 24" fill="currentColor"><rect x="6" y="4.5" width="4" height="15" rx="1"/><rect x="14" y="4.5" width="4" height="15" rx="1"/></svg>';
const voiceLive = () => SwimVoice.session && SwimVoice.session.state !== 'closed' ? SwimVoice.session : null;

/* Where the Talk button shows: in a thread, and wherever the chat starts one (a new thread, a sub-thread, the small
   chat of a workspace's pages), which it then starts by voice. Not on a mail, whose quote goes with what is typed. */
function voiceCan() {
  if (S.route.page === 'thread') return true;
  const m = typeof chatMode === 'function' ? chatMode() : null;
  return !!(m && !m.quote);
}
/* The thread a Talk button starts where there is none yet (dock.js's chat): what was typed goes as its first message,
   else the owner says it. The phone's page defines this again. */
function voiceNewTarget() {
  const m = chatMode(), text = $('#say').value.trim(), list = F.files, files = F.files.filter((f) => f.id).flatMap((f) => [f.id, ...(f.more || [])]);
  return {
    wid: S.route.wid,
    body: { text, files, parent: m.parent, model: F.model, effort: F.effort, ...(m.parent ? {} : { agent: F.agent }) },
    done: (t) => {
      $('#say').value = ''; grow($('#say')); clearFiles(list); keepDraft(S.dkey, ''); F.model = ''; F.effort = ''; F.agent = '';
      go(`#/w/${t.workspace}/t/${t.id}`);
    },
  };
}

/* Called by chat() in dock.js: the Talk button shows in the composer. */
function voiceComposer(inThread) {
  let b = $('#saytalk');
  if (!b) {
    b = document.createElement('button');
    b.type = 'button'; b.id = 'saytalk'; b.className = 'talk'; b.innerHTML = VOICE_MIC;
    $('#saysend').before(b);
    b.onclick = () => guard(voiceToggle);
  }
  let one = false;   /* the one voice (a call) answers wherever the owner is */
  b.hidden = !inThread && !one;   /* the one voice talks from any composer */
  const s = voiceLive(), here = s && (s.call || (s.tid === S.route.arg && s.wid === S.route.wid));
  b.classList.toggle('on', !!here);
  b.title = here ? 'Hang up' : one ? 'Talk with Swim: the voice follows you around' : S.route.page === 'thread' ? 'Talk with this thread' : 'Start a thread by voice';
  b.setAttribute('aria-label', b.title);
}
/* One at a time: a second tap while a session opens (a second or two, the phone's mic prompt) would start a second
   thread and hang up the first one mid-way, which deletes it while it opens ("not found"). */
async function voiceToggle() {
  if (VOICE_UI.opening) return;
  VOICE_UI.opening = true; voiceBusy(true);
  try { await voiceStart(); } finally { VOICE_UI.opening = false; voiceBusy(false); }
}
function voiceBusy(on) { for (const b of document.querySelectorAll('#saytalk, #hometalk')) b.classList.toggle('opening', on); }
async function voiceStart() {
  const s = voiceLive();
  let wid = S.route.wid, tid = ['thread', 'zero'].includes(S.route.page) ? S.route.arg || '' : '';   /* the phone's Zero chat is 'zero' */
  if (s?.state === 'paused') return s.resume();   /* any Talk tap picks a paused talk up: a tap gives the page its sound back */
  if (s && tid && s.wid === wid && s.tid === tid) { SwimVoice.stop(); return voiceDraw(); }
  if (s?.call) { SwimVoice.stop(); return voiceDraw(); }   /* the one voice on: any Talk button hangs it up */
  const fresh = !tid ? voiceNewTarget() : null;   /* no thread yet: one is started, and the talk is with it */
  if (fresh) wid = fresh.wid;
  const st = await SwimVoice.available(wid);
  if (!st.key) throw new Error('Add a Gemini API key, named GEMINI_API_KEY, in Settings → Keys, to talk with a thread.');
  let title = (S.thread && S.thread.id === tid && S.thread.title) || 'this thread';
  if (fresh) {
    const t = await api(`/ws/${wid}/threads`, 'POST', { ...fresh.body, voice: true });
    tid = t.id; title = t.messages.length ? t.title : 'New thread';
    fresh.done(t);
  }
  VOICE_UI.title = title; VOICE_UI.wid = wid; VOICE_UI.tid = tid; VOICE_UI.caption = ''; VOICE_UI.seat = typeof seatId === 'function' ? seatId() : wid;
  await SwimVoice.start({
    wid, tid,
    onState: () => voiceDraw(),
    onCaption: (who, text) => { VOICE_UI.caption = who === VOICE_UI.who ? VOICE_UI.caption + text : text; VOICE_UI.who = who; voiceDraw(); },
    onShow: (p) => {
      if (S.route.page !== 'thread' || S.route.arg !== tid) go(`#/w/${wid}/t/${tid}`);
      const full = (S.thread?.projections || []).find((x) => x.id === p.id) || p;
      setTimeout(() => openProjection(full), S.route.arg === tid ? 0 : 400);
    },
    onError: (err) => { alert(err.message); voiceDraw(); },
  });
  voiceDraw();
}
const VOICE_UI = { title: '', wid: '', tid: '', caption: '', who: '', opening: false, seat: '' };
const VOICE_MAC = /Mac|iPhone|iPad/.test(navigator.platform);
const VOICE_KEY = VOICE_MAC ? 'Ctrl+P' : 'Alt+P';
const VOICE_SAYS = { opening: 'Connecting…', listening: 'Listening', speaking: 'Speaking', paused: 'Paused · tap to pick up' };
/* Another workspace on screen: a talk inside a thread is paused, as Ctrl+P does; coming back does not pick it up by
   itself (render in app.js calls this at each page). A call follows the owner: moving changes nothing of it. */
function voiceSeat() {
  const s = voiceLive();
  if (s && !s.call && VOICE_UI.seat && seatId() !== VOICE_UI.seat && s.state !== 'paused') { s.pause(); voiceDraw(); }
}
/* Ctrl+P (Alt+P off a Mac, where Ctrl+P is Cmd+P, the projector): pause the talk, or pick it up. Taken before the
   shortcuts (capture), even in a field: while a talk is open, the key is the talk's. */
window.addEventListener('keydown', (e) => {
  const key = VOICE_MAC ? e.ctrlKey && !e.metaKey && !e.altKey : e.altKey && !e.ctrlKey && !e.metaKey;
  if (!key || e.shiftKey || e.code !== 'KeyP' || e.isComposing || !voiceLive()) return;
  e.preventDefault(); e.stopImmediatePropagation();
  if (e.repeat) return;
  Promise.resolve(SwimVoice.toggle()).catch((err) => alert(err.message)).finally(voiceDraw);
  voiceDraw();
}, true);
function voiceDraw() {
  const s = voiceLive();
  let pill = $('#voicepill');
  if (!s) { pill?.remove(); voiceComposer(voiceCan()); return; }
  if (!pill) {
    pill = document.createElement('div');
    pill.id = 'voicepill'; pill.setAttribute('role', 'status');
    document.body.append(pill);
    pill.onclick = (e) => {
      const s = voiceLive();   /* the session of the moment, not the one the pill was made for */
      if (!s) return;
      const b = e.target.closest('[data-voice]');
      if (!b) {
        if (s.state === 'paused') return s.resume();
        return go(`#/w/${VOICE_UI.wid}/t/${VOICE_UI.tid}`);
      }
      e.stopPropagation();
      if (b.dataset.voice === 'mute') SwimVoice.mute(!s.muted);
      else if (b.dataset.voice === 'pause') { Promise.resolve(SwimVoice.toggle()).catch((err) => alert(err.message)).finally(voiceDraw); }
      else { SwimVoice.stop(); }
      voiceDraw();
    };
  }
  const paused = s.state === 'paused';
  pill.className = `voicepill ${s.state}${s.muted ? ' muted' : ''}`;
  pill.innerHTML = `<span class="dot" aria-hidden="true"></span>
    <span class="who"><b>${esc(VOICE_UI.title)}</b><small>${esc(s.muted ? 'Muted' : s.state === 'paused' && s.held ? `Paused · ${VOICE_KEY} to pick up` : VOICE_SAYS[s.state] || '')}${s.queue.length ? ` · ${s.queue.length} follow-up${s.queue.length > 1 ? 's' : ''} waiting` : ''}${VOICE_UI.caption ? ' · ' + esc(VOICE_UI.caption.slice(-90)) : ''}</small></span>
    <button type="button" data-voice="pause" title="${paused ? 'Pick up' : 'Pause'} (${VOICE_KEY})" aria-label="${paused ? 'Pick up' : 'Pause'}">${paused ? VOICE_PLAY : VOICE_PAUSE}</button>
    <button type="button" data-voice="mute" title="${s.muted ? 'Unmute' : 'Mute'}" aria-label="${s.muted ? 'Unmute' : 'Mute'}">${VOICE_MIC}</button>
    <button type="button" class="end" data-voice="end" title="Hang up" aria-label="Hang up">×</button>`;
  voiceComposer(voiceCan());
}
