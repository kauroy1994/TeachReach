# The 3D head in TeachReach office hours

TeachReach's office-hours pages load `assets/tutor/twin.js` (repository root). When the page is opened from this
computer (`http://localhost:8080`) and the twin server runs on `http://127.0.0.1:8000`, `twin.js` imports
`teachreach-twin.js` from the server. It replaces the professor portrait with the LAM head and exposes
`window.TeachReachTwin`:

| Member | Role |
|---|---|
| `speak(text, {emotion, onend})` | The head says the text (cloned voice + face motion; browser voice if the voice service is down) |
| `stop()` | Stop talking |
| `ask(module, question)` | Answer from the TeachReach passages with the twin's brain: `{text, emotion, handoff, references}` |
| `active`, `canAsk` | Feature flags for the TeachReach scripts |

TeachReach's own scripts use it: `assets/tutor/chat.js` speaks each tutor answer through the head and asks the twin's
brain before the hosted tutor; the Listen / Stop buttons in `courses/ml-foundations/module-01/assets/office.js` and
`courses/neurosymbolic-ai/assets/learning.js` go to the head. Without the twin server nothing changes.

The server side is `/embed/ws` in `server/app.py`. The page sends its course (`?course=<folder>`), which picks the head,
voice and persona from `config.yaml` (`embed: teachreach: courses:`). Only origins in `embed: allowed_origins` may
connect. `?twin=http://127.0.0.1:<port>` on the page uses a twin server on another local port; `?twin=off` turns the
twin off. On the public GitHub Pages site the twin is never loaded.

More: [docs/ARCHITECTURE.md](../../docs/ARCHITECTURE.md).
