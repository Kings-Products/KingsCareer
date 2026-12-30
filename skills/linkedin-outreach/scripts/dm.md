# DM to a 1st-degree connection, without opening their profile

## Procedure

1. Navigate to `https://www.linkedin.com/messaging/`.
2. Click the **New message** button (label matched by regex: `/New message|Escrever mensagem/`
   on the text or `aria-label`; a `?profileUrn=` parameter on `/messaging/compose/` is ignored).
3. In the recipients `input` (placeholder contains "names" / "nomes"), insert the **full name**
   with `insertText`, wait ~2 s, and click the `[role=option]` whose text contains
   `"<Name> • 1st"` (or `1º`). No option → the person isn't a connection; stop.
4. Alternatively, from the person's profile page, the **Message** button opens the composer
   with the recipient set — use it only when step 3 can't find the name (the visit is shown).
5. In `.msg-form__contenteditable`, insert the template **paragraph by paragraph**:
   `insertText` for a line, `insertParagraph` between lines (an empty line = two
   `insertParagraph`). Every line is its own paragraph, list items included: never
   `insertLineBreak` — the composer shows the break, but the sent message glues the lines
   together. When the editor isn't found by JS right after opening, click inside the
   message box once and use real keyboard `type` with `shift+Return` for line breaks.
   `execCommand` returns `false` and inserts nothing in a tab Chrome keeps frozen in the
   background — open the thread in a new tab and insert there.
6. Confirm the recipient pill, then click `button.msg-form__send-button`. The URL becomes
   `/messaging/thread/2-…`; the sent text appears at the end of `.msg-s-message-list`.
7. After sending, read the new message back and check every line is still on its own line
   before reporting it as sent.

## Replying in an existing thread (re-approach, follow-up)

- Open `https://www.linkedin.com/messaging/thread/new/?searchTerm=<name>`: the list shows only the
  matching threads and no thread is opened (`/messaging/` alone opens the newest one and marks it
  read). Match the list item by first + last name (normalize accents), click it, then insert as
  above. Read the last lines before writing: skip a thread whose last message closed the door
  ("continue with X") and hold a thread written in English for the EN text.
- One `javascript_tool` call per person, batched 4–5 per `browser_batch` (navigate + script);
  store the helper in `localStorage` and `eval` it after each navigate, delete it at the end.
- **InMail threads take one reply only:** after the candidate answered once, the composer is gone
  (`.msg-form__contenteditable` missing) — skip and report; a connection invite is the way back.
- An attachment (the CV): see "Attaching a file" below.

## Attaching a file

Never click the paperclip: it opens the system's file picker, which nothing here can control.

1. `find` the attach input ("Attach a file" / "Anexar arquivo") and `file_upload` the file to it.
2. **`find` doesn't see it**: the composer is inside the shadow root of `#interop-outlet`, out of its reach. Bridge it:

   ```js
   const i = document.createElement('input');
   i.type = 'file'; i.id = 'cv-bridge'; i.setAttribute('aria-label', 'CV bridge');
   i.style.cssText = 'position:fixed;top:0;left:0;z-index:99999'; document.body.append(i);
   ```

   `find` "CV bridge", `file_upload` the file to it, then hand it to the composer's own input:

   ```js
   const bridge = document.getElementById('cv-bridge');
   const root = document.querySelector('#interop-outlet').shadowRoot;
   const target = [...root.querySelectorAll('input[type=file]')].find(x => x.accept.includes('.pdf'));
   const data = new DataTransfer(); data.items.add(bridge.files[0]); target.files = data.files;
   target.dispatchEvent(new Event('change', {bubbles: true, composed: true}));
   bridge.remove();
   ```

   The editor and the send button are in the same shadow root: look for them from `root`, not `document`.
3. Take a screenshot: the file's name must show in the composer before sending. It isn't there → don't send.

## Reading before writing

- The **thread list** preview (name, time, last line) is enough to know who replied — no need
  to open the thread.
- Opening a thread marks it read. Open only the thread you're replying in, after the user saw
  the preview.

## Script (editor already open with the recipient set)

```js
const sl = ms => new Promise(r => setTimeout(r, ms));
const EDITOR = '.msg-form__contenteditable';
const shadow = document.querySelector('#interop-outlet')?.shadowRoot;  // the composer may live in here
const root = shadow?.querySelector(EDITOR) ? shadow : document;
const ed = root.querySelector(EDITOR);
const lines = [ /* rendered template, one entry per line, '' for a blank line */ ];
ed.focus();
lines.forEach((l, i) => { if (l) document.execCommand('insertText', false, l);
  if (i < lines.length - 1) document.execCommand('insertParagraph'); });
await sl(500);
root.querySelector('button.msg-form__send-button').click();
await sl(2500);
root.querySelector('.msg-s-message-list').innerText.slice(-300);
```

Keep each JS call short: a long loop over many people exceeds the tool timeout and, in a
background tab, timers are throttled — batch a few at a time.
