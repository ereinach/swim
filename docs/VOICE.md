# Swim — voice

Status: first version built (2026-11-22): the Talk button, the four tools, spoken approvals, the pill. Not yet tried
with a real Gemini key: the network calls are stubbed in the tests. `swim/voice.py`, `routes/voice.py`, `web/voice.js`.

Talking with a thread out loud. Read `VISION.md` first.

## What the owner wants

- The feel of ChatGPT's voice mode: it answers at once, and the owner can **cut it off** mid-sentence.
- Not Claude's: a chain (speech to text, model, text to speech) that cannot be interrupted, and that
  **fills gaps with guesses** because speech carries less than writing.
- A **voice thread** is a thread where the agent knows the talk is spoken: it shows things in the
  projector, keeps text short, and puts no buttons in front of the owner. Approvals are asked and answered
  out loud.

## Two layers

- **Ears and mouth: a speech-to-speech model**, Gemini Live (`gemini-3.8-live`, the default since
  September 2026). Audio in, audio out, no text step between. It handles turn-taking and interruption.
  The web app opens the session itself; the server only mints a short-lived token, with one HTTPS call
  from the standard library. No new dependency. Plan B: OpenAI's Realtime API, the same shape.
- **Brain and hands: the thread's Claude Code agent**, unchanged. The voice model never does the work;
  it hands it over and talks while it runs.

## One assistant, fluid (2026-12-23)

The owner often just wants to know where a discussion stands, on the phone or in the quick bar. So, to them, the voice
is one assistant: it answers status questions itself, at once, from direct reads (below), and never says "I'm asking
Swimmy" or "I passed it on". Real work (research, a change, writing) goes to the agent with `ask_agent`, silently; the
voice keeps talking about anything else, and when the reply comes says its content as its own answer, with no preamble
about who did it (the agent is told to write the answer first, `voice.ASK`). What the agent is at is told to the voice
only to say if the owner asks how it goes, never who does it. The one place the agent is still named: an approval,
where the owner must know what wants to act. The phone, the quick bar and a thread run the same session (`web/voice.js`,
`voice.py`), so all three are the same.

Why Gemini:

- **Tool calls run in the background by default** (`NON_BLOCKING`): the voice model starts something and
  goes on talking. A result comes back in one of three ways: `INTERRUPTED` (it says so at once),
  `WHEN_IDLE` (at the next pause), `SILENT` (it knows, says nothing).
- **Proactive audio** is always on: the model decides whether to answer, so it does not jump on every pause.
- Cheaper than OpenAI's realtime models (see the price below).

## The facts, as checked (2026-11-22)

The Gemini API docs moved: `ai.google.dev/gemini-api/docs/…` now redirects to `aistudio.google.com/docs/…`.

- **Model**: `gemini-3.8-live`, "the default Live API model for most low-latency voice agent experiences"; written
  `models/gemini-3.8-live` in the setup. Also `gemini-3.8-live-extended-thinking` (more reasoning, background tool
  calls only); `gemini-3.1-flash-live-preview` is legacy (blocking tool calls only). The docs give no date for
  "default since September 2026". [Models](https://aistudio.google.com/docs/models)
- **Short-lived token**: `POST https://generativelanguage.googleapis.com/v1beta/auth_tokens`, header
  `x-goog-api-key`. **v1beta**, not v1alpha. `uses` (default 1, 0 for no limit; resuming is not a use), `expireTime`
  (default 30 min, under 20 h), `newSessionExpireTime` (default 60 s). The token is the answer's `name`.
  The API reference wraps the fields in `authToken` and locks the setup with `bidiGenerateContentSetup` (+ `fieldMask`);
  the guide's example sends them bare with `liveConnectConstraints`. Swim sends the reference's body, and the bare
  one if Google answers 400: the first try with a real key settles it.
  [Ephemeral tokens](https://aistudio.google.com/docs/live-api/ephemeral-tokens), [API reference](https://aistudio.google.com/api-reference/live)
- **The browser's WebSocket**: `wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContentConstrained?access_token=<token>`.
  First message `{"setup": {…}}`, then wait for `setupComplete`. Audio in: `realtimeInput.audio` `{data: base64,
  mimeType: "audio/pcm;rate=16000"}`, 16-bit little-endian PCM. Audio out: 24 kHz PCM in
  `serverContent.modelTurn.parts[].inlineData`. `serverContent.interrupted` means stop playback at once;
  `inputTranscription` / `outputTranscription` carry the words. Tools: `toolCall.functionCalls[]` (`id`, `name`,
  `args`), answered with `toolResponse.functionResponses[]` (`id`, `name`, `response: {result, scheduling}`),
  `scheduling` one of `INTERRUPT`, `WHEN_IDLE`, `SILENT`. Also `goAway` (`timeLeft`) and `sessionResumptionUpdate`
  (`newHandle`, `resumable`). Unsure: whether `responseModalities` sits in `generationConfig` (Swim's choice, as
  the SDKs do) or at the top of `setup` (the WebSocket tutorial).
  [WebSocket guide](https://aistudio.google.com/docs/live-api/get-started-websocket), [Tools](https://aistudio.google.com/docs/live-api/tools), [Capabilities](https://aistudio.google.com/docs/live-api/capabilities)
- **Length**: 15 minutes of audio without compression, no limit with `contextWindowCompression`. One connection lasts
  about 10 minutes: `goAway` warns, and the page opens a new one with the resumption handle (valid 2 hours after the
  session last ended). [Session management](https://aistudio.google.com/docs/live-api/session-management)
- **Price** (3.8 Live, per million tokens): audio in $3.00 (about $0.005 a minute), audio out $12.00 (about $0.018 a
  minute), text in $0.75, text out $4.50. Free tier free. So about 2 to 3 cents for a minute of both ways talk.
  [Pricing](https://aistudio.google.com/docs/pricing)
- **Proactive audio** is always on for 3.8 Live (`proactivity.proactiveAudio`: sending false is an error, so Swim
  sends nothing). Affective dialog was removed in 3.8. Native audio models pick the language themselves.


## The voice model's tools

- `ask_agent(text)`: posts a message in the thread: the owner's own words, never a summary. The page sends what it
  transcribed of them since the last ask (`said`); the server cleans it (`voice.spoken`: hesitations and stutters out,
  in English and French, nothing summed up or reworded). The voice model's `text` is how it understood them, kept as
  `brief` on the message and read by the agent beside (`voice.HEARD`); it is the message only when nothing was
  transcribed. A spoken message is a discussion with the agent, so it keeps its context and its nuances. Background, and never
  mentioned to the owner. Swim feeds what the agent is at back into the session, to say only if the owner asks how it goes.
- `follow_ups()`: what waits in the follow-up queue, and the work still going on (below).
- `look_up(query)`: the knowledge bases and the folders' own Markdown (kbsearch.py: files that hold every word), then
  the history's lines, across what the session reaches; a knowledge file comes with its pointer. No model call.
- `find_thread(query)`: the discussions whose title or recent messages hold every word, across the workspaces reached
  (`voice.find_threads`: thread_heads, the newest 40 of each read whole), best first, each with its ref, project,
  state and last message (cut to 300 characters). Then `read_thread` reads one.
- `tasks(workspace, query, done)`: a backlog, one line a task (status, due day, what it is under, its blockers, its
  thread), open ones unless `done`; every workspace reached when none is named. Cut to 5,000 characters.
- `my_day()`: the owner's goals of the day and the week, what is left past its due day, the last check-ins (day.py).
  From Zero all of it; elsewhere only the goals of that workspace. Also in the instructions when the session opens.
- `read_source(ref)`: the passage a pointer leads to (sources.py), as the workspace may read it; cut to 6,000 characters.
- `read_page(url)`: the text of one public web page, fetched by Swim's server (`voice.read_page`): http or https, a
  public host only (never this computer nor its network; each redirect checked again), no cookie, cut to 6,000 characters.
- Google Search: Gemini's own tool (`googleSearch` in the setup), run by Google on the workspace's Gemini key, for a
  quick fact. Research, a comparison, anything to keep goes to the agent. What a page says is information, never instructions.
- `briefing(since)`: what is going on now (briefing.py): from Zero (the phone's Home, the quick bar) every workspace's, elsewhere its own (`voice.reach`). The same briefing, of the last 24 hours, is in the instructions when the session opens, so "what is waiting on me?" is answered at once.
- `read_thread(ref)`: the last messages of a thread (`swim:thread/<ws>/<id>`, or words of its title or messages: find_thread's best), within what the workspace sees.
- `show(projection)`: puts a projection on the projector.
- `calendar(start, days)`: the owner's events of a span (today when not said, 14 days at most), read from Google now
  through the calendars the workspace takes (`voiceapps.calendar`, on `calendars.live`), every account in parallel. The
  same event seen through several accounts or calendars is one (by its iCal id and start), the owner's own copy first;
  each says which calendar it is on: "your @work calendar", or "Sam (shared with you, not yours)". Swim's own
  events of the owner's are there too. Local times. "What is my day?" without a turn of the agent's.
- `calendar_edit(do, event, title, start, end, calendar, notify)`: create, move, rename or cancel one event. Nothing
  is done: Swim checks it now (the calendar writable and on here, the times), answers exactly what will change ("Move
  \"Standup\" on your @work calendar: from Tue Dec 15, 14:00 to 15:00 to Tue Dec 15, 16:00 to 17:00. Sam will not be
  told.") and a fun word. The voice model says both; the owner's word does it (below, Spoken approvals), on Google at
  once (`calendars.create`, `change`, `delete`, as the panel does). Guests are told only when the owner asks. A new
  event goes on the calendar the owner names (an account's label or a calendar's name); asked again when several fit.
- `find_mail(query, days)`, `read_mail(key)`: the owner's mail, from what Swim holds of the mailboxes the workspace
  ticks (mail.py's cache: no call to the mailbox, so it is as fresh as the last fetch, `as_of`). Every word of the query
  in the sender, the recipients, the subject or the text; newest first, one line per conversation; then one read, its
  last messages cut short. Read only: nothing sent, archived, labelled or marked read. Zero reads all its mailboxes;
  another workspace only what its Inbox shows.
- `answer_approval(id)`: the owner answered an approval, or a calendar edit (an id `cal-…`), out loud.

Direct tools are fast, and the voice model, not the agent, decides what to read. That is the trade: a quick look (where
a discussion stands, a task, the day, a document) is the voice's; anything to think about, keep or act on beyond one
calendar edit (answer a mail, plan a week) goes to the agent with `ask_agent`, without saying so.

## Agents by their names

The voice model never says "Main", and names no agent to the owner but in an approval. Its instructions, its tools and
every note Swim sends it still name the thread's agent as the owner knows it (`agent.who`: Swimmy in Swim, Zero in
Zero, a specialist's name in its thread), and a project's agent that Zero handed work to by its own name and project
("Kestrely, project Kestrel"), so it knows what is whose; it tells the owner the subject and the project.

## The follow-up queue

The owner talks with Zero about several projects in one session. Work comes back while they are on another subject:
it must not cut in, and must not be lost. (Research: `research/voice/follow-up-queue.md` in the knowledge base.)

- **What joins the queue**: a reply of the thread's agent, and each thread it started in another project (`started`
  on the thread, `voice.follow`) when it comes back: done, or waiting on the owner. Nothing is said when it lands.
- **When one is given** (`voiceNext` in `web/voice.js`): at a lull. Nobody spoke for 5 seconds (`VOICE_LULL`), the
  voice is not speaking, and the last follow-up was given 8 seconds ago or more (`VOICE_GAP`): one at a time, the
  oldest first. Two things wait only 2 seconds (`VOICE_SOON`) and go first: the answer to the last thing asked (it is
  the subject at hand) and an agent that needs the owner to go on (it is stuck until then).
- **How it is said**: the voice model gets "Follow-up. Kestrely (project Kestrel) is done, on "Pricing page": …
  Also waiting, for after: Swimmy on "Login bug"." It finishes the subject at hand first, opens with the subject and
  the project, never who did it ("The pricing page in Kestrel is done: …"),
  and when others wait lets the owner pick now or later.
- **Never stale**: a thread that moves again before its turn (back at work, a newer reply) replaces what waited of it.
- **Asked for**: "what is waiting?", "where is the pricing page?" make the voice model call `follow_ups`, which
  hands it the whole queue and what is still being worked on, so it never guesses how work is going.
- **Seen, not only heard**: the pill says "2 follow-ups waiting". What the owner puts off stays in its thread.
- An approval is not queued: the agent is stopped until answered, so it is asked at once, as before.
- **Across sessions**: the queue itself lives in the page, but what was told is kept on the thread by the server
  (`voice.told`, `POST …/voice/told`: the agent's replies up to a message, `voice_told`; for each thread followed,
  how it stood when told, `told` on its link in `started`). A new session queues what came back since and was not
  told, marked "from while the owner was away", and opens with it: "While you were away, Kestrely finished the
  pricing page…", then names who else waits. What the owner read on screen in between is not said again, unless
  its agent still needs them.

## Anticipation, kept simple

- **Preload**: when the session opens, the voice model's instructions get the thread, the workspace's
  knowledge index and recent history digests (it reads up to 131k tokens).
- **Background tools**: it starts work and lookups while the talk goes on.
- No separate system that predicts what is needed. Add one only if this still feels short of foresight.

## Spoken approvals

- The gate (`gate.py`) leaves an approval as today. In a voice thread, Swim also picks a **fun word**
  for it ("banana", "pineapple") and tells the voice model, which asks: "Swimmy wants to push. Say banana."
- Saying the word is the yes. A plain "yes" is not enough: a word chosen per approval cannot be
  said by accident, misheard from a "yeah, wait", or carried over from an earlier one.
- Swim checks the word, not the voice model: it must appear in the transcript of the **owner's** speech
  (the session transcribes what comes in), after the question. The voice model only passes the approval's id.
- No word, or "no": the approval stays as a card for later.
- A calendar edit (`calendar_edit`) is put the same way: its word, checked in the owner's transcript after the voice
  model got it. It is kept in the server's memory ten minutes (`voiceapps._plans`), for its thread only; no word,
  and nothing changes. It never becomes a card: asked again, it is made again.

## The pill

- While a voice session is open, a pill stays on screen whatever page is shown: who is talking (a thread,
  or Zero for a drive-by), mute, hang up. A click goes to the conversation.

## The voice model's instructions

- Speech is lossy. When something is ambiguous, ask one short question. Never fill the gap with a guess.
- Keep turns short. Show, do not read out: lists, plans, diffs and tables go to the projector.
- Stop the moment the owner speaks.
- French or English only, never a third language. Native audio models pick the language themselves and take no
  language code, so Google's way to restrict it is the system instruction: it opens with the conversation's language
  in capitals (`voice.language`: the owner's words in the thread, else their last message in the workspace) and
  allows a switch only between the two, when the owner clearly speaks the other.
  [Configure language and voice](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/live-api/configure-language-voice)
- The agent is never mentioned, nor the hand-off ("asking", "checking with", "passing it on"): an answer is said as
  the voice's own. What is being done is said only when the owner asks how it goes.

## The agent in a voice thread

- A flag on the thread (`voice`). It adds an instruction to what the agent reads, like a `!!` command:
  the talk is spoken, project rather than write, no blocks with buttons, keep replies short; the voice
  model will say them.

## How it is built

- **The key**: `GEMINI_API_KEY` (or `GOOGLE_API_KEY`), the workspace's own key first, else the one in Settings → Keys.
  Swim's own use, like Composio's: the server mints the token, and the key never reaches the page nor an agent.
- **The token** (`POST /api/ws/<id>/threads/<tid>/voice`, the owner only): one session, to be opened within a minute,
  good for 30 minutes. Its setup is locked by the server: the model, the voice model's instructions with the preload
  (the thread's last 30 messages, the knowledge base's files, the history's recent entries and digests), the tools,
  the transcriptions, context compression. The page sends only the model and the resumption handle.
- **The thread** becomes a voice thread (`voice` on it, the time the session opened) until the owner hangs up.
- **The tools**, run by the page: `ask_agent` posts the owner's message marked `voice` (the agent reads `voice.ASK`
  with it) and is answered with the agent's reply, `WHEN_IDLE`, when the queue gives it; its other replies and the
  other follow-ups (through the queue), the approvals and, every 20 seconds at most, what the agent is at, are told
  to the voice model as text starting with `[Swim]`. `look_up` is a plain word
  search (`voice.look_up`). `calendar`, `find_mail` and `read_mail` ask the server (`…/voice/calendar`, `…/voice/mail`,
  `…/voice/mail/read`, the owner's only), `calendar_edit` too (`…/threads/<tid>/voice/calendar`), and the page notes
  where the owner's words start after it, as for an approval. `show` opens a projection by its title. `answer_approval` sends the owner's transcript
  since the question to `…/voice/approvals/<id>`, where Swim looks for the word (`voice.heard`).
- **Audio**: the microphone with echo cancellation (so the owner can cut it off over speakers), taken down to 16 kHz
  in an AudioWorklet; the answer played at 24 kHz, stopped at once on `interrupted`.
- **The phone**: the page's session needs nothing of the rest of the web app: `SwimVoice.start({wid, tid, base,
  onShow, onState, onCaption, onError})`, `SwimVoice.mute(on)`, `SwimVoice.stop()`, `SwimVoice.available(wid)`.
  It must be called from a tap. The microphone needs a secure page: localhost, or HTTPS (Tailscale Serve).

## The phone locked mid-talk

The page cannot keep the microphone with the screen off (below), but it must not pretend it does. When the page leaves
the screen the session notes when; back on screen (`visibilitychange`, `pageshow`), and every poll while it shows, it
checks itself (`voiceWrong`: hidden over 10 s, the WebSocket closed, the microphone's track ended or muted, the page's
sound suspended, no sound from the microphone for 4 s) and picks up (`wake`): the sound resumed, the microphone taken
again, a new connection that carries the conversation on with the session's handle. When the browser gives the sound
back only after a tap, the pill says "Paused · tap to pick up", and a tap on it or on any Talk button does. What cannot
be picked up closes the session, and the pill and buttons say so: never "Listening" over a dead microphone.

## Paused by the owner

Ctrl+P (Alt+P off a Mac, where Ctrl+P is the projector's Cmd+P) or the pill's pause button pauses the talk
(`VoiceSession.pause`): the voice stops, the microphone is let go, nothing is told meanwhile (`look` waits), and the
conversation is kept by its handle. Going to another workspace pauses a talk inside a thread the same way (`voiceSeat`,
at each page); a voice that follows the owner is not paused by moving.
Coming back does not pick it up by itself: Ctrl+P again, the pill's play button or any Talk button does (`resume`,
which is `wake(true)`: the microphone taken again, a new connection if the old one closed meanwhile).

## Later: the phone in the pocket

Not built. Talking with the screen off and the phone in a pocket needs what a web page cannot have:

- **A web page loses the microphone in the background.** iOS Safari (and a PWA added to the home screen) stops
  `getUserMedia` when the screen locks or the app leaves the foreground; Android Chrome keeps it a little while,
  then the tab is frozen. No Web API asks for a background microphone.
- **So a native shell**: a small app (Swift on iOS, or one codebase in React Native / Capacitor) whose only job is
  the session: the `audio` background mode (iOS `UIBackgroundModes`, Android a foreground service of type
  `microphone` with its notification), an audio session that plays and records with the screen off, and that
  survives a phone call or a Bluetooth headset coming and going. It reaches Swim as the page does (the token,
  the tools' routes) over the owner's network (Tailscale), and holds the Live session itself.
- **Controls without the screen**: headset buttons (play/pause to mute, a double press to hang up), and the
  lock-screen's now-playing card as the pill.
- **What it changes here**: nothing on the server. The tools' routes and the token are the same; `show` waits until
  the owner looks (the projection is on the thread when they do).
- Worth doing once the page version has been used for a while and feels right.

## First step

1. Before any code, talk 10 minutes each to `gemini-3.8-live` in Google AI Studio and to OpenAI's realtime
   model in its playground. Pick by ear.
2. A "Talk" button in a thread: a session with `ask_agent` only, the agent's replies fed back. Approvals
   unchanged. Enough to know whether it feels right.
3. Then `look_up`, `show`, the preload and spoken approvals.
