/* Facebook, for browsing only: the owner's sign-in on facebook.com, said to Swim and shared from Zero to the workspaces
   that tick it (sessions.js copies its cookies), so a workspace's browser and its agent open Facebook as the owner.
   Nothing is read: Messenger's personal chats are end-to-end encrypted, and reading them means reading the page as
   drawn, a reader of its own still to come (research/connectivity/messenger.md). With no `read`, sessions.js reads nothing. */
'use strict';

async function signedIn(ses) {
  return (await ses.cookies.get({ url: 'https://www.facebook.com', name: 'c_user' })).length > 0;
}

module.exports = { cookie: 'c_user', signedIn };
