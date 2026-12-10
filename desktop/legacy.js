/* Swim was called Swarmy (swim/legacy.py). The window keeps its sign-ins (each workspace's browser profile, the
   sessions read) in a folder named after the app: the one of the old name becomes the one of the new, once, before
   anything opens it. scripts/rename-to-swim.py leaves this file as it is. */
const fs = require('fs');
const path = require('path');

function move(app) {
  if (process.env.SWIM_DESKTOP_DATA || process.env.SWARMY_DESKTOP_DATA) return;
  const data = app.getPath('appData');
  const old = path.join(data, 'Swarmy'), now = path.join(data, app.getName());
  try {
    if (old !== now && fs.existsSync(old) && !fs.existsSync(now)) fs.renameSync(old, now);
  } catch (err) { console.error(`legacy: the old folder was not moved: ${err.message}`); }
}

module.exports = { move };
