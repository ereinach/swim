/* The dev proxy, from the window's side (swim/devproxy.py). A project's dev server runs where Swim runs. When that is
   another machine, `http://localhost:5173` on this one is nothing: the address goes through Swim instead,
   `<swim>/dev/5173/…`. Pure, tested in tests/desktop/devproxy.test.js. */
'use strict';

const HOSTS = new Set(['localhost', '127.0.0.1', '0.0.0.0', '[::1]']);

/* The address to load for `url` when Swim (`home`) is on another machine; `url` itself otherwise. */
function through(url, home) {
  let u, h;
  try { u = new URL(url); h = new URL(home); } catch { return url; }
  if (!HOSTS.has(u.hostname) || HOSTS.has(h.hostname)) return url;   /* not a local address, or Swim is here: as it is */
  const port = Number(u.port || (u.protocol === 'https:' ? 443 : 80));
  if (!u.port || port < 1024 || String(port) === (h.port || '')) return url;
  return `${h.origin}/dev/${port}${u.pathname}${u.search}${u.hash}`;
}

module.exports = { through };
