# Links

Every Swim thing has an address, and one lookup tells what it links to and what links to it. An agent finds a
thing with search, then follows its links one hop at a time: a task → the call it came up in → the person on that
call → their latest mail. The links are the ones Swim already writes (a task's `parent`, a payment's `invoice`, an
interaction's `cite`, an index page's lines), plus a `refs` list for the rest. No model reads anything to make them,
and nothing is written twice: what links *to* a thing is worked out from the files.

Code: `swim/links.py` (the grammar, the index, the lookup), `swim/routes/links.py`, `swim/web/links.js` (the pages'
"Linked to" and "Mentioned in"). Pointers to passages are read by `swim/sources.py`.

## Addresses

A Swim address is a URI (RFC 3986): a scheme, `swim:`, a path, and for a source a fragment naming a passage.

```
swim-uri    = "swim:" kind "/" path [ "#" part ]

swim:call/<thread id of Zero>[#part]          a recorded call (calls are kept in Zero)
swim:thread/<workspace>/<thread id>[#part]    a thread
swim:mail/<workspace>/<conversation key>[#part]   a mail conversation, its key %-encoded
swim:doc/<workspace>/<path>[#part]            a file of the knowledge base, or uploads/<id>
swim:person/<person id>                       someone in People (kept once, in Zero)
swim:interaction/<interaction id>             an entry of a person's timeline
swim:<record type>/<workspace>/<record id>    task, event, invoice, payment, filing, fact, habit, filter, …

part        = n [ "-" m ]     parts counted from 1: a call's turns, a thread's or a conversation's messages,
                              a document's paragraphs
```

A web page is named by its own URL. To point at a passage of a page, use a W3C text fragment
(`https://example.com/pricing#:~:text=per%20seat`), which the projector's browser follows.

Addresses written under Swim's old name still read, as the same address (swim/legacy.py).

### Why `#12-18` stays as it is

- RFC 3986 leaves the syntax of a fragment to the scheme. A Swim part counts turns, messages or paragraphs.
- RFC 5147 (`#line=10,20`) counts the lines of a `text/plain` file. Swim's unit is not a line, so writing it that
  way would point at the wrong place.
- W3C Media Fragments (`#t=60,90`) are times in a recording. A call could take one once a recorder gives times
  Swim can trust; nothing needs it now.
- W3C Web Annotation: a ref is an annotation whose target is the source with a `FragmentSelector` (`value: "12-18"`,
  `conformsTo`: this page). An export to it needs no change here.

## A link

A link is a subject, a type and a target: `(subject, rel, href)`, in the shape of RFC 8288's web links. A link no
field holds is kept on the subject, in `refs`, a list every record type and every person has:

```json
{"href": "swim:call/20261202-140311-9c1e#40-52", "rel": "source", "title": "Call with Jane Park", "at": "2026-12-09T22:10:00-05:00", "by": "Main"}
```

`title` is RFC 8288's own target attribute; `at` (when it was linked) and `by` (who linked it) are Swim's. The
records gate (and People, for a person) checks every ref: the address parses; a record, a person, a thread or a call
it names exists; in a workspace other than Zero, it points into that workspace, to a call, a person or the web; it
does not point to what holds it; and it does not repeat what a field says (that one is dropped). A ref `about` a
person goes into the record's `people` field where the type has one. A `PATCH` sends the whole list.

A ref never keeps what it points to from being removed. A ref that leads nowhere is listed to Noctambulist each night,
which fixes it or takes it out.

## Types of links

A fixed list. The first four are what an agent or the owner writes in `refs`; the others are read from fields.

| rel | means | read from | from the other end | IANA name, where one fits |
|---|---|---|---|---|
| `source` | where it came from | a task's `origin`, an invoice's or a payment's `source`, a filing's `receipt`, a thread's `origin` | `source-of` | `via` |
| `about` | who or what it concerns | `people` on records; each line of an index page (the passage is about the page's subject) | `subject-of` | `describes` (reversed) |
| `mentions` | named in its text | Swim addresses in a record's `note` and in a knowledge document | `mentioned-in` | |
| `related` | anything else | a person's `relations` | `related` | `related` |
| `with` | a source someone took part in | each interaction (its `cite`, else its thread) with each person in it; a person's mail conversations | `took-part` | |
| `part-of` | is under | a task's `parent`, an event's `series` | `has-part` | `up` |
| `worked-in` | the thread it is worked on in | a task's or an event's `thread` | `works-on` | |
| `waits-on` | is blocked by | a task's `blocked_by` | `unblocks` | |
| `settles` | pays | a payment's `invoice` or `filing` | `settled-by` | |
| `tracked-by` | the task that follows it | an invoice's, a filing's or an event's `task` | `tracks` | |

RFC 8288 wants a type that is not in IANA's registry to be a URI. Swim writes plain words, clearer to read for
agents and the owner, and this table is how an export would name them in IANA's terms.

Not RDF, JSON-LD or SPARQL: too heavy for what Swim needs. But a link is a triple, so an export to N-Triples or
JSON-LD stays a short function.

## The lookup

`GET /api/ws/<workspace>/links?of=<address>[&rel=<rel>][&dir=in|out][&limit=20]`, the owner's and the workspace's
agent's. One hop each way, newest first. Each line has an address, a title and a date: never what a source says.

```json
{"of": "swim:task/shop/t-66a1f0c2b3d4e5", "kind": "task", "title": "Send Jane the pricing grid", "at": "2026-12-02",
 "out": [
  {"rel": "source", "href": "swim:call/20261202-140311-9c1e#40-52", "title": "Call: Pricing with Jane Park", "at": "2026-12-09", "from": "refs"},
  {"rel": "about", "href": "swim:person/p-1a2b3c4d", "title": "Jane Park", "at": "2026-12-09", "from": "people"},
  {"rel": "part-of", "href": "swim:task/shop/t-6690aa11223344", "title": "First paying clients", "at": "2026-12-09", "from": "parent"}],
 "in": [
  {"rel": "tracked-by", "as": "tracks", "href": "swim:invoice/shop/i-66b2c3d4e5f601", "title": "Pricing grid", "at": "2026-12-08", "from": "task"}],
 "more": {"out": 0, "in": 0}}
```

`from` says which field the link was read from (`refs`, `parent`, `people`, `interaction`, `index`, `note`, `mail`…).
An `in` line gives the link as its subject wrote it (`rel`) and its name from this end (`as`). Asked about a whole
source, a line that points to a passage of it says which (`part`).

Then `?of=swim:person/p-1a2b3c4d` gives, under `in`, the call and her latest mail conversations (`with`) and what is
`about` her.

What a workspace sees: its own things, the calls sent to it, people, and the web. Zero sees every workspace's.
A thread of Zero that is a recorded call is named as the call (`swim:call/<id>`).

## The index

Links are read file by file (records, threads, the knowledge base's Markdown, and in Zero, People and their
interactions). What each file says is kept with the file's stat in the workspace's `runs/links.json` (out of git,
written without telling the pages), and read again only when the file changed or is gone. A lookup stats the
files and reads only the ones that changed. A workspace renamed drops every `runs/links.json`: it is made again.

Threads' messages are not read for addresses: a thread links through its fields and the records that name it.

## Who links what

- The gate, from the fields a record already has.
- Agents, when they make or change a record because of a source: a task born from a call carries the call's
  passage in `refs`, rel `source`. They are told so in their prompt, with the lookup.
- Noctambulist, each night: the day's new sources get refs on the records they gave rise to, and the refs that lead
  nowhere are fixed or taken out.

Mail, calls and threads are never changed: links about them live on the records, in People and in the index.
