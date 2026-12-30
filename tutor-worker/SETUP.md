# Activate the TeachReach office-hours tutor

The chat box is built into every module. It can answer published practice and office-hours questions directly from the site. For a question in a student's own words, it calls your existing Cloudflare Worker. The following steps replace that Worker's “Hello World!” response with the tutor. You can do everything in your browser.

## 1. Create the browser check

1. Sign in to your [Cloudflare dashboard](https://dash.cloudflare.com/). From the account dashboard, search for **Turnstile** and open it.
2. Select **Add widget**. Enter **TeachReach office hours** for the name.
3. Add the hostname **kauroy1994.github.io**. Choose **Managed** mode and create the widget.
4. Leave this tab open. It shows a **site key** and a **secret key**. You will copy each directly into Cloudflare in the next step.

## 2. Save the two Turnstile keys in the existing Worker

1. In another dashboard tab, open **Workers & Pages** and select **teachreach-office-hours**.
2. Open **Settings** and find **Variables and Secrets**. Add the two entries below to **Production**. Copy both values from the Turnstile tab.
3. Save the changes using the dashboard's **Deploy** or **Save** button. Keep your existing **OPENAI_API_KEY** secret. All three names are case-sensitive.

| Name | Type | Value |
| --- | --- | --- |
| `TURNSTILE_SITE_KEY` | Text | Site key |
| `TURNSTILE_SECRET_KEY` | Secret | Secret key |

## 3. Deploy the tutor from GitHub

1. On the same Worker, open **Settings → Builds → Connect**. If this Worker already has a repository, check that it matches the settings below.
2. Choose **GitHub** and authorize access to **kauroy1994/TeachReach**. Select that repository.
3. Use production branch **main** and the repository root for the root directory (usually prefilled as **/**). Leave **Build command** empty. Set **Deploy command** to `npx wrangler@4 deploy`.
4. Connect the repository and start the production build. If connecting does not start one, use the production build's **Run build** or **Retry build** control. Wait for the production deployment to finish. The repository configuration builds the public course index and creates the usage-limit bindings.
5. Open the [Worker status page](https://teachreach-office-hours.kauroy1994.workers.dev/). Look for **"configured":true**. **Hello World!** means the original code is still serving. **"configured":false** means a setting or binding is missing. This status checks for settings, while the student test below checks the connection to OpenAI.

## 4. Try the student experience

Open [CS 483/583, Module 1 office hours](https://kauroy1994.github.io/TeachReach/courses/ml-foundations/module-01/index.html#office).

- **Existing question.** Ask “What could an inbox filter predict about a new message?” Open reference [1] or expand **View source passage** to see the supporting material.
- **New wording.** Ask “In the inbox example, how would previously labeled emails help a machine learning model make a prediction?” A successful live answer has a numbered reference to published TeachReach material. Follow a link and check the explanation against that passage.
- **Outside the course.** Ask “Who won last night's Seattle Mariners game, and what was the final score?” The tutor should invite you to register a new question.
- **If the tutor says the service is unavailable.** Confirm that the Worker status is configured, check the last production deployment, and confirm that the OpenAI API project associated with your secret has billing and model access. A service error leaves the student's draft in the box. A repeated browser-verification failure can indicate that the widget hostname or one of its keys needs correction.

## What gets sent and how usage is limited

Prepared answers run in the browser. For live answers, Cloudflare verifies a Turnstile token and OpenAI receives the question, up to two recently answered questions from this chat, and excerpts from published TeachReach material. The tutor checks the answer against the cited passages before displaying it. Students choose **Send to instructor** separately to register a question.

The initial limit is 100 live questions across the site per UTC day. Each admitted question can use up to two OpenAI requests, one for the answer and one to check the evidence. OpenAI bills your API project for usage. A short-term limit of 30 submissions per minute per IP also applies. Prepared answers consume no OpenAI requests. To change the site-wide daily limit, add a Worker **Text** variable named `DAILY_QUESTIONS` with an integer from 1 through 10000.

[Cloudflare Turnstile setup](https://developers.cloudflare.com/turnstile/get-started/widget-management/dashboard/) · [Cloudflare Workers Builds](https://developers.cloudflare.com/workers/ci-cd/builds/) · [Worker secrets](https://developers.cloudflare.com/workers/configuration/secrets/)

## Narrated answers

All three courses share the Office Hours player. Selecting Play answer requests synthetic speech from Fish Audio through OpenRouter. The Worker requires the encrypted OPENROUTER_API_KEY and the private ROY_VOICE binding with its existing voice reference and transcript. Keep the source recording and credentials out of Git. The dedicated key has a $50 monthly spending cap.

For saved answers the Worker looks up the exact module and question in the public course index. The browser cannot supply narration text. The Worker reuses public MP3 segments for 30 days, keyed by the speech model, voice revision and text digest. Increment the cache prefix in voice.mjs when changing the model or voice. Generated live answers use single-use tickets valid for ten minutes. Live audio is never put in the shared cache. Reading text does not incur a speech charge. Replaying an answer reuses the audio in the open player.

After building the course index, run `node --test tutor-worker/*.test.mjs` with Node 24. Check a saved example and a newly worded question in each course. Confirm that Stop silences the player, Replay starts at the beginning and the portrait returns to rest. The reduced motion setting leaves the portrait still.


## Instructor inbox

Open the [private dashboard](https://teachreach-office-hours.kauroy1994.workers.dev/instructor) and enter the instructor email address. Use the emailed code in that same browser within ten minutes. The session lasts twelve hours or until sign-out. The default view includes questions needing review and approved open questions. Select **All questions** to see previously published and archived material.

- The student form accepts up to 500 characters. Identical submissions within ten minutes in a module share one entry. Cloudflare checks each submission and limits bursts. Sign-in codes are limited to one per minute and 15 per rolling day. If the mail quota is exhausted, new registrations remain visible on the dashboard while notifications wait for delivery.
- A registration creates a private record and an alert. The module displays a pending count. Check the wording and remove identifying details. **Approve question only** makes only the edited question visible. **Save private draft** keeps both fields private while in review.
- **Review for publication** previews the exact text. Check the approval box and select **Approve and publish**. This moves the edited question and its answer into Office Hours. Students can play both with the avatar. **Archive privately** withdraws the entry from the public feed and keeps the record available to the instructor. Older copies already viewed or downloaded may remain on a device.
- The separate inbox instance of TutorBudget stores the original question, edited text, answer, state and notification history. The private Google Apps Script checks the delivery queue every minute, emails the instructor and acknowledges successful delivery. Pending items remain queued if mail is unavailable. Check the script execution history if alerts remain queued. Keep the script project and its token private. Only a SHA-256 verifier belongs in the Worker.
- The previous Google Forms still notify their owner separately. Responses submitted directly there remain in Google Forms. The live module forms use the Worker.

Run `node --test tutor-worker/board.test.mjs` with Node 24 to check privacy boundaries and the review workflow against an in-memory SQLite database.

### AI drafting and approval

New registrations enqueue a private proposal. The Worker selects course sources and relevant approved answers, asks the existing tutor model to draft a response, verifies verbatim quotations and checks each claim against the evidence. Each attempt draws on the site's existing daily tutor budget. When evidence is insufficient, one additional attempt rechecks related module examples under the same evidence rules. Possible identifying information, inadequate evidence, quota limits and service interruptions are flagged for review. The alert includes a direct link to the private record and the draft if available. If drafting is still in progress after two and a half minutes, the next mail check sends the question with a link to its status.

Use **Regenerate draft** with optional instructions to request a revision. The current question and working answer are saved privately. Compare the proposal and its supporting passages before choosing **Use this draft**. Sharing just the question never shares the answer.

An authenticated preview creates a five-minute, one-use ticket tied to its exact text, instructor session and record revision. Publication requires a second, explicit approval request. A changed or archived record invalidates the preview. No background job has access to the instructor session or the ability to approve a reply. Published answers can be updated through the same review process.
