## Find KOLs — Pending Verification paging + filters (2026-10-09)

Pending Verification could hold tens of thousands of rows after the bulk scrape import, and the panel loaded every one of them. It now loads 100 at a time with Previous/Next. A filter row under the status buttons narrows by name/email/institution search, source, therapeutic area and country; the dropdowns show a count for each value. "Select all" applies to the current page. The Find KOLs badge fetches only the count. Added Papua New Guinea to the country list.

| File | Change |
|---|---|
| `frontend/src/pages/KOLScrapePanel.js` | `PendingPanel`: `page`/`total`, `narrow` filters, debounced search, facets from `getPendingKOLFacets`, pager. Constants `PENDING_PAGE_SIZE` and `PENDING_SOURCE_LABELS`. |
| `frontend/src/pages/FindKOLsTab.js` | Pending badge calls `listPendingKOLs('pending', { limit: 1 })`. |
| `frontend/src/services/api.js` | `listPendingKOLs(status, params)` passes paging/filter params. New `getPendingKOLFacets(status)`. |
| `frontend/src/utils/countries.js` | Added 'Papua New Guinea'. |

## Assessment results — out of 50 with group caps (2026-10-13)

The results page uses `max_possible` and `category_totals` from `GET /assessments/{hcp_id}/parameter-scores`, so it shows "out of 50" and category totals with tier groups capped. Before, it added up every row's max score, which counted tiers twice. Older API responses without those fields fall back to the previous sums.

| File | Change |
|---|---|
| `frontend/src/pages/ResultsPage.js` | Score meter, "Max Possible", category headers and the PDF export use the capped totals. The default when there are no parameter rows is now 50 instead of 55. |

## Meeting recordings — long recordings stream instead of downloading whole (2026-10-14)

| File | Change |
|---|---|
| `frontend/src/services/api.js` | `getMeetingRecordingBlob` replaced by `getMeetingRecordingPlayUrl(meetingId, recordingId, { download })`. It gets a play link and returns the streaming URL. |
| `frontend/src/pages/advisoryBoards/MeetingDetail.js` | `RecordingRow`: Play sets the `<video src>` to the streaming URL (no blob). The Video button saves the file through a `download=true` link. If the player errors (for example, an expired link) it says so and Play loads a fresh link. |


## Client portal — Join meeting link (2026-10-14)

| File | Change |
|---|---|
| `frontend/src/services/api.js` | New `getClientLiveKitToken(token, meetingId)`. |
| `frontend/src/pages/PublicClientPortalPage.js` | "Join meeting" button in the dashboard's Next meeting card while the meeting is scheduled/live. A LiveKit meeting opens a full-screen in-app room (`LiveKitRoom`) with a Leave button. A Zoom meeting opens its `join_url` in a new tab. |

## Client meeting room — chat panel (2026-10-14)

| File | Change |
|---|---|
| `frontend/src/services/api.js` | New `getClientChat(token, meetingId, afterId)` and `sendClientChat(token, meetingId, body)`. |
| `frontend/src/pages/PublicClientPortalPage.js` | The client's meeting room uses the expert room's layout: Chat panel on the left (`ClientRoomPanel`, using `MeetingChatPanel`), video on the right. |

## Client meeting room — Polls / Surveys / Chat tabs (2026-10-14)

| File | Change |
|---|---|
| `frontend/src/services/api.js` | New `getClientPolls(token, meetingId)`. |
| `frontend/src/pages/PublicClientPortalPage.js` | `ClientRoomPanel` has the organizer's tabs: Polls (live tallies, refreshed every 10 s), Surveys (`SurveyResults` from the engagement payload) and Chat. The video bar shows Share screen because the token now allows it. |

## Client meeting room — Documents tab (2026-10-14)

| File | Change |
|---|---|
| `frontend/src/pages/PublicClientPortalPage.js` | New Documents tab in `ClientRoomPanel` (`RoomDocuments`). It lists this meeting's documents with phase `during` that are shared with the client. Open shows the preview PDF (Office files converted) in a new browser tab, so the client can present it with Share screen. |

## Client meeting room — Documents tab uses room endpoints (2026-10-14)

| File | Change |
|---|---|
| `frontend/src/services/api.js` | New `listClientRoomDocuments(token, meetingId)` and `previewClientRoomDocument(token, meetingId, documentId)`. |
| `frontend/src/pages/PublicClientPortalPage.js` | `RoomDocuments` uses these instead of filtering the client-shared list. |

## Meeting invites & access — copy join code (2026-10-14)

| File | Change |
|---|---|
| `frontend/src/pages/advisoryBoards/MeetingDetail.js` | `ParticipantsSection`: new key button next to Copy link that copies the participant's join code, with a tick when copied. The tooltip shows the code. `ParticipantSettings` (the expanded row) has a "Join code" field with its own Copy button. When there is no code yet, it says the code is created when the invite is sent. |

## Meetings — `?relay=1` forces the TURN relay, for testing external access (2026-10-28)

Goes with the TURN-on-443 server change (see `01_BACKEND_FILES.md`, same date). Adding `?relay=1` (or `&relay=1`) to any meeting room or join page URL connects with `iceTransportPolicy: 'relay'`. Media then only goes through TURN, the same path external clients / KOLs on corporate networks use, so it can be tested from the office. Without the flag nothing changes.

| File | Change |
|---|---|
| `frontend/src/pages/advisoryBoards/LiveKitRoom.js` | `room.connect` passes `rtcConfig: { iceTransportPolicy: 'relay' }` when the page URL has `relay=1`. |

## Meetings — every LiveKit participant uses the TURN relay by default (2026-10-29)

Clients and KOLs from other organisations could not join ("could not establish pc connection"): their firewalls drop our direct media ports. Tested with `?relay=1` and it worked, so relay is now the default for **everyone**: internal users, KOLs on the join page and clients in the portal. All media goes through `turns:turn.turasphere.com:443`. `?relay=0` on the page URL tries direct media instead, for debugging. Recordings are unaffected: egress uses its own template page, not this component.

Needs the server fix from `01_BACKEND_FILES.md` (2026-10-29): the backend must hand out `wss://livekit.turasphere.com`. The old `livekit.turaquant.turacoz.com` has no TURN, so with relay forced nobody could join.

| File | Change |
|---|---|
| `frontend/src/pages/advisoryBoards/LiveKitRoom.js` | `room.connect` always passes `rtcConfig: { iceTransportPolicy: 'relay' }` unless the page URL has `relay=0`. |

## Surveys — Net Promoter Score (NPS) question type (2026-10-30)

Goes with the backend change (see `01_BACKEND_FILES.md`, same date). **Deploy the backend first.**

"Net Promoter Score (NPS)" is in the Rating group of the question type picker. Picking it on an empty question fills in the standard wording, which the author can edit. Respondents see 0-10 on one row at every screen width, in one neutral colour so the buttons don't steer the answer. The "Not at all likely" / "Extremely likely" labels follow the survey's language (English, Spanish, French, German). Skip logic works as on other scale questions: one "Any answer" rule.

| File | Change |
|---|---|
| `frontend/src/components/NpsSummary.js` | **New.** Score, share of detractors / passives / promoters, and answers per score. Used by both results views. |
| `frontend/src/pages/SurveyEditPage.js` | NPS in `QUESTION_TYPE_GRID`, `NPS_DEFAULT_LABEL`, label pre-fill in `handleTypeChange`, preview in `QuestionPreview`, note in the Edit tab. |
| `frontend/src/pages/PublicSurveyPage.js` | New `NpsInput`. `npsLow` / `npsHigh` in `UI_STRINGS`. `QuestionRenderer` takes `t`. |
| `frontend/src/pages/SurveyResultsPage.js` | An NPS card above the responses for each answered NPS question. |
| `frontend/src/pages/advisoryBoards/EngagementDashboard.js` | `SurveyResults` shows `NpsSummary` for NPS questions instead of the option list (organizer dashboard and client portal). |

## Polling — images on answer options (2026-10-30)

Each option in the Create and Edit poll forms has an image button: upload, preview, remove. An option can be text, image, or both. An image-only option is saved with the label "Option A", "Option B" and so on, so results, the vote table and the CSV always have a name for it. Editing a poll used to drop any option images; it now keeps them. Images appear on the public poll, in the poll results and in the client portal's live polls. Each sits in a fixed-size box (public poll 140×90, narrower on phones; results 72×40; portal 60×34) and scales to fit it whole, never cropped, so options line up whatever size was uploaded. Frontend only: `polls.questions` already stored `{text, image}`, and upload uses the existing `POST /surveys/upload-image`. No backend or database change.

| File | Change |
|---|---|
| `frontend/src/pages/PollingPage.js` | New `OptionImageButton`. Options are `{text, image}` in form state. New `serializeOptions`, `optionHasContent`, `normalizeOption`. Results show a thumbnail per option. |
| `frontend/src/pages/PublicPollPage.js` | Option image in a fixed box with `object-fit: contain`. |
| `frontend/src/pages/PublicClientPortalPage.js` | `RoomPolls` shows a thumbnail per option. New `resolveImg`. |

## Polling — live presenting like Slido (2026-12-02)

Each poll on `/polling` has a **Present** button. It opens a panel with the join code and QR code, **Present** (the full-screen presenter screen), **Copy presenter link**, **Download .pptx** and the PowerPoint add-in manifest. Deploy the backend first, because the new pages call its new routes.

| File | Change |
|---|---|
| `frontend/src/pages/PollPresentPage.js` | **New.** `/present/:key` presenter screen, and `LivePollView`, which the add-in reuses. Refreshes every 1.5 s. Animated result bars with the leading option highlighted, and response cards for text questions. ←/→/Space switch the live question; H hides results; F full screen; Q enlarges the QR. Also Activate, Stop live, Lock/Open voting. `?q=N` activates question N on load (the deck's links use this). When no question is live, it shows a full-screen join screen. |
| `frontend/src/pages/PollJoinPage.js` | **New.** `/join` (enter the code) and `/join/:code` (the QR link, which joins straight away). Both redirect to `/poll/:token`. |
| `frontend/src/pages/OfficePollAddin.js` | **New.** `/office/poll`, the PowerPoint content add-in page. Loads office.js and restores `history.pushState/replaceState`, which office.js blanks. The user pastes the presenter link and picks a question (or "follow live"). The choice is saved in the .pptx through Office document settings. "Change poll" shows only in edit view. |
| `frontend/src/pages/PublicPollPage.js` | Live mode: checks `/public/poll/{token}/live` every 2.5 s. While a question is live, only that question is shown. Each answer submits just that question, and the questions this device has answered are kept in localStorage (`tq_poll_live_voted:{token}`). Shows "Answer sent, next question will appear automatically" and a "Voting is closed" state. A poll that was closed or a draft when opened now reloads by itself once the presenter opens it. Percentages use per-question `respondents`. |
| `frontend/src/pages/PollingPage.js` | New `PresentPanel` and a **Present** button on each poll row. Results percentages use per-question `respondents`. |
| `frontend/src/services/api.js` | `downloadPollPptx`, `resolvePollJoinCode`, `getPublicPollLive`, `getPresentState`, `controlPresent`, `pollQrUrl`, `officeAddinManifestUrl`. |
| `frontend/src/App.js` | Public routes `/join`, `/join/:code`, `/present/:key`, `/office/poll`. |

## Live Polls — separate Slido-style screens (2026-12-02, same day, follow-up)

The inline Present panel on `/polling` was hard to follow, so it is replaced by its own screens. A new **Live Polls** entry in the sidebar (same `polling` entitlement) opens them. The presenter screen, PowerPoint slides and add-in now use the brand green instead of indigo.

| File | Change |
|---|---|
| `frontend/src/pages/LivePollsPage.js` | **New.** `/live-polls`: tabs with counts (All / Live & active / Drafts / Past), search by name or `#code`, and a table showing poll details, `#code`, status (Live · Qn / Open for votes / Draft / Closed, with time ago), votes, and Open / Present. 10 polls per page. |
| `frontend/src/pages/LivePollWorkspace.js` | **New.** `/live-polls/:id`. Header with status, `#code`, PowerPoint download and Present. Left: question list with a play/stop button per question (play makes it live). Right: a 16:9 screen preview with live results, plus Make live / Stop live, Hide results and Lock voting. Below, under "Share & present": Audience joins (QR, code, copy buttons), PowerPoint slides (3 steps, download) and Live results inside a slide (add-in, 3 steps). |
| `frontend/src/pages/PollingPage.js` | `PresentPanel` removed. The **Present** button now goes to `/live-polls/:id`. |
| `frontend/src/pages/PollPresentPage.js` | `ChoiceResults` / `TextResults` are exported for the preview. Palette changed to brand green. |
| `frontend/src/pages/OfficePollAddin.js` | Accent colour changed to brand green. |
| `frontend/src/components/common/Sidebar.js` | "Live Polls" item. Link `key` is the path, because two items share the `polling` slug. |
| `frontend/src/components/common/Breadcrumbs.js` | `'live-polls': 'Live Polls'`. |
| `frontend/src/App.js` | Protected routes `/live-polls`, `/live-polls/:id`. |

## Live Polls workspace — layout fixes for long questions (2026-12-02, follow-up)

| File | Change |
|---|---|
| `frontend/src/pages/LivePollWorkspace.js` | The screen preview grows with its content instead of clipping at 16:9, so every option shows. Long question titles get a smaller font (`titleSize`). Every "Share & present" card ends in the same stack of full-width buttons (`.lp-card-actions`); the PowerPoint card gains "Open presenter screen". The join card's QR and code text are resized. |
| `frontend/src/pages/PollPresentPage.js` | Questions over 55 or 100 characters get a smaller title on the presenter screen. |

## PowerPoint add-in — sign in, pick a poll, auto-live in the slideshow (2026-12-03)

Makes the in-slide add-in work like Slido's. No backend or database change.

| File | Change |
|---|---|
| `frontend/src/pages/OfficePollAddin.js` | Setup is now: **sign in** with your TuraQuant email and password, **pick a poll** from your list (search by name or `#code`), pick a question, then **Insert on this slide**. "Or paste a presenter link" stays as a fallback, and there is a "Sign out" link. In the slideshow (read view) it passes `autoActivate`. |
| `frontend/src/pages/PollPresentPage.js` | `LivePollView` takes a new `autoActivate` prop. When the slide shows in the slideshow, that slide's question goes live by itself (phones switch to it and results fill in on the slide). It fires again if the slide is shown again. |
| `frontend/src/pages/LivePollWorkspace.js` | The "Live results inside a slide" card has new steps. A **Copy Mac install command** button gives a one-line Terminal command (curl the manifest into PowerPoint's `wef` folder). There is also a note on installing for the whole team once through the Microsoft 365 admin center (Integrated apps → Upload custom apps). |
| `frontend/src/services/api.js` | The 401 auto-logout no longer redirects pages under `/office/` to `/login`, because the add-in shows its own sign-in. |

## PowerPoint add-in — install once per device, sign in once (2026-12-03, follow-up)

Replaces the "Copy Mac install command" approach from the entry above.

| File | Change |
|---|---|
| `frontend/src/components/polls/AddinInstallButton.js` | **New.** Detects the device and offers the matching installer: "Install PowerPoint add-in (Mac)" gives the `.pkg`, "(Windows)" gives the setup file. A small link offers the other OS. On phones and tablets it says to use a Mac or PC. |
| `frontend/public/downloads/TuraQuant-PowerPoint-AddIn.pkg` | **New binary.** Mac installer for `https://turasphere.com`. Its postinstall writes the manifest into the signed-in user's `~/Library/Containers/com.microsoft.Powerpoint/Data/Documents/wef/` and removes old `turaquant-live-poll-manifest*.xml` copies. Rebuild with `deployment/office-addin/build_mac_installer.sh` (on a Mac) if the domain changes. It is **unsigned**: on first open, macOS needs System Settings → Privacy & Security → *Open Anyway*. |
| `frontend/src/pages/LivePollsPage.js` | The install button sits next to "Create poll", so it is installed once and isn't tied to any poll. |
| `frontend/src/pages/LivePollWorkspace.js` | The "Live results inside a slide" card uses the install button. The Mac Terminal command is removed. The admin-center note links the add-in file. |
| `frontend/src/pages/OfficePollAddin.js` | Sign-in uses the add-in's own login (`addinLogin` / `addinPolls`) and stays signed in on that device for a year. It shows "Signed in as …". |
| `frontend/src/services/api.js` | `macAddinInstallerUrl`, `windowsAddinInstallerUrl`, `addinLogin`, `addinPolls`, `getAddinToken`, `clearAddinToken` (localStorage `tq_addin_token`). The earlier `/office/` exception in the 401 handler is reverted (not needed). |

New tooling: `deployment/office-addin/build_mac_installer.sh`, which builds the `.pkg` above with `pkgbuild`/`productbuild`.

**Fix (2026-12-03):** `frontend/src/pages/OfficePollAddin.js`: office.js is now loaded only once per page (`loadOffice` keeps a single promise). React development mode runs effects twice, and the second copy crashed inside PowerPoint with "Cannot redefine property: context". The add-in showed a red "Uncaught runtime errors" screen in Windows PowerPoint.

## Dr Communications tab on Assessments (2026-12-03)

| File | Change |
|---|---|
| `frontend/src/pages/DrCommunicationsTab.js` | **New.** List of doctors with search, region filter, status chips with counts, checkboxes, and 20/50 per page. **Import** (.xlsx/.csv, shows what was read). **Add doctor** and edit or delete a doctor. **Email templates** (create, edit or delete an Email or Newsletter, with placeholder buttons). **Email all shown / Email selected** opens bulk compose: pick a template or write one, see how many will receive it and how many are skipped, preview, send. Clicking a doctor opens a side panel with details, a status dropdown, **Send email** (one-to-one), Mark unsubscribed, a "log a call / WhatsApp / note" form, and the full communication timeline (sent emails open in a sandboxed preview). |
| `frontend/src/pages/AssessmentsListPage.js` | New tab **Dr Communications** (`?tab=dr-comms`). The other tabs are unchanged. |
| `frontend/src/services/api.js` | `listDrContacts`, `createDrContact`, `updateDrContact`, `deleteDrContact`, `importDrContacts`, `listDrCommunications`, `logDrCommunication`, `deleteDrCommunication`, `listDrTemplates`, `createDrTemplate`, `updateDrTemplate`, `deleteDrTemplate`, `previewDrEmail`, `sendDrEmail`. |

**Follow-up (2026-12-03): open-ended email types.** `DrCommunicationsTab.js` has a new `TypeSelect` in the template editor and the compose window. It lists the ready-made types and the ones you've used, plus **"+ Add new type…"** to name a new one. Template list and timeline show the type. `api.js` has `listDrEmailTypes`.

**Follow-up (2026-12-03): resend failed emails.**
- `DrCommunicationsTab.js`: a red banner "N emails failed to send · Review & retry" opens `FailedModal`. It lists each failed email with the doctor, subject, reason and time, has checkboxes, and offers **Resend selected** and **Resend all failed**.
- The doctors table shows "N failed" under the email count.
- In a doctor's timeline, the latest undelivered email has a **Resend** button.
- `api.js` has `listDrFailedEmails` and `resendDrEmails`.

**Follow-up (2026-12-03): attachments and pictures inside the email.**
- `DrCommunicationsTab.js`:
  - New `AttachmentsField`: "Attach files", multiple at once, shows each file with its size and an × to remove, plus the total size. It appears in the template editor and the compose window.
  - New `InsertImageButton`: "Insert image" uploads a picture and puts `[[image:ID]]` at the cursor.
  - Choosing a template brings its attachments along. The preview lists the attachments and shows the pictures.
  - The template list shows the number of attachments, and the timeline shows the files sent with each email.
- `api.js`:
  - New `uploadDrAttachment` and `drFileUrl`.
  - `previewDrEmail` and `sendDrEmail` also send `api_base`, the absolute API address.

**Follow-up (2026-12-03): Email log.**
- `DrCommunicationsTab.js`: new **Email log** button in the toolbar opens `EmailLogModal`.
  - Filters All / Sent / Failed with counts, plus search by doctor, email or subject.
  - A table with when, doctor, subject (with attachment count), type and status. Failed rows show the error.
  - Each row has **view email** (full email, attachments and error) and **Resend** on failed rows.
  - Clicking a doctor's name opens their panel. 25 per page.
- `api.js`: new `listDrEmailLog` and `getDrCommunication`.

**Follow-up (2026-12-03): import template.**
- **New** `frontend/public/downloads/dr-communications-import-template.csv` has the columns Name, Speciality, Region, Email ID, Contact No., Status Call 1, Calling Status, WhatsApp Reply, Status, Email Status and Reply from Email, plus 2 example rows (example.com addresses).
- `DrCommunicationsTab.js`: the Import window has "Download the template (CSV)" with a short note: only Name is required, replace the example rows, and which status words are understood.

**Follow-up (2026-12-03): exports.**
- `DrCommunicationsTab.js`: new **Export** button opens `ExportModal`.
  - **Which doctors:** the current list (with the filter shown) or the selected doctors only.
  - **Columns:** checkboxes for each, plus Select all and Clear. The choice is remembered in localStorage `tq_dr_export_columns`.
  - **Format:** Excel or CSV.
- The Email log window has **Export Excel (N)** and **CSV** buttons, which download the rows shown (current filter and search).
- New helpers `saveBlob` and `blobError`.
- `api.js`: new `exportDrContacts` and `exportDrEmailLog`. Both send `tz_offset`.

**Follow-up (2026-12-03): name parts.**
- `DrCommunicationsTab.js`:
  - Add / Edit doctor has Title (Dr / Prof / Mr / Mrs / Ms suggestions, default Dr), First name *, Middle name and Last name.
  - The list still shows the full name in one column.
  - New placeholders `{{title}}` and `{{middle_name}}`.
  - The Export window has Title / First / Middle / Last name columns.
  - The Import note is updated.
- `public/downloads/dr-communications-import-template.csv` now has Title, First Name, Middle Name and Last Name columns instead of Name.

**Follow-up (2026-12-07): PowerPoint side panel (Slido-style) + Mac install fix.**
- **New** `src/pages/OfficePollTaskpane.js` at route `/office/taskpane` (`App.js`). It is the right-side panel in PowerPoint:
  - Sign in once.
  - **Create poll** tab: multiple choice or open text, options, allow multiple answers, and save to a new poll or add to an existing one. **Create and insert slide** adds it.
  - **My polls** tab: search your polls, expand one, then **Insert** a question, **Insert all**, add a **Follow-live slide**, or open the presenter screen.
  - Slides are inserted after the current slide with `PowerPoint.insertSlidesFromBase64` (PowerPointApi 1.2). Older Office shows a message instead.
- **New** `src/utils/officeLoader.js`: the single-load office.js loader, moved out of `OfficePollAddin.js` so both add-in pages share it.
- `services/api.js`: new `addinCreatePoll`, `addinSlide` and `macAddinInstallCommand`.
- `components/polls/AddinInstallButton.js`: on a Mac the main option is now **Copy Mac install command** (Terminal one-liner), because macOS Gatekeeper blocks the unsigned .pkg. The .pkg stays as a link ("right-click → Open"). Windows users get a "On a Mac?" expander.
- `LivePollWorkspace.js`: the add-in steps now say Home → TuraQuant Poll. The admin-center note links both manifest files.
- `public/downloads/TuraQuant-PowerPoint-AddIn.pkg` was rebuilt (v1.1). Its postinstall now runs the live `install-mac.sh`, so it installs both add-ins and never goes stale. `deployment/office-addin/build_mac_installer.sh` was updated to match.
- **Local testing only (does not change the live build):**
  - `package.json` has a new `npm run start:office` script that starts the dev server on **https://localhost:3000** with the cert from `~/.turaquant-dev-certs/` and `REACT_APP_API_URL=/api/v1`.
  - `src/setupProxy.js` now proxies `/api` to `http://localhost:8000`, so the HTTPS page can reach the local backend. Normal `npm start` is unaffected because it still calls `http://localhost:8000` directly.
- `OfficePollTaskpane.js` redesign (2026-12-07, from local testing):
  - **Create poll** is now a button at the top of the poll list, not a tab. The form has an optional poll name, and **Add question** fills in the open poll.
  - After **Create and insert slide**, the panel opens that poll's page.
  - The poll page shows its status (Live / Draft / Closed), join code, response count and **Start / Stop voting**. Each question has live result bars (or the latest text answers), refreshed every 3 s from `/public/present/{key}`, plus **Insert slide** and **Make live / Stop**. **Insert all**, **Follow-live slide** and **Presenter** are also there.
  - Inputs force `colorScheme: light`, so Mac dark mode no longer paints them black.
- **Local dev change:** plain `npm start` now does what `start:office` did: it serves **https://localhost:3000** and proxies `/api` to `:8000`. The old plain-http dev server is `npm run start:http`, and `start:office` is removed. The production build (`npm run build`) is unaffected.

**Follow-up (2026-12-07): Live Polls lists only live polls.** Polling and Live Polls stay separate menus, because Polling is also used in Advisory Boards.
- `LivePollsPage.js`:
  - It shows only polls with `is_live`.
  - New **Add existing poll** button opens a window listing your Polling polls that aren't in Live Polls yet. **Add** marks the poll live and opens it.
  - Each row has a new **✕** button (remove from Live Polls, with a confirm). It only clears `is_live`; the poll and its votes stay in Polling.
  - **Create poll** now goes to `/polling?live=1`.
- `PollingPage.js`: with `?live=1` the create form opens straight away, the new poll is created with `is_live: true`, and you go to its Live Polls page. Polling itself is otherwise unchanged.
- `OfficePollAddin.js`: the "Change poll" pill and the setup form force light colours (`color`, `colorScheme: light`). In Mac dark mode the pill text turned white and the pill looked empty.
- `OfficePollTaskpane.js`: after **Insert**, the panel moves PowerPoint to the new slide (`setSelectedSlides`, PowerPointApi 1.5, or `goToByIdAsync` on older Office). PowerPoint only starts an add-in when its slide is on screen, so before this the new slide stayed blank until you clicked it.
