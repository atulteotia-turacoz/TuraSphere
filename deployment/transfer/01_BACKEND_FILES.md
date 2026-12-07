## Find KOLs — bulk scrape of 23 therapeutic areas × 51 countries into a temp table; paged Pending Verification; country matching fixes (2026-10-09)

Bulk run of the Find-KOLs scrape for 23 therapeutic areas × 51 countries (1,173 combos). It uses PubMed and ClinicalTrials.gov everywhere, plus Practo for India where the area maps to a Practo specialty. Google/SerpAPI was left out because it would burn the paid quota, and CTRI because every search needs a hand-typed captcha. Rows go to a new temp table `kol_scrape_import` with `kol_pending`'s columns, so on the server they reach Pending Verification with one `INSERT … SELECT` (see `04_DATABASE_QUERIES.sql`). Data file: `deployment/transfer/kol_scrape_import.sql` (30 MB, 46,824 KOLs).

**Bugs fixed in `research_kols.py`, which also affect normal scrapes:**
- Place matching was a substring check, so "Women's Hospital" counted as Oman, "Indiana" as India and "Perugia" as Peru. It now matches whole words.
- Countries are now searched under the spelling each registry uses:
  - PubMed: "USA" for United States, "Korea" for South Korea, "Czech Republic"/"Czechia", "Viet Nam".
  - ClinicalTrials.gov: "Korea, Republic of", "Czechia".
- China excludes Hong Kong, Taiwan and Macau affiliations.

**Pending list:** `GET /kol-directory/pending` now takes optional `skip`, `limit` (≤1000), `search`, `source`, `therapeutic_area` and `geographic_zone`. Without `limit` it still returns everything, as before. The new `GET /kol-directory/pending/facets` returns per-value counts for the filters. `POST /pending/approve-bulk` now returns only the first 100 rows instead of the whole queue (the panel reloads its own page anyway). No change to `kol_pending`'s schema.

| File | Change |
|---|---|
| `backend/scripts/bulk_kol_scrape.py` | **New.** Subcommands `scrape` (resumable, `--workers`, `--limit`, `--ta`, `--country`, and `--stall-minutes`, a watchdog that exits if no combo finishes for that long so a re-run can resume), `status`, `load-pending --user-id N`, and `dump [--owner-email]`. With `--owner-email` the dump also contains the INSERT into `kol_pending`, so the whole live import is one file. Creates `kol_scrape_import` and `kol_scrape_import_progress`. Not used by the running app; it does not need to be on the server. |
| `backend/app/services/research_kols.py` | Word-boundary `_mentions_place`. New `_COUNTRY_ALIASES`, `_CTGOV_COUNTRY`, `_COUNTRY_EXCLUDE`, `_country_names` and `_in_country`. PubMed searches and checks every spelling of the country; `_collect_authors` takes a matcher. CT.gov uses the registry's country name and `_in_country` for site, official and domestic checks. |
| `backend/app/api/endpoints/kol_scrape.py` | `_pending_scope` and `_pending_page` helpers. `list_pending` gets paging and filters. New `GET /pending/facets`. `approve_bulk` returns the first page. |

## Assessment parameters — Excel scoring, score groups, assessment out of 50 (2026-10-13)

Parameter scores now follow `parameters (1).xlsx`. Tiers of one criterion (1-5 / 5-10 / 10+ engagements, PageRank top 10% / 25%, …) are in a **score group** and count together up to the group total, so an HCP who matches several tiers cannot collect each of them. All 48 standard parameters together give a full scale of **50**.

Groups: `C2_SPEAKING` (4), `C3_ARTICLES` (3), `C5_PUBS_PER_YEAR` (3), `C6_NETWORK` (2), `C7_TRIALS` (2), `C8_GUIDELINES` (2), `C10_PRACTO` (1).

**Schema:** two new nullable columns on `assessment_parameters`: `score_group VARCHAR(50)` and `group_max_score FLOAT`. The backend adds them on start; `assessment_parameters.sql` adds them too.

**Data:** run `deployment/transfer/assessment_parameters.sql` (see `04_DATABASE_QUERIES.sql`).

**Existing assessments** keep their stored `final_score` until they are re-assessed or a parameter score is overridden. Both of those re-total with the caps.

| File | Change |
|---|---|
| `backend/app/services/parameter_groups.py` | **New.** `capped_totals` (applies group caps, returns total, max and per-category totals), `param_group_map`, `full_scale` (the "out of" figure: 50 for the standard set). |
| `backend/app/models/assessment_parameter.py` | Columns `score_group`, `group_max_score`. |
| `backend/app/api/endpoints/assessment_parameters.py` | `score_group` / `group_max_score` on every create/update/out schema and the user list/custom endpoints. |
| `backend/app/api/endpoints/assessment.py` | Assessment total and the manual-override re-total use `capped_totals`. `GET /{hcp_id}/parameter-scores` also returns `max_possible`, `category_totals`, and `score_group` / `group_max_score` on each row. |
| `backend/app/main.py` | Startup migration adds the two columns. Default seed list matches the Excel: max scores, groups, and the 2 new parameters `MEDICAL_REGISTRATION_NO`, `GOVERNMENT_ORGANISATION`. |

## Meeting recordings — egress writes to a folder deploys never replace (2026-10-14)

Recording meeting 19 failed with `open /out/tq-meeting-19-….mp4: no such file or directory`. The egress container mounted `./backend/uploads/meetings/livekit` at `/out`. That folder is inside `backend/`, which deploys replace. Docker ties a bind mount to the folder that existed when the container started, so after a deploy egress keeps writing into the deleted copy. Every recording then fails until egress is restarted. Egress now writes to the live `UPLOAD_DIR`, which deploys never touch. No code or schema change.

**On the server, once:**
```bash
mkdir -p /var/www/turaquant/uploads/meetings/livekit
# 1. root .env (next to docker-compose.yml):
#      EGRESS_OUT_DIR=/var/www/turaquant/uploads/meetings/livekit
# 2. docker-compose.yml, egress volumes, replace the /out line with:
#      - ${EGRESS_OUT_DIR:-./backend/uploads/meetings/livekit}:/out
# 3. /var/www/turaquant/backend/.env:
#      EGRESS_HOST_DIR=/var/www/turaquant/uploads/meetings/livekit
docker compose up -d egress            # recreates egress on the new folder
sudo systemctl restart turasphere.service
bash infra/egress-diag.sh              # section 2b: WRITABLE, host and container inodes match
```
Older recordings in `backend/uploads/meetings/livekit` still play, because the API checks that folder as well.

| File | Change |
|---|---|
| `docker-compose.yml` (git-ignored, edit the server copy by hand) | egress `/out` mount is `${EGRESS_OUT_DIR:-./backend/uploads/meetings/livekit}`. |
| `.env` (root) | `EGRESS_OUT_DIR=/var/www/turaquant/uploads/meetings/livekit`. |
| `backend/.env.production` | `EGRESS_HOST_DIR=/var/www/turaquant/uploads/meetings/livekit`. |
| `deployment/LIVEKIT_PRODUCTION.md` | §5.2 documents the egress output folder. |

## Meeting recordings — long recordings stream instead of downloading whole (2026-10-14)

Play on a long recording showed "Could not load the recording.". The browser downloaded the whole MP4 before it started playing, and the request gave up after 2 minutes. Play now gets a signed link for that one recording, which lasts 6 hours. The `<video>` element streams from it with Range requests, so playback starts at once and seeking works. No schema change.

| File | Change |
|---|---|
| `backend/app/api/endpoints/meeting_transcripts.py` | New `POST /meetings/{id}/recording/{rid}/play-link` (organizer only, checks the file exists, returns a token valid for 6 h). New `GET /meetings/{id}/recording/{rid}/play?t=…[&download=true]`, no header auth: the token must match this recording, and the user must still be active and still the organizer. `/stream` is unchanged; it shares the new `_recording_path_or_404` / `_recording_file_response` helpers. |
| `backend/app/core/security.py` | `get_current_user` rejects tokens that carry `typ` (play links, client-portal sessions). A link copied from a log can't be used to log in. |


## Client portal — Join meeting link (2026-10-14)

The client dashboard had no way to join the meeting. The client is not a meeting participant, so they had no join link, and a LiveKit meeting has no external URL. No schema change.

| File | Change |
|---|---|
| `backend/app/api/endpoints/client_portal.py` | `GET /public/client/{token}`: each meeting now also returns `joinable`, `video_provider` and `join_url` (only while scheduled/live). New `POST /public/client/{token}/meetings/{meeting_id}/livekit/token`: goes through the password gate, the meeting must belong to the client's board and be joinable. Identity `client-{id}`, role `client`. Mic/camera allowed; no screen share, room admin or recording. |

## Meeting room — KOLs show as "Guest" (2026-10-14)

KOLs who joined the LiveKit room through their join link showed up as "Guest" with a "G" avatar. The token took the name only from a linked platform user. KOLs are linked through `hcp_id` / `board_kol_id`, so they had no name. No schema change.

| File | Change |
|---|---|
| `backend/app/api/endpoints/meeting_livekit.py` | `POST /public/meeting/join/{token}/livekit/token` gets the display name from `_participant_identity` (the resolver chat and the roster use). It falls back to the email, then "Guest". |

## Client meeting room — name and chat panel (2026-10-14)

No schema change. Client chat rows have neither `user_id` nor `participant_id`; `sender_role` is `client`.

| File | Change |
|---|---|
| `backend/app/api/endpoints/client_portal.py` | Client LiveKit display name is now just the client's name (it was "Name (Client)", which made the avatar "A("). New `GET` / `POST /public/client/{token}/meetings/{meeting_id}/chat`: same chat thread as the room, password-gated, meeting must be on the client's board. New helper `_client_meeting_or_404`. |

## Client meeting room — screen share + polls (2026-10-14)

No schema change.

| File | Change |
|---|---|
| `backend/app/api/endpoints/client_portal.py` | Client LiveKit token now includes screen share (`can_present=True`), so the client can present slides. Still no room admin or recording. New `GET /public/client/{token}/meetings/{meeting_id}/polls`: the meeting's linked polls with questions, per-option tallies and total votes. Uses `_get_questions` / `_compute_tallies` from `polls.py`. |

## Document preview — PPT design mismatch (2026-10-14)

PowerPoint previews looked different from the deck. LibreOffice only had its own fonts, so Trebuchet MS and Aptos were drawn in Linux Libertine (a serif) and the text reflowed. Conversions now get the fonts in `PREVIEW_FONTS_DIR` (default `backend/fonts`), placed in the conversion profile's `user/fonts`. No schema change.

| File | Change |
|---|---|
| `backend/app/services/document_preview.py` | `_install_fonts()` symlinks every .ttf/.otf/.ttc from the fonts folder into each conversion's profile. The cache key now includes `_CONVERTER_VERSION` ("2") and the font list, so old previews re-render. |
| `backend/app/core/config.py` | New `PREVIEW_FONTS_DIR` (blank = `backend/fonts`). |
| `backend/fonts/README.md` | New. How to fill the folder on Mac and on Linux. |
| `.gitignore` | Font files in `backend/fonts/` are ignored (licensed). |

**Live server steps:**
1. `sudo apt install ttf-mscorefonts-installer fonts-crosextra-carlito fonts-crosextra-caladea && sudo fc-cache -f`
2. Copy `Aptos*.ttf` into `backend/fonts/`. They come with Office, or download them from Microsoft.
3. Restart the API.

## Client meeting room — During Meeting documents (2026-10-14)

The Documents tab in the client's room was empty because it required `client_visible`, and the During Meeting decks are usually shared only with KOLs. The room now lists every enabled `during` document of the meeting, whatever `client_visible` says. That flag still controls the dashboard's Documents tab. No schema change.

| File | Change |
|---|---|
| `backend/app/api/endpoints/client_portal.py` | New `GET /public/client/{token}/meetings/{meeting_id}/room-documents` and `GET …/room-documents/{document_id}/preview`. Password-gated, the meeting must be on the client's board, the document must be phase `during` and enabled. The preview converts Office files to PDF and falls back to the original file. |

## Meeting invites — join code in the participant list (2026-10-14)

No schema change.

| File | Change |
|---|---|
| `backend/app/api/endpoints/meetings.py` | The participant serializer (organizer-side list) now also returns `access_code`. |

## Document preview — LibreOffice version in the cache key (2026-10-15)

On live, previews still had shapes in the wrong place (the swirl lines on the speaker slides ran through the text). The same deck converts correctly with LibreOffice 26.8 locally. Older LibreOffice versions place freeform/rotated shapes wrongly. Previews now regenerate when LibreOffice is upgraded. No schema change.

| File | Change |
|---|---|
| `backend/app/services/document_preview.py` | New `_soffice_version()` (`soffice --version`, read once per process). It is part of the preview cache key. |

**Live server steps (Ubuntu):** upgrade LibreOffice from the official PPA, then restart the API:
`sudo add-apt-repository -y ppa:libreoffice/ppa && sudo apt update && sudo apt install -y libreoffice-impress libreoffice-writer libreoffice-calc`

## Transcription — "open() got an unexpected keyword argument 'metadata_errors'" (2026-10-15)

faster-whisper 1.0.x calls `av.open(..., metadata_errors="ignore")`, and PyAV 14 removed that argument, so every local transcription failed on a fresh server install. faster-whisper 1.1+ no longer passes it. No code or schema change.

| File | Change |
|---|---|
| `backend/requirements.txt` | `faster-whisper>=1.0.0` → `faster-whisper>=1.1.1`. |

**Live server steps:** `cd /home/turaquant/app/backend && source myenv/bin/activate && pip install -U "faster-whisper>=1.1.1"`, then restart the API.

## Meeting document upload froze the whole API (Cloudflare "invalid or incomplete response") (2026-10-23)

`POST /meetings/{id}/documents` was an `async def` but emails the board team synchronously over SMTP (`board_notify.notify_board` → one connection per recipient, 20s timeout each). Running on the event loop of the single uvicorn worker, that froze every request for every user (~90s on live, 05:32:37–05:34:05 UTC), and the browser surfaced Cloudflare's error. Made it a plain `def` so FastAPI runs it in a thread. No schema change.

| File | Change |
|---|---|
| `backend/app/api/endpoints/meeting_documents.py` | `upload_meeting_document`: `async def` → `def`; `await file.read()` → `file.file.read()`. |

**Live server steps:** copy the file, then `sudo systemctl restart turasphere`.

## Board notification emails sent in the background (2026-10-23)

`board_notify.notify_board` (document added/shared, meeting start/end, minutes, engagements, stage changes) now resolves recipients in the request and sends from a daemon thread with its own DB session, so a slow or unreachable SMTP server never holds up the request. Results still land in `email_logs`. Direct one-off sends (KOL invite, test email, board emails) stay synchronous so the UI can show their outcome. No schema change.

| File | Change |
|---|---|
| `backend/app/services/board_notify.py` | `notify_board` hands `send_email_bulk` to a background thread (`_send_in_background`); returns the number of recipients queued. |

**Live server steps:** copy the file, then `sudo systemctl restart turasphere`.

## Meetings — TURN relay on 443 so external clients / KOLs can join LiveKit meetings (2026-10-28)

Internal users joined fine. Clients and KOLs on other organisations' networks got "could not establish connection". Their firewalls allow only 443 out, so signalling worked but media on UDP 7892 / TCP 7891 never connected. LiveKit's built-in TURN is now on, and nginx shares public 443 between the websites and TURN by reading the TLS hostname (SNI). No backend code or schema change: LiveKit sends the TURN details to browsers itself.

**On the server:** follow `deployment/LIVEKIT_PRODUCTION.md` §12 in order (DNS `turn.turasphere.com` grey cloud, CloudPanel cert, preflight, firewall 3478/udp + 30000-30200/udp, LiveKit recreate, nginx switch, CloudPanel vhost sync, verify). **Every HTTPS vhost on the box moves from `listen 443 ssl` to `listen 127.0.0.1:10443 ssl proxy_protocol`.** Any site CloudPanel creates later must be edited the same way, or nginx fails to reload.

| File | Change |
|---|---|
| `infra/livekit.yaml` | New `turn:` block: `domain: turn.turasphere.com`, `tls_port: 5349`, `external_tls: true` (nginx terminates TLS), `udp_port: 3478`, relay range 30000-30200. |
| `docker-compose.yml` (git-ignored, edit the server copy by hand) | livekit ports: `127.0.0.1:5349:5349`, `3478:3478/udp`, `30000-30200:30000-30200/udp`. |
| `deployment/nginx/stream-443.conf` | **New.** Goes to `/etc/nginx/stream.d/turaquant-443.conf`, included from the top level of `nginx.conf`. Public 443: SNI `turn.` → TLS termination → LiveKit 5349; everything else → `127.0.0.1:10443` with PROXY protocol. |
| `deployment/nginx/turaquant.cloudpanel.conf` | `listen 443 ssl` / `[::]:443 ssl` replaced by `listen 127.0.0.1:10443 ssl proxy_protocol`, `set_real_ip_from 127.0.0.1`, `real_ip_header proxy_protocol`, `port_in_redirect off`. |
| `infra/turn-preflight.sh` | **New.** Read-only server check: nginx stream modules, every 443 listener, clashing real_ip/allow/deny, free ports, DNS, certificate. |
| `deployment/LIVEKIT_PRODUCTION.md` | New §12 (runbook + rollback). §9 troubleshooting rows and §11 open item updated. |

## Meetings — LiveKit / TURN hostnames moved to turasphere.com (2026-10-29)

The live app is `turasphere.com`, with LiveKit at `wss://livekit.turasphere.com` (server v1.13.9, TURN `turn.turasphere.com` on 443 + UDP 3478). The old `livekit.turaquant.turacoz.com` runs v1.10.1 **without TURN**, so a backend pointing there gives browsers no relay: external clients / KOLs, and any `?relay=1` test, fail with "could not establish pc connection". No code or schema change.

**On the server:** `LIVEKIT_URL=wss://livekit.turasphere.com` in the backend `.env`, then restart the backend. If Account → Meeting Platforms → LiveKit has a URL saved, it overrides `.env`: clear it or set the same URL.

| File | Change |
|---|---|
| `backend/.env`, `backend/.env.production` | `LIVEKIT_URL=wss://livekit.turasphere.com`. |
| `infra/livekit.yaml` | `turn.domain: turn.turasphere.com`. |
| `deployment/nginx/stream-443.conf` | SNI map and certificate paths use `turn.turasphere.com`. |
| `deployment/nginx/turaquant.cloudpanel.conf` | `server_name turasphere.com`; LiveKit vhost reference `livekit.turasphere.com`. |
| `docker-compose.yml` (git-ignored, edit the server copy by hand) | `livekit/livekit-server:v1.13.9`, matching the live server. |
| `infra/turn-preflight.sh`, `infra/livekit-diag.sh` | TURN host `turn.turasphere.com`; run-from path is now "the folder with docker-compose.yml" instead of the old turacoz path. |
| `deployment/LIVEKIT_PRODUCTION.md` | All app / LiveKit / TURN hostnames use `turasphere.com`. §12 finds the compose folder from the running LiveKit container instead of a hard-coded path. |

## Surveys — Net Promoter Score (NPS) question type (2026-10-30)

New `nps` question type: respondents pick 0-10, and the results show the score (% promoters 9-10 minus % detractors 0-6, from -100 to +100). Only completed responses count. The same calculation feeds the team's Survey Results page and the engagement dashboard (organizer and client portal).

**Schema:** `survey_questions.question_type` gains the ENUM value `nps`. The backend applies this itself on start. **Deploy the backend before the frontend:** until the column is widened, saving a survey with an NPS question fails. The SQL is in `04_DATABASE_QUERIES.sql` if you want to run it by hand.

| File | Change |
|---|---|
| `backend/app/services/survey_nps.py` | **New.** `nps_summary(answers)`: score, total, detractors, passives, promoters and the count per score. Blank or invalid answers are ignored. `score` is `null` when nobody has answered, because 0 is a real result. |
| `backend/app/models/survey.py` | `QuestionType.nps`. |
| `backend/app/main.py` | The startup `question_type` ENUM widening now includes `nps`. |
| `backend/app/api/endpoints/surveys.py` | `GET /surveys/{id}/results` returns a new `nps` list, one entry per NPS question. New `_nps_results` helper. |
| `backend/app/services/meeting_engagement_stats.py` | Engagement survey rows for an NPS question carry an `nps` block. |
| `backend/tests/test_survey_nps.py` | **New.** Band edges, score, 0 as an answer, no answers, invalid answers. |
| `deployment/transfer/fix_missing_columns.sql` | `question_type` ENUM includes `nps`. |

## Polling — live presenting like Slido: presenter screen, join code, PowerPoint (2026-12-02)

Polls can now be run live. The presenter activates one question at a time and every participant's phone switches to it. Results update on the presenter screen as votes arrive. The audience joins at `/join` with a 6-digit code or by scanning a QR code. Each poll can be downloaded as a `.pptx` (a join slide, then one slide per question with a "Show live results" button). A PowerPoint content add-in shows the live results inside a slide.

**Schema:** three new nullable columns on `polls`: `join_code VARCHAR(10)` (unique), `present_token VARCHAR(64)` (unique), `live_question INT`. The backend adds them on start. Existing polls get their code and key the first time the Polling page lists them. The SQL is in `04_DATABASE_QUERIES.sql` if you want to run it by hand.

**New dependency:** `segno==1.6.6` (pure-Python QR codes). Run `pip install -r requirements.txt` in the server venv before restarting.

**Behaviour change:** percentages in the vote results now use the number of people who answered that question, not the total number of votes. A live vote answers one question, so the old way gave wrong percentages. For a normal poll where everyone answered every question, the numbers are the same as before.

| File | Change |
|---|---|
| `backend/app/models/poll.py` | Columns `join_code`, `present_token`, `live_question`. |
| `backend/app/main.py` | Startup migration `[polls.live migration]` adds the three columns and their unique indexes. |
| `backend/app/api/endpoints/polls.py` | New helpers: `_respondent_counts`, `_text_answers`, `_ensure_live_keys`, `_public_base` (origin whitelist regex, falls back to `APP_PUBLIC_URL`), `_present_state`. Poll dicts include `join_code`, `present_token`, `live_question`; results and public payloads include `respondents`. The vote endpoint re-reads the poll after commit instead of adding the new vote to the tallies by hand. **New routes:** `GET /polls/{id}/pptx` (auth), `GET /public/join/{code}`, `GET /public/poll/{token}/qr.png`, `GET /public/poll/{token}/live`, `GET /public/present/{key}`, `POST /public/present/{key}/control` (`question` and/or `status`; activating a question also opens voting), `GET /public/office-addin/manifest.xml`. |
| `backend/app/services/poll_pptx.py` | **New.** `build_poll_pptx` (16:9 deck: join slide, then per question the join strip with QR, the options, and a "Show live results" hyperlink to `/present/{key}?q=N`, plus speaker notes) and `qr_png`. |
| `backend/requirements.txt` | `segno==1.6.6`. |
| `backend/app/api/endpoints/polls.py` (follow-up) | `GET /polls/{id}` also gives a poll its join code and presenter key if it has none, because the Live Polls workspace opens a poll directly. |
| `backend/app/services/poll_pptx.py` (follow-up) | Slide colours changed to brand green. |

## PowerPoint add-in — Windows installer + one-time add-in sign-in (2026-12-03)

No database change and no new package. Restart: `sudo systemctl restart turasphere.service`.

| File | Change |
|---|---|
| `backend/app/api/endpoints/polls.py` | The manifest XML moved into `office_addin_manifest_xml(base)`; `SupportUrl` is now `/live-polls`. **New** `GET /public/office-addin/install-windows.cmd?origin=` serves a Windows setup file. It downloads the manifest to `%LOCALAPPDATA%\TuraQuant\` and registers it under `HKCU\Software\Microsoft\Office\16.0\WEF\Developer` (per user, no admin rights). **New** `POST /public/office-addin/login` (email/password) returns a 365-day token with `typ=poll_addin`, bound to the password hash, so changing the password signs the add-in out. `get_current_user` rejects it, so it can't be used as a normal login. **New** `GET /public/office-addin/polls` (Bearer add-in token) lists the user's polls that have questions: title, `join_code`, `present_token`, status, `live_question`, question titles. |

## Dr Communications: doctor outreach list, templates, bulk + individual email, full log (2026-12-03)

New tables are created automatically on start (see `04_DATABASE_QUERIES.sql`). No new package: `openpyxl` is already in requirements. Restart: `sudo systemctl restart turasphere.service`.

| File | Change |
|---|---|
| `backend/app/models/dr_communication.py` | **New.** `DrContact`, `DrEmailTemplate`, `DrCommunication`. Each user sees only their own doctors (`owner_user_id`). |
| `backend/app/models/__init__.py` | Imports the three models. |
| `backend/app/api/endpoints/dr_communications.py` | **New.** Endpoints listed below. |
| `backend/app/api/router.py` | Registers `dr_communications.router`. |

**Endpoints:**
- **Contacts:** `GET/POST /dr-comms/contacts`, `PUT/DELETE /dr-comms/contacts/{id}`. A status change or an unsubscribe toggle is written to the log.
- **Import:** `POST /dr-comms/import` (.xlsx/.csv). Columns are matched by header, and the email column is found by its contents. Rows merge into an existing doctor only when the same email or phone **and** a similar name match. Doctors who share a clinic number stay separate. Doctors with no email or phone match on name. Re-importing the same file adds nothing. Call 1, follow-up call, WhatsApp reply, email sent / reply and the latest status become timeline entries. Status words map to interested / awaiting / not_interested / invalid / no_contact, including the sheet's typos.
- **Log:** `GET/POST /dr-comms/contacts/{id}/communications` and `DELETE /dr-comms/communications/{id}`. Entries for sent emails can't be deleted.
- **Templates:** `GET/POST/PUT/DELETE /dr-comms/templates`.
- **Preview:** `POST /dr-comms/preview` renders the email for the first recipient. Placeholders are `{{name}} {{first_name}} {{last_name}} {{region}} {{speciality}}`. Plain text becomes paragraphs, and pasted HTML is kept as is.
- **Send:** `POST /dr-comms/send` with `contact_ids`, `kind` = email/newsletter, `subject`, `body`, `template_id` and `origin`.
  - One doctor: sent right away. A failure returns 502. A direct email still goes to an unsubscribed doctor.
  - Many doctors: queued in a background task, one personal copy each. Doctors without email or who unsubscribed are skipped.
  - Every send goes through `email_service` (the account's SMTP) and is logged on the doctor's timeline with the full rendered email and its delivery status.
- **Unsubscribe:** `GET /public/dr-comms/unsubscribe/{token}` is the link added to newsletters. It marks the doctor unsubscribed and logs it.

**Follow-up (2026-12-03): open-ended email types.**
- `dr_communication.py`: `DrEmailTemplate.kind` is `VARCHAR(50)` (was 20) and holds any type name. New column `DrCommunication.email_type` records the type of each email sent.
- `dr_communications.py`:
  - Ready-made types are Email, Newsletter, Invitation, Follow-up, Reminder and Thank you, and any other name is accepted (`norm_kind`).
  - New `GET /dr-comms/email-types` returns the ready-made types plus every type the user has used.
  - The unsubscribe link no longer depends on the type: it is added to newsletters and to **every bulk send** (more than one doctor), never to a one-to-one email.
  - Sent emails are logged with `channel='email'` and their `email_type`.
- `main.py`: new startup migration "Dr Communications: open-ended email types". It widens `dr_email_templates.kind` and adds `dr_communications.email_type` where the tables already exist. It logs `[dr_comms.email_types migration] skipped` on error.

**Follow-up (2026-12-03): resend failed emails, one or in bulk.** No schema change. `dr_communications.py`:
- `_still_failed` finds failed emails that have no later successful send of the same email (same doctor and subject).
- New `GET /dr-comms/failed` lists them with the doctor, email, error and `can_resend`.
- New `POST /dr-comms/resend`:
  - `{comm_ids:[…]}` or `{all_failed:true}`.
  - One email is resent right away and returns 502 if it fails again. Several are resent in the background.
  - The saved email goes to the doctor's **current** address, and the result is logged as a new timeline entry.
  - Any failed entry of the same email resolves to its latest failure.
- The contacts list now includes `failed_emails`, and timeline entries include `can_resend`.
- A bulk send that crashes now also saves the rendered email, so it can be resent.

**Follow-up (2026-12-03): attachments and pictures inside the email.**

| File | Change |
|---|---|
| `backend/app/models/dr_communication.py` | **New** `DrAttachment`: filename, stored path, mime, size, public `token`. `DrEmailTemplate.attachments` holds a JSON list of attachment ids. `DrCommunication.attachments` holds a JSON list of `{id, name}` for the files sent. |
| `backend/app/models/__init__.py` | Imports `DrAttachment`. |
| `backend/app/services/email_service.py` | `send_email(..., attachments=None)` and `_build_message(..., attachments=None)` take an optional `[(filename, bytes, mime)]` list and attach the files. This is backward compatible: existing callers are unchanged. |
| `backend/app/main.py` | The Dr Communications startup migration also adds `dr_communications.attachments TEXT` and `dr_email_templates.attachments TEXT` to existing tables. The new `dr_attachments` table is created by `create_all`. |
| `backend/app/api/endpoints/dr_communications.py` | See below. |

Changes in `dr_communications.py`:
- **Upload:** new `POST /dr-comms/attachments` accepts PDF, PNG/JPG/GIF/WEBP, DOC/DOCX, XLS/XLSX/CSV and PPT/PPTX. Each file can be up to 10 MB. Files are stored under `UPLOAD_DIR/dr_comms/<user id>/`.
- **Public link:** new `GET /public/dr-comms/files/{token}` serves the file through an unguessable link. Images and PDFs open inline; other files download. Pictures inside emails load from here.
- **Templates:** they save `attachment_ids`.
- **Send:** takes `attachment_ids`. All attachments together can be up to 20 MB, checked before anything is sent. Files are read once per bulk send.
- **Pictures in the message:** `[[image:ID]]` in the message becomes an `<img>` from the public link.
- **Resend:** re-attaches the same files.
- **Link address:** new `api_base` field, sent by the page. The image and unsubscribe links are built from the API's address, because locally the API runs on a different port from the page.
- **Plain-text mode:** `<img>` no longer switches a message into HTML mode, so paragraphs stay.

Live: the nginx `client_max_body_size 20M` already allows 10 MB uploads. The uploads folder must be writable by the backend; it already is for CVs and documents.

**Follow-up (2026-12-03): Email log.** No schema change. `dr_communications.py`:
- New `GET /dr-comms/email-log` lists every email sent from Dr Communications, newest first. Each row has the doctor, email, subject, type, attachments, status (`sent` / `failed` / `failed_resent`), error and `can_resend`. The sheet's imported history is excluded.
- New `GET /dr-comms/communications/{id}` returns one entry with its full email, used by the log's "view email".

**Follow-up (2026-12-03): import template support.** `dr_communications.py` `_map_columns`: when fewer than half the rows have an email, the email column is found by its header ("Email ID", "Email address", "Email", …), which fits the new import template. The original calling sheet still maps the same way.

**Follow-up (2026-12-03): exports.** No schema change. `dr_communications.py`:
- New `POST /dr-comms/export` takes `{contact_ids, columns, format: xlsx|csv, tz_offset}`.
  - The page sends the doctors on screen (current filter) or only the selected ones.
  - Available columns: name, speciality, region, email, phone, status, status remark, unsubscribed, emails sent, failed emails, log entries, last activity, source, added on, and the full communication log (one line per entry).
  - The Excel file has a green bold header, frozen first row, a filter and set column widths.
  - CSV is UTF-8 with BOM, so Excel opens it correctly.
- New `POST /dr-comms/email-log/export` takes `{ids, format, tz_offset}`. Its columns are Sent at, Doctor, Email, Subject, Type, Status, Error and Attachments.
- Times in both files are converted from UTC to the user's time zone (`tz_offset`, in minutes).

**Follow-up (2026-12-03): name parts (Title / First / Middle / Last).** ⚠️ **Schema change.** The `main.py` startup migration adds the columns and splits existing names automatically.
- `models/dr_communication.py`:
  - `DrContact` gets new `title`, `first_name`, `middle_name` and `last_name` columns.
  - New `split_name()` / `join_name()`. `name` is still the full name, kept in step with the parts.
- `main.py`: adds the 4 columns, then splits every contact whose `first_name IS NULL`. It runs once and prints `[dr_contacts.name_parts] split N name(s)`.
- `dr_communications.py`:
  - Create and edit accept the parts (or a single `name`, which is split). First name is required.
  - The contact response includes the parts.
  - Import reads Title / First Name / Middle Name / Last Name columns (also Salutation, Surname, …). Without them, the Name column is split.
  - New placeholders `{{title}}` and `{{middle_name}}`. An empty placeholder doesn't leave a double space.
  - Export gets Title / First / Middle / Last name columns; the full-name column is now headed "Full name".

**Follow-up (2026-12-07): PowerPoint side panel (Slido-style) + Mac install fix.** No schema change.
- `api/endpoints/polls.py`:
  - New **task pane add-in** (`OFFICE_TASKPANE_ID = 3f9c2a71-…`): `GET /public/office-addin/taskpane-manifest.xml`. It adds a **TuraQuant Poll** button on PowerPoint's Home tab that opens `/office/taskpane` on the right.
  - New `GET /public/office-addin/install-mac.sh`: a Mac install script, run with `curl … | bash`. It writes both manifests into `~/Library/Containers/com.microsoft.Powerpoint/Data/Documents/wef`, clears PowerPoint's add-in cache and quits PowerPoint.
  - `install-windows.cmd` now downloads and registers both manifests and clears the Office `Wef` cache.
  - The add-in token check moved into `_addin_user()`. `GET /public/office-addin/polls` also returns option texts and `allow_multiple` for each question.
  - New `POST /public/office-addin/polls` takes `{title?, poll_id?, question:{title, type: choice|text, options[], allow_multiple}}`. It creates a poll, or adds the question to one of your polls, and returns `{poll, question}`.
  - New `GET /public/office-addin/slide?poll_id=&question=&origin=` returns `{base64}`: a one-slide .pptx for `PowerPoint.insertSlidesFromBase64`. Leaving out `question` gives a follow-live slide.
- `services/poll_pptx.py`:
  - The question slide drawing moved into `_add_question_slide()`. The downloaded deck looks the same.
  - New `build_addin_slide_pptx()` builds the question slide and embeds the TuraQuant Live Poll content add-in below the join strip, already set to `tqPresentKey` / `tqQuestion` (webextension part: `store="developer" storeType="Registry"`, with EXCatalog / FileSystem alternates).
- The slide add-in's display name is now **TuraQuant Slide Results** (it was "TuraQuant Live Poll"), so it isn't confused with the **TuraQuant Poll** side panel in PowerPoint's Add-ins list. The ID is unchanged, so existing slides keep working.
- `POST /public/office-addin/polls` now creates the poll as **active**, not draft. Adding a question to a draft poll also makes it active. A poll made in PowerPoint is meant to be presented.

**Follow-up (2026-12-07): Live Polls lists only live polls.** ⚠️ **Schema change.** The `main.py` startup migration runs it automatically.
- `models/poll.py`: new column `polls.is_live` (TINYINT(1) NOT NULL DEFAULT 0).
- `main.py`: adds the column, then sets `is_live = 1` for polls whose `live_question IS NOT NULL` (already being presented). It prints `[polls.is_live] added; N poll(s) kept in Live Polls`. All other existing polls, including Advisory Board ones, leave Live Polls but stay in Polling.
- `api/endpoints/polls.py`:
  - `PollCreate.is_live` and `PollUpdate.is_live` are new, and `_poll_to_dict` returns `is_live`.
  - A poll is set to `is_live = true` automatically when it is presented (`/public/present/{key}/control`), downloaded as a deck (`/polls/{id}/pptx`), created or extended from the PowerPoint panel, or inserted as a slide.
- PowerPoint panel endpoints only work with Live Polls (`is_live = true`). `GET /public/office-addin/polls` lists only those. `POST …/polls` with `poll_id` and `GET …/slide` return 404 "Poll not found in Live Polls" for a normal Polling poll. Creating a new poll from the panel still makes a live poll.
- `poll_pptx.build_addin_slide_pptx`: the embedded add-in now covers the **whole slide**. Before, it sat below the slide's join strip, so the join bar and code showed twice. The slide's own shapes stay underneath as a fallback.
- `poll_pptx.addin_snapshot_png()` (new, uses Pillow and `backend/fonts/Aptos*.ttf`): draws a 1600×900 preview of the live slide (join bar, code, QR, question, options at 0%). It is used as the embedded add-in's snapshot, so the thumbnail and the slide before the add-in loads show the poll instead of a blank box. If drawing fails, it falls back to the transparent image.
