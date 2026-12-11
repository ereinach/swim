'use strict';
/* Shopping (swim/shop.py): the products a reply found to buy, kept on the message as `products`, each with its group.
   A group of one is a card; a group of several is a comparison, sorted by unit price, price, rating or delivery, the
   agent's pick and the best value marked, one chosen (a decision card: held with the reply's others, held.js, its slot
   `shop<n>`). What the agent wrote is shown as written; what Swim worked out (the unit price, the delivery day, the ASIN)
   is the server's. Open and Add to cart go to this workspace's browser, signed in with the owner's synced cookies
   (openBrowser in projector.js; on the phone, a new tab). Add to cart is Amazon's own add-to-cart address: the cart
   opens with the item in it, and the owner confirms there. Several picks on one Amazon go in one cart, together. */

const SHOP_SORT = {};   /* each comparison's sort, by `<thread>:<message>:<group>` */
const SHOP_BY = {
  unit: ['Unit price', (p) => (p.unit && p.unit.value != null ? p.unit.value : null), 1],
  price: ['Price', (p) => (p.price && p.price.amount != null ? p.price.amount : null), 1],
  rating: ['Rating', (p) => (p.rating && p.rating.stars != null ? p.rating.stars : null), -1],
  delivery: ['Delivery', (p) => p.by || null, 1],
};

/* the reply's products by group, in the order they first come: [{ title, items: [{ p, k }] }] */
function shopGroups(m) {
  const out = [];
  (m.products || []).forEach((p, k) => {
    let g = out.find((x) => x.title === (p.group || ''));
    if (!g) out.push(g = { title: p.group || '', items: [] });
    g.items.push({ p, k });
  });
  return out;
}
/* the decision slots of a reply's comparisons (held.js) */
const shopSlots = (m) => shopGroups(m).map((g, n) => (g.items.length > 1 ? `shop${n}` : '')).filter(Boolean);

function shopMoney(amount, cur, small) {
  const digits = small ? (amount < 1 ? 3 : 2) : 2;
  try { if (cur) return new Intl.NumberFormat(undefined, { style: 'currency', currency: cur, minimumFractionDigits: digits, maximumFractionDigits: digits }).format(amount); } catch { /* an unknown code */ }
  return `${amount.toFixed(digits)}${cur ? ' ' + cur : ''}`;
}
const shopPrice = (p) => (p.price && p.price.amount != null ? `${p.price.from ? 'from ' : ''}${shopMoney(p.price.amount, p.price.currency)}` : p.price_text || '');
const shopUnit = (p) => (p.unit && p.unit.value != null ? `${shopMoney(p.unit.value, p.price.currency, true)} / ${p.unit.per}` : '');
function shopAge(seen) {
  const d = Math.round((new Date(new Date().toDateString()) - new Date(seen + 'T00:00')) / 864e5);
  return d <= 0 ? 'today' : d === 1 ? 'yesterday' : `${d} days ago`;
}
/* Amazon's add-to-cart address for these products, all on the same Amazon */
const shopCart = (items) => `https://www.amazon.${items[0].amazon}/gp/aws/cart/add.html?${items.map((p, n) => `ASIN.${n + 1}=${encodeURIComponent(p.asin)}&Quantity.${n + 1}=1`).join('&')}`;
const shopStars = (r) => (r && r.stars != null ? `<span class="stars" title="${r.stars} out of 5">★ ${r.stars}${r.reviews != null ? ` <span class="mu">(${r.reviews.toLocaleString()})</span>` : ''}</span>` : '');

function shopItem(p, k, choose) {
  const old = p.seen && (Date.now() - new Date(p.seen + 'T00:00')) / 864e5 > 7;
  const seen = p.seen || p.seen_how ? `<div class="seen ${old ? 'old' : ''}">Price seen ${p.seen ? shopAge(p.seen) : ''}${p.seen_how ? `${p.seen ? ', ' : ''}${esc(p.seen_how)}` : ''}${old ? ': check it before buying' : ''}</div>` : '';
  const sub = [p.store, p.size_text].filter(Boolean).map(esc).join(' · ');
  return `<div class="shopitem ${p.pick ? 'pick' : ''}" data-shopitem="${k}">
    ${p.image ? `<img src="${esc(p.image)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : '<div class="noimg"></div>'}
    <div class="info">
      ${p.pick || p.best ? `<div class="tags">${p.pick ? '<span class="tag pick">Pick</span>' : ''}${p.best ? '<span class="tag best">Best value</span>' : ''}</div>` : ''}
      <div class="name">${esc(p.name)}</div>
      ${sub ? `<div class="mu">${sub}</div>` : ''}
      <div class="money"><b>${esc(shopPrice(p))}</b>${shopUnit(p) ? `<span class="unit">${esc(shopUnit(p))}</span>` : ''}</div>
      ${p.rating && p.rating.stars != null || p.delivery_text ? `<div class="facts">${shopStars(p.rating)}${p.delivery_text ? `<span>${esc(p.delivery_text)}</span>` : ''}</div>` : ''}
      ${p.why ? `<div class="why">${esc(p.why)}</div>` : ''}${seen}
      <div class="inline">${p.link ? `<button type="button" class="pill" data-shopgo="${esc(p.link)}">Open</button>` : ''}${p.asin ? `<button type="button" class="pill ${choose ? '' : 'yes'}" data-shopgo="${esc(shopCart([p]))}" title="Opens the cart on Amazon.${esc(p.amazon)} with it in; you confirm there">Add to cart</button>` : ''}${choose ? `<button type="button" class="pill yes" data-shopchoose="${k}">Choose</button>` : ''}</div>
    </div></div>`;
}

/* one group: a card, or a comparison */
function shopGroupCard(t, m, i, g, n) {
  const key = `${bkey(t, m)}:${n}`;
  if (g.items.length === 1) {
    const { p, k } = g.items[0];
    return `<div class="block card shop" data-block="${esc(bkey(t, m))}" role="group" aria-label="A product">${g.title ? `<div class="lab">${esc(g.title)}</div>` : ''}${shopItem(p, k, false)}</div>`;
  }
  const on = live(t, i), r = !on && reply(t, i);
  const chosen = r ? g.items.find(({ p }) => r.text.includes(`${CHOSE}${p.name}**`)) : null;
  const by = SHOP_SORT[key] || (g.items.some(({ p }) => p.unit && p.unit.value != null) ? 'unit' : ''), [, val, dir] = SHOP_BY[by] || [];
  const items = !val ? g.items : [...g.items].sort((a, b) => {
    const x = val(a.p), y = val(b.p);
    return x === y ? 0 : x == null ? 1 : y == null ? -1 : (x < y ? -1 : 1) * dir;
  });
  const sorts = Object.entries(SHOP_BY).filter(([, [, f]]) => g.items.some(({ p }) => f(p) != null));
  return `<div class="block card shop many ${on ? '' : 'asked'}" data-block="${esc(bkey(t, m))}" data-shopslot="shop${n}" data-shopkey="${esc(key)}" data-shopn="${n}" role="group" aria-label="Products compared">
    <div class="shophead"><div class="lab">${esc(g.title || 'Compare')} · ${g.items.length} products</div>
      ${sorts.length > 1 ? `<div class="sorts" role="group" aria-label="Sort by"><span class="mu">Sort by</span>${sorts.map(([s, [label]]) => `<button type="button" class="${s === by ? 'on' : ''}" data-shopsort="${s}">${label}</button>`).join('')}</div>` : ''}</div>
    ${items.map(({ p, k }) => shopItem(p, k, on)).join('')}
    ${on ? '' : `<div class="mu">${chosen ? `You chose ${esc(chosen.p.name)}.` : r ? 'You answered below.' : 'Not answered.'}</div>`}</div>`;
}

/* the picks of several groups on one Amazon, put in its cart together */
function shopAllPicks(m) {
  const picks = (m.products || []).filter((p) => p.pick && p.asin), doms = [...new Set(picks.map((p) => p.amazon))];
  if (picks.length < 2 || doms.length !== 1) return '';
  return `<div class="block card shop asked"><div class="inline"><span class="mu">${picks.length} picks: ${picks.map((p) => esc(p.name)).join(', ')}</span>
    <button type="button" class="pill yes" data-shopgo="${esc(shopCart(picks))}" title="Opens the cart on Amazon.${esc(doms[0])} with them in; you confirm there">Add the ${picks.length} picks to cart</button></div></div>`;
}

function shopCard(t, m, i) {
  return shopGroups(m).map((g, n) => (g.items.length > 1 ? decideCard(t, m, i, `shop${n}`, () => shopGroupCard(t, m, i, g, n)) : shopGroupCard(t, m, i, g, n))).join('') + shopAllPicks(m);
}

document.addEventListener('click', (e) => {
  const x = e.target.closest('[data-shopgo], [data-shopsort], [data-shopchoose]');
  if (!x || x.disabled) return;
  if (x.dataset.shopgo) {
    const url = x.dataset.shopgo;
    if (!/^https?:\/\//.test(url)) return;
    return typeof openBrowser === 'function' ? openBrowser(url) : window.open(url, '_blank', 'noopener');
  }
  const b = x.closest('[data-shopkey]'), t = S.thread;
  const m = b && t && t.messages.find((y) => bkey(t, y) === b.dataset.block);
  if (!m) return;
  const n = +b.dataset.shopn, g = shopGroups(m)[n], i = t.messages.indexOf(m);
  if (x.dataset.shopsort) {
    SHOP_SORT[b.dataset.shopkey] = x.dataset.shopsort;
    b.outerHTML = shopGroupCard(t, m, i, g, n);
    return;
  }
  const p = m.products[+x.dataset.shopchoose];
  if (p) guard(() => answer(`${CHOSE}${p.name}**${g.title ? ` (${g.title})` : ''}.`, x));
});
/* a picture the store does not give: an empty frame in its place */
document.addEventListener('error', (e) => {
  if (e.target.matches && e.target.matches('.shopitem img')) e.target.replaceWith(Object.assign(document.createElement('div'), { className: 'noimg' }));
}, true);
