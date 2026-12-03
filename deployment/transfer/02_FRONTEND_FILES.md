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
