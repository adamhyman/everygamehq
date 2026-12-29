# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Layout

- `frontend/`: one Expo / React Native codebase for the website and the phone app. [frontend/index.ts](frontend/index.ts) registers `App` on phones and `src/website/Website` on the web. Both show the same pages (`src/website/Page.tsx`); the website in a header and footer, the app in bottom tabs (Home, Teams, which has Practice in it, Calendar, Inbox, which has Messages and Notifications, NBA Live, Account; `App.tsx`'s `TAB_OF` says which tab each part is in) with pages opened from links stacked on top.
- `backend/`: Django + Django REST Framework API. [backend/README.md](backend/README.md) documents every endpoint; keep its API table up to date when adding or changing endpoints.
- `render.yaml`: production on Render: the API (Postgres), and the website as a static Expo web export. Every website path is rewritten to `index.html`, so the website routes on `window.location.pathname` itself (see `routes.ts`).

## Commands

Backend (uses `uv`, Python 3.15):

```sh
cd backend
uv run manage.py migrate
uv run manage.py seed_test_users         # dev-only accounts that log in with code 000000: a linked coach, parent,
                                         # grandparent, youth, player, and EveryGameHQ staff (usernames match)
uv run manage.py runserver 0.0.0.0:8000
uv run manage.py test                    # all tests
uv run manage.py test accounts.tests.UsernameTests.test_taken_whatever_the_case   # one test
uv run manage.py makemigrations <app> -n <name>
```

`accounts.tests.AdminTests` fails locally unless `uv run manage.py collectstatic` has been run (static files use a manifest storage).

Mobile / website:

```sh
cd frontend
npx expo start            # phones (Expo Go)
npm run web               # the website, on http://localhost:8081
npm run typecheck         # tsc --noEmit; there is no linter or JS test suite
npx expo export --platform web --output-dir <dir>   # full web build, to check it compiles
```

Store builds use EAS (`eas.json`): `eas build --profile development` makes a build that loads code from `npx expo start` like Expo Go, `preview` an installable test build, and `production` the store build (build numbers go up by themselves). `preview` and `production` call the API at `https://api.everygamehq.com`. The bundle ID and package name are `com.everygamehq.app` and can't change once published. Website links open the app through `frontend/public/.well-known/` (served by the website), which needs the Apple Team ID and the Android signing certificate's SHA-256 fingerprint (`eas credentials`) filled in.

In development the website auto-logs in as the test coach (coach@everygamehq.test) if there's no saved session, and a yellow bar at the top switches between the test accounts. It calls the API at `http://localhost:8000` (`EXPO_PUBLIC_API_URL` overrides it). Don't start Expo with `CI=1`: Metro then stops watching files, so edits never reach the website.

Locally, with no `DATABASE_URL` the backend uses SQLite, and with no `RESEND_API_KEY` emails are printed in the runserver terminal (and saved to `SentEmail`). Likewise, with no `TWILIO_ACCOUNT_SID` texts are printed and saved to `SentText`. With no `GOOGLE_MAPS_API_KEY` there are no suggested travel times between a coach's locations (`scheduling/directions.py`) or address suggestions (`scheduling/places.py`), and with no `HIGHLIGHTLY_API_KEY` no NBA scores on NBA Live (`nba/scores.py`); `uv run --env-file .env manage.py runserver 0.0.0.0:8000` loads one from `backend/.env`. Outside development (`DEBUG` off), the saved copies show login codes as `******`.

## Architecture

### Accounts and permissions (`backend/accounts`)

- `User.type` is `adult` or `youth`. Adults have any of the roles `is_player`, `is_coach`, `is_parent`. A youth is a player that a parent or guardian added (`POST /api/auth/youth/`); nobody registers as one, and coaches don't add players. At 18, with a verified email or phone, a youth can switch to an adult account, and then remove their parents and guardians (by deleting the link).
- Login is by emailed or texted one-time code (`accounts/codes.py`), not passwords. Passwords exist only for the Django admin. `claimed` means the person runs the account themselves, not the parent who added them.
- `Link(manager, member, relationship)` is a parent or guardian (manager) of a player (member): they see and record for them, and make the choices for a youth (profile, login links, sign-ups, notification settings). Family checks are "is there a non-deleted Link from request.user to this user".
- Coaches aren't linked. `accounts/coaching.py` works out who they coach from teams and events, and nothing about it is saved: an *active coach* (`active_players`, `active_coaches`, `is_active_coach`) is head or assistant coach of a team the player is on now, or ran or helped at an event the player was signed up for that started in the last 6 weeks. Active coaches see and record the player's stats and practice through sync and can tag them in photos, but don't change their profile or sign them up. A coach has *coached* a player (`coached_players`) if either happened in the last year; that's who they can invite to their own teams.
- Profile fields are applied in one place, `accounts/profiles.py:apply_profile`, used both by `youth_create` and by syncing a `users` record. Fields newer than older app versions (like `username`) are only changed when the key is sent.
- `accounts/people.py`: public `/player/<username>` and `/coach/<username>` pages (with team history from `teams/history.py`: the public teams a coach coached, and for people logged in, the teams they were on with this person; coaches taken off a team are kept as `PastStaff` for it, and teams that have had players can't be deleted), players under 19 asking someone to be their parent or guardian (`GuardianRequest`; accepting creates the `Link`), and `Notification`s.
- Usernames, event link names (`CoachEvent.slug`), and league link names (`League.slug`) share the rules in `accounts.models.normalize_link_name`: 3–30 of `a-z0-9_-`, stored lowercase. They're unique across all three, along with leagues' old link names (`OldLeagueLink`, kept when a league is renamed so old links still work): check with `accounts.models.link_name_taken`.
- Accounts are deactivated, or deleted, by their owner or, for a youth, a parent or guardian, from Account's Login tab (`accounts/deletion.py`). Deactivated accounts have `is_active` off (with `deactivated_at` and `deactivated_by`; ones the admins turned off have neither): they can't log in, get nothing, and aren't shown to others: `accounts/coaching.py` leaves them out of who coaches whom, and team rosters and staff skip them, so new lists of people should too. Logging in turns an owner's back on (`can_log_in`), and parents turn a youth's back on. Deleting deactivates now and sets `delete_after` 90 days on; `manage.py send_pending` deletes them for good then (`delete_due`). `problems()` lists what needs handing to someone else first (only admin of an organization or league, only head coach of a team, lead coach of an organization's upcoming event, or an upcoming event with sign-ups), and children nobody else is parent of go too. Records about other people are handed to them rather than deleted: practice recorded for a player becomes theirs, and sign-ups, registrations, and tags made for someone stay. A new model with a CASCADE foreign key to `User` that's about someone else (like a `made_by`) needs the same.
- Profile pictures, and league and team photos (`accounts/photos.py`), are uploaded as files and cleaned up like any uploaded photo (`gallery/photos.py`: turned upright, shrunk, metadata removed), and kept with uploaded photos and videos. The API sends each as `/api/photos/<key>/`, with a random key that's new for every picture, so they can't be looked up by whose they are; the website shows them with `mediaUrl()`. Save them with `add_photo` or `replace_photo`, and a deleted picture's file is removed for you.

- Emails are written as plain text, and `accounts/mail.py:send` adds an HTML version with the logo (`accounts/email_layout.py`): paragraphs split by blank lines, the first paragraph ending in a web address ("See it and sign up: https://...") becomes a button, everything after it is small print, and "- " lines are a list. Write new emails in that shape rather than writing HTML. The logo is drawn in `frontend/assets/logo/` (`logo-dark.svg` is for dark mode) and served as PNGs from the website's `frontend/public/email/`; the website's header draws the same logo with `frontend/src/components/Logo.tsx`. When the drawing changes, re-export both PNGs and update `Logo.tsx`.

### Sync (`backend/sync`)

`POST /api/sync/` is how records are read and written (read the docstring at the top of [backend/sync/views.py](backend/sync/views.py)). Each kind of record is an `Entity` in `ENTITIES`, saved in that order. Every change is stamped with `next_version()` from a single locked counter row; clients send the last cursor and get everything visible that changed after it. Records carry `updatedAt` and the newer edit wins; deletes are soft (`deleted=True`) so other devices learn about them. Records made offline arrive with a `clientId` instead of an id.

Any code that saves a `SyncedModel` (like `Link`) outside sync must set `version=next_version()` and `updated_at`, or clients won't see the change. `User.save()` does this itself.

The website always syncs from cursor 0 (`api.load()` / `api.save()` in `frontend/src/website/api.ts`) and keeps nothing between visits. The phone app does the same, with the website's screens and API client. That matters for coaching: who a coach coaches changes without any record changing, so only a sync from 0 picks it up.

### Notification settings (`backend/accounts/notify.py`)

Everything is on the Notifications page; beyond that, every `Notification.Kind` is in one of `CATEGORIES` (a new kind must be added to one, or a test fails), and for each category people choose email right away, in a daily summary at 6 PM where they live, or off, whether it's pushed to their phones (`accounts/push.py`, through Expo, to each `PushDevice` the app adds after logging in; on at first, and silent during silent hours), and for event changes, texts. Texts wait for the end of their silent hours (9 PM to 7 AM at first), unless the event starts before then. A youth's parents choose for them. `Notification.objects.create` and `bulk_create` email new notifications once they're saved (`send_notifications`, which also writes what each kind says); event changes go out from `scheduling/news.py` and parent invites from their own email. Held texts and summaries are `PendingDelivery` rows, sent by `manage.py send_pending` (which also deletes accounts whose 90 days are up): a Render cron job every 10 minutes in production, so they can go out up to 10 minutes late, and locally only when you run it (`--every 60` keeps it running). The website shows them on Account's Notifications tab (`/account/notifications`).

### Messages from coaches (`backend/outreach`)

Coaches send messages, and invites to their events, to the families of the players they've coached in the last year (`coached_players`); an organization's admins send them as the organization to its own players (`org_coached_players`: its teams, its leagues' announced teams, and its events). Senders see who it goes to by name. A youth's parents and guardians get them, never the youth, and each person gets one however many of their children it's for. They're `coach_message` and `event_invite` notifications in the "Messages from coaches" category (never texted), and each email has a link (`/stop-messages?token=`, no login) that stops that sender, plus `List-Unsubscribe` headers for Gmail's and Yahoo's own one-click Unsubscribe button (which POST to the API, so they need `API_URL`); people can also stop senders from Notifications, and see, stop, and restart them in the Contact Center on Account (`BlockedSender`; `outreach/contacts.py` works out every coach and organization that can message someone, for which of their players, and who sees their email and phone on a roster or league sign-up). Nobody gets a second invite to the same event. There's no limit on how many are sent.

### Conversations (`backend/messaging`)

Messages between adults: coaches, parents and guardians, and adult players. Youth are never in them; their parents and guardians get everything. Anyone can start a conversation with any adult unless that person blocked them (`Block`, which only stops one-to-one messages and being added to groups). A conversation is two people (one per pair), a group whose members are saved when it starts (like a coach messaging all of a child's parents and guardians; guardians added later aren't added), or a team's chat, whose members `messaging/members.py` works out from the team each time: its coaches and manager, adult players, parents and guardians of youth players, the admins of the organization it plays for or whose league it's in, and that league's own admins (admins see it in their list once they've opened it). A team's coaches and manager and those admins can let only themselves post, and remove anyone's message there; an archived team's chat is read-only. `Member` rows are who's in a two-person or group conversation; for team chats they only keep what someone has read and whether they muted it. Removed messages keep their text, for reports. Whoever runs a team asks polls in its chat (`messaging/polls.py`): one answer per player on the team, given by an adult player or any of a youth's parents and guardians, and everyone sees who answered what and who answered for each. Messages removed, or whose polls change, get `changed_at`, so open conversations pick them up with `?since=`. Messages aren't `Notification`s or synced: clients ask for new ones with `?after=`, and `messaging/news.py` pushes and emails them through `notify.deliver` in the "Messages" category (one email, and one daily summary line, for each conversation until it's read). A deleted account's messages stay, without a sender.

### Reports and EveryGameHQ staff (`backend/moderation`)

EveryGameHQ staff are ordinary accounts with `User.is_moderator` turned on in the Django admin (unlike `is_staff`, which is for the Django admin and needs a password); they log in like anyone else and get a Reports page (`/staff/reports`, `ReportsScreen.tsx`), and every other account gets a 404 from `/api/staff/`. Reports pick a reason (`moderation/reasons.py`) and can add their own words. A reported photo or video is hidden from everyone until staff show it again or keep it removed, which answers all its open reports. A reported message stops showing to whoever reported it (unless they choose to see it), and is hidden from everyone once two people have open reports on it (`Message.hidden_at`); staff leave it up, remove it, stop its sender messaging (`MessagingBan`: they can read but not post, start conversations, answer polls, or be found, until staff lift it), or turn off their account, and reading the conversation around it is recorded. In a conversation between two people, either can report the other (`PersonReport`), and staff see that person's messages there with it. Whoever runs a team is told about reports in its chat and on its page (never who made them), staff's phones get a push for safety reports, and once staff act, reporters hear only that it was looked into and the poster hears if it was removed (`moderation/alerts.py`, the "Reports" notification category); staff open hidden files with signed links that expire in an hour. Turning off an account from there is the "turned off by EveryGameHQ" state (no `deactivated_at`), so logging in doesn't turn it back on. Everything staff do is kept as a `StaffAction`.

### Photos and videos (`backend/gallery`)

Uploads, tags, and abuse reports. There are no friends: people can tag only themselves, their children, youth they coach, and their children's coaches. A youth's parents answer for them (`answerers()` in `gallery/views.py`): tags of a youth notify the parents. Uploads are public, but files are only served through `/api/media/<id>/file/`, which refuses deleted or reported (`hidden`) ones; deleting only sets `deleted`. Files go to `backend/media/` locally, or an S3-compatible bucket when `MEDIA_BUCKET` is set.

### Scheduling (`backend/scheduling`)

Coaches' locations, schedules (`CoachSchedule`: weekly hours in minutes after midnight in the coach's time zone, keyed by weekday `"0"` = Monday, and holidays off), per-date changes (`DateChange`), holidays (`holidays.py`), and events with sign-ups. Event pages are public (`/events/<id>` or `/event/<slug>` on the website).

Event times are minutes after midnight on the event's `date` where it happens, in the event's own `timezone`. The end can be on a later date (1500 is 1 AM the next day), for at most 14 days; `scheduling/times.py` has the limits and `upcoming()`/`past()` for lists, which go by when events start and end rather than by date. Sign-ups and RSVPs close when an event starts. It's set when the event is made (`save()` fills it in if blank): a team event's from its team, an organization's event's from the organization, and a coach event's from the coach (`coaching_timezone`: their schedule's, else where they live), unless it's somewhere else. Changing a team's, organization's, or coach's time zone later doesn't move events already made. Every event's JSON includes it. `User.timezone` (where they live, set from the device at login) is only a default for what they set up.

Repeating events (`scheduling/series.py`): each date is an event of its own, pointing to the `EventSeries` it was added in (every day, or every week on some weekdays, through a date). Coach and organization events repeat too, and their series say whether people sign up for each date or for all of them at once (`signup`; see `sign_up` in `scheduling/views.py`).

Event news (`scheduling/news.py`): when an event someone's going to is canceled, put back on, or changes when or where it is, they're told on Notifications (`tell_team` in `teams/events.py`, `tell_signed_up` in `scheduling/views.py`), and also emailed, and texted if it starts within 24 hours, as they chose on their notification settings (the "Event changes" category, below). These go out once the change is saved, in a background thread.

Calendar feeds (`scheduling/feeds.py`): each person's secret `CalendarFeed` link serves `/api/calendar/<token>.ics` with no login, for Google, Apple, and Outlook Calendar to subscribe to. It's built from the same data as `/api/schedule/` plus a coach's own events. `CalendarFeed.reset(user)` stops a link working; it's called when a youth switches to an adult account or a parent link is removed, since the parent may have the youth's link.

### Website (`frontend/src/website`)

`routes.ts` turns an address into a page (`routeFromPath`) and `Page.tsx` shows it, for the website and the app alike: the header's sections (`/` Home, `/teams` and `/practice` (one page with a tab for each, `Tabbed.tsx`; `/practice?player=<id>` opens it on a player), `/photos`, `/calendar`, `/messages`, `/notifications`, `/account`, which lists you and your children, each with the same tabs: Profile, Login, Notifications, Calendar, Family, and in the app, App, plus a Contact Center for adults themselves; any other address shows Home; game stats and heat maps are on Practice), legal pages, `/help` and `/help/<slug>` (articles in `helpArticles.ts`; keep them in step when a screen's buttons or steps change), `/account/notifications[/<youthId>]`, `/account/contact-center`, and `/account/app-icon` (Account opened on that tab; the app icon is chosen from the ones in `assets/app-icons`, and only builds of the app can change it, not Expo Go), `/messages` (adults only; `/messages/<id>` a conversation, `/team/<id>/chat` a team's chat, `/messages/new[?to=<userId>|?player=<youthId>]`, in `MessagesScreen.tsx`, which checks for new messages every few seconds while open), `/events/<id>`, `/event/<slug>`, `/player/<u>`, `/coach/<u>`, and `/invite?token=`. Links between pages call `goTo(path)` (a prop, or `useGoTo()`/`useOpenPage()` from `routes.ts`), never `window.location` or `Linking.openURL` with a bare path: on the website `goTo` uses `history.pushState`, and in the app it opens the page on top of the tab. Browser-only code (`window`, `document`) checks `Platform.OS === 'web'`, since `window` exists on phones too. `api.ts` holds every API call and type. Shared form pieces are in `ui.tsx` (`Card`, `Field`, `Button`, `Choice`, `Message`, `confirm`). The website uses the screens and court drawing in `src/screens` and `src/court` for stats, heat maps, and practice charts; server ids are numbers, so they're converted to those screens' text ids first.

## Conventions

- Comments and user-facing text are plain English that says what something is for, not how it's implemented. Match that tone in new comments, error messages, and UI copy.
- Server errors come back as `{"error": "..."}` and are shown to people as-is, so write them as sentences a parent or coach can act on.
- Commit directly on `main`.
