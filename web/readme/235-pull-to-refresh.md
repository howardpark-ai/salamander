## Pull to refresh

On a touch screen, a drag down from the top of a list reads it again (`static/v3-pull.js`). It works on the **Board** view and on the sidebar's list
(the phone's drawer), in a browser and in the installed app alike: the shell's document never scrolls, so neither has a pull of its own there.

It follows the platform's way: a round indicator comes down at half the finger's distance, a release past 80 px of it refreshes, a release before that does
nothing. Only a drag that is downward from its first move, with every box under the finger at its top, is taken. A drag that starts lower, a sideways drag, a
tap and a drag that starts in a field stay the browser's.

- **Board**: the home and an item page (the fragment) are fetched again in place; a framed board page is reloaded. A page that holds something typed or picked
  and not sent, or has an item's sheet open, is left as it is, and the indicator shows a lock. A failed fetch leaves the page on screen.
- **Sidebar**: the session list, the open and unread counts, the marks and the version rows are read again. The drawer stays open.
