# Backend

Django API that stores the shot tracker's data. The app keeps working offline and syncs when it can.

## Run it

```sh
cd backend
uv run manage.py migrate
uv run manage.py createsuperuser        # optional, for /admin/
uv run manage.py seed_test_users        # optional: test accounts that log in with the code 000000 (development only)
uv run manage.py runserver 0.0.0.0:8000 # 0.0.0.0 so your phone can reach it over Wi-Fi
uv run manage.py test
```

Emails (verification and claim codes) are printed in the runserver terminal while developing.

## Deploy to Render

[`render.yaml`](../render.yaml) sets up the API and a Postgres database. In Render, choose New > Blueprint and pick this repository. It asks for:

- `RESEND_API_KEY`: your Resend API key. Without it, emails are only printed to the server log.
- `EMAIL_FROM`: a sender on a domain you verified in Resend, e.g. `EveryGameHQ <no-reply@yourdomain.com>`.

Photos and videos need an S3-compatible bucket, like Cloudflare R2, since Render's disk is wiped on each deploy. Set `MEDIA_BUCKET`, `MEDIA_ENDPOINT_URL` (for R2, `https://<account id>.r2.cloudflarestorage.com`), `MEDIA_ACCESS_KEY_ID`, and `MEDIA_SECRET_ACCESS_KEY`. The bucket should be private: the API hands out links that expire. Without `MEDIA_BUCKET`, uploads go to `backend/media/`.

Render generates `DJANGO_SECRET_KEY` and connects `DATABASE_URL`. Migrations run each time the server starts. To make an admin account, set `DJANGO_SUPERUSER_EMAIL` and `DJANGO_SUPERUSER_PASSWORD` in the service's Environment tab. Each start creates that account as a superuser if it doesn't exist (or promotes it if it does), and never changes an existing password.

The Blueprint also makes `shot-tracker-web`, the parents and coaches website. `WEB_APP_URL` must be that site's address: invite pages link to it, and only that address may call the API from a browser. While developing, any address may.

Locally nothing changes: with no `DATABASE_URL` it uses SQLite, and with no `RESEND_API_KEY` emails print in the terminal.

## Apps

- `accounts`: `User` (Player, Coach, Youth, or Parent), `Link` (a coach or parent who can see and record for another user), login, email verification, claiming accounts, login links, and parent invites.
- `tracker`: stats (shots, free throws, rebounds, and so on, for any sport), practice locations, and practice sessions. Each sport's stats are defined in [`tracker/sports.py`](tracker/sports.py).
- `sync`: the change counter and `POST /api/sync/`.
- `scheduling`: coaches' locations, schedules (weekly hours and holidays off), and events, and the holiday dates in `scheduling/holidays.py`.
- `gallery`: friends, uploaded photos and videos, tags, and abuse reports.
- `teams`: teams, who runs them (head coach, assistant coach, team manager), their rosters, and where a league's admins placed each sign-up: a draft only admins see, and the announced team everyone else sees. A coach's own team (like a travel team) is run by its head coaches, who invite players (a youth's family, or an adult player, says yes first) and can apply to play in leagues where teams apply.
- `leagues`: leagues, their seasons, and each season's divisions. Leagues are made in the Django admin, which also chooses their admins; a league's admins run it on the website. A league in any sport but basketball is a beta league.

## API

Send `Authorization: Token <token>` on everything except register, login, and claim.

| Endpoint | Body | |
|---|---|---|
| `POST /api/auth/register/` | `firstName, lastName, roles, birthDate` (YYYY-MM-DD), `phone`, and optional `email` | Texts a login code to the phone; `POST /api/auth/code/verify/` with it finishes signing up. Refused for anyone 14 or under, whose parent or guardian signs up and adds them |
| `POST /api/auth/login/` | `identifier` (email or phone), `password` | Returns `{token, user}` |
| `POST /api/auth/logout/` | | Logs out all devices |
| `GET /api/auth/me/` | | The logged-in user, with `betaFeatures` (like `multisport`): features only they see while being tried out, turned on in the admin. Login responses include it too. Edit your own profile by syncing your `users` record, including an optional `username`: 3 to 30 letters, numbers, `_` or `-`, no spaces, kept lowercase and unique, and optional `sports`: the sports they play or coach, as keys from `tracker/sports.py` (like `["basketball", "soccer"]`). Both are only changed when sent; a youth's coach or parent sets them the same way |
| `POST /api/auth/password/` | `currentPassword, newPassword` | Changes your password |
| `POST /api/auth/account-type/` | `type`, and `password` for a youth with none | Switches between Player, Coach, and Parent. A Youth can switch at 14 once their email or phone is verified. Syncing can't change account types |
| `POST /api/auth/verify-email/start/` | | Emails a new code |
| `POST /api/auth/verify-email/confirm/` | `code` | |
| `POST /api/auth/claim/start/` | `email` | Emails a code to a user a coach or parent added |
| `POST /api/auth/claim/finish/` | `email, code, password` | Sets the password, returns `{token, user}` |
| `POST /api/auth/youth/` | `firstName, lastName, birthDate (YYYY-MM-DD), email, phone, username, sports` | A coach or parent adds a Youth, linked to them. Returns `{user, link}` |
| `GET /api/auth/youth/<id>/people/` | | A Youth's parents and coaches with their email and phone, family first, for any of them to see. A coach sees only the family. Returns `{people: [{user, email, phone, role, relationship, alsoCoach, you}]}` |
| `POST /api/auth/login-links/` | `userId` | A parent makes a one-time login link for their Youth. Returns `{url, expiresAt}` |
| `POST /api/auth/login-links/use/` | `token` | Logs in with a login link's token. Returns `{token, user}` |
| `GET /api/auth/youth/<id>/parent-invites/` | | The invites out to a Youth's parents or guardians that haven't been accepted, newest first, for whoever may invite them. Returns `{invites: [{id, email, phone, hasAccount, invitedBy, sentAt, expiresAt, expired}]}`; `hasAccount` says whether the address belongs to an active account |
| `POST /api/auth/parent-invites/` | `youthId`, and `email` or `phone` | A youth's coach or parent invites a parent or guardian at that address, or invites them again. Once the youth has a parent or guardian, only their family can. Email is sent by the server; phone returns `{phone, message, url, expiresAt}` for the app to text |
| `POST /api/auth/parent-invites/<id>/cancel/` | | Cancels an invite, so its link stops working and its unanswered notification is removed |
| `POST /api/auth/parent-invites/info/` | `token` | No login needed. Returns `{youth, invitedBy, email, phone, hasAccount}` so the app can offer sign up or log in |
| `POST /api/auth/parent-invites/accept/` | `token` | Links the logged-in user to the youth as a parent |
| `POST /api/auth/parent-invites/<id>/` | `answer` (`accept` or `decline`) | A parent answers an invite from their notifications. Accepting links them to the youth as a parent. Returns `{youth}` |
| `GET /api/people/player/<username>/`, `GET /api/people/coach/<username>/` | | No login needed. What the website's `/player/<username>` and `/coach/<username>` pages show. A youth's last name is only an initial. Both list `photos`: photos and videos they're tagged in as that role, once the tag is accepted, in the sports they have now (each has its `sport`). A coach's page lists upcoming events and, for a logged-in parent, their children and whether this coach coaches them |
| `POST /api/coach-requests/` | `coachId, youthId` | A parent asks a coach to coach their youth player. The coach gets a notification |
| `POST`/`DELETE /api/coach-requests/<id>/` | `answer` (`accept` or `deny`) | The coach answers; accepting links them to the youth as a coach, and the parent gets a notification. `DELETE`: the parent takes it back |
| `GET /api/guardian-requests/` | | The parent or guardian requests you sent that are still waiting |
| `POST /api/guardian-requests/` | `username`, optional `relationship` (default `parent`) | A player under 19 asks someone to be their parent or guardian. They get a notification |
| `POST`/`DELETE /api/guardian-requests/<id>/` | `answer` (`accept` or `deny`) | The person asked answers; accepting links them to the player as a parent (adding Parent to their account), so they can sign the player up for events and ask coaches to coach them. The player gets a notification. `DELETE`: the player takes it back |
| `GET /api/notifications/` | | Your notifications, newest first, and `unread`. When a parent or guardian removes a Youth (deletes their link by syncing), the Youth's other parents and guardians get a `parent_removed` notification, whose `parentRemoved` is `{youth, removedBy}` |
| `POST /api/notifications/read/` | | Marks them read, except ones still waiting for your answer |
| `GET`/`POST /api/friends/` | `username` or `userId` | Your friends and the requests you sent that are waiting, or ask someone to be friends. Requests to a youth go to their parents; a youth's own requests wait for a parent's OK first |
| `POST`/`DELETE /api/friends/<id>/` | `answer` (`accept` or `deny`) | Answers the request's next step (a parent approving their youth's request, or the person asked, or their parent, accepting it). `DELETE` takes back a request, or unfriends |
| `GET`/`POST /api/media/` | multipart `file, caption, sport, tags` (user ids, comma-separated; for someone who is both a player and a coach, add the role they're tagged as, like `12:coach`) | Your uploads and what you and your children are tagged in, or upload a photo (JPEG, PNG, GIF, WebP, AVIF, or HEIC, up to 15 MB) or video (MP4, MOV, WebM, up to 100 MB). Photos are turned upright, shrunk to at most 2048 pixels on their longest side, and saved as JPEG (PNG if they have see-through parts) without their metadata, including location; GIFs and videos are kept as they are. `sport` (a key from `tracker/sports.py`) is what it's of, and defaults to `basketball`, the only one people without the multi-sport beta can choose. Only people with that sport can be tagged in it |
| `GET /api/media/taggable/` | | Who you can tag: yourself, your children, youth you coach, your children's coaches (only as a coach), and your friends. Only players, coaches, and youth can be tagged, not someone who is only a parent. `roles` is which of their pages (`player`, `coach`) a tag can show on; with both, you choose one. `sports` is the sports they can be tagged in: what they picked with the multi-sport beta, or otherwise `basketball` |
| `DELETE /api/media/<id>/` | | Deletes your upload. It's only marked deleted; the file is kept |
| `GET /api/media/<id>/file/` | | No login needed. The file, unless it's deleted or hidden after a report. From cloud storage, a redirect to a link that expires in an hour |
| `POST /api/media/<id>/tags/` | `userId, role` | The uploader tags someone, as a `player` or `coach` (role is only needed for someone who is both). Accepted right away if the uploader answers for them (themselves, or their own child); otherwise they, or a youth's parents, get a notification |
| `POST`/`DELETE /api/media-tags/<id>/` | `answer` (`accept` or `decline`) | The person tagged, or a youth's parent, answers. `DELETE` removes the tag |
| `POST /api/media/<id>/report/` | `reason` | Reports it as abuse. It's hidden from everyone until reviewed under Abuse reports in the Django admin |
| `GET`/`PUT /api/coach-schedule/` | `weekly, daysOff, timezone` | Coaches only. Weekly hours repeat every week: `{"0": [[540, 720]]}` is Mondays 9 AM to noon, in minutes in the coach's time zone. `daysOff` lists holiday keys. The four `coach-schedule` addresses also answer at their old names under `/api/availability/`, for older phone apps |
| `GET /api/coach-schedule/calendar/?start=YYYY-MM-DD&days=N` | | When and where the coach is available on each date, after holidays, date changes, and events, plus that day's events |
| `PUT`/`DELETE /api/coach-schedule/dates/YYYY-MM-DD/` | `ranges` | Sets the coach's hours on one date (`[]` for unavailable), or goes back to the usual hours. Wins over weekly hours and holidays |
| `GET /api/coach-schedule/holidays/?year=YYYY` | | The holidays a coach can take off, with their dates that year |
| `GET`/`POST /api/locations/` | `name, address, sport` | Coaches only. Their locations (`?all=1` includes removed ones), or add one. `sport` is the one they coach there: one of their sports (always `basketball` without the multi-sport beta), defaulting to their first. A coach's hours can name one as a third item: `[540, 720, 3]` |
| `PUT`/`DELETE /api/locations/<id>/` | `name, address, sport` | Change or remove a location; `sport` is kept when it isn't sent. Removing keeps its events, and takes the coach's hours there off their schedule |
| `GET`/`POST /api/events/` | `title, description, date, start, end, locationId` | Coaches only. Events from `?start=` to `&end=` (default: the next year), or add one, like a skills clinic from 2 to 4 PM (`start: 840, end: 960`). An event's time isn't available |
| `PUT`/`DELETE /api/events/<id>/` | same as above | Change or delete an event |
| `GET`/`PUT /api/leagues/<slug>/` | `name, slug, description, teamMode, divisionMethod, gender, showScores, showStandings` | No login needed to `GET`: the league's page, with its `photo` (a data URI, or null), its seasons and their divisions, and `youRun`. A link name the league had before being renamed also finds it; the response's `slug` is the current one. Its admins `PUT` any of the settings: `slug` is the link name (same rules as usernames, and unique across usernames, event links, and leagues; the old one keeps working), `teamMode` is `league_teams` or `applications`, `divisionMethod` is `age`, `birth_year`, or `grade` (fixed once there are divisions), and `gender` is `male`, `female`, or `coed`. The sport is only changed in the Django admin. `GET /api/auth/me/` lists the leagues you run as `leaguesRun` |
| `PUT`/`DELETE /api/leagues/<slug>/photo/` | `photo` | The league's admins set the photo at the top of its page from a JPEG or PNG data URI or plain base64 (up to 600 KB), or remove it. Returns `{photo}` |
| `POST /api/leagues/<slug>/seasons/` | `name, startDate, endDate, registrationOpens, registrationCloses, ageCutoff` | A league's admin adds a season. Dates are YYYY-MM-DD; sign-up dates can be left open. `ageCutoff`, the date ages are counted on, is needed when divisions go by age |
| `PUT`/`DELETE /api/seasons/<id>/` | same as above | Change or remove a season and its divisions |
| `POST /api/seasons/<id>/divisions/` | `name, low, high, spots, showScores, showStandings` | A league's admin adds a division. `low` and `high` are ages, birth years, or grades (0 for kindergarten), by the league's method; `null` leaves that end open. `spots` is how many players can join (teams, when teams apply), or `null` for no limit; divisions also have `spotsLeft`. `showScores` and `showStandings` are `true`, `false`, or `null` to use the league's setting |
| `PUT`/`DELETE /api/divisions/<id>/` | same as above | Change or remove a division. Seasons and divisions with players signed up can't be removed |
| `GET`/`POST /api/seasons/<id>/registrations/` | `playerId, divisionId, birthDate, grade, gender, notes` | Sign up yourself (an adult player) or a player you're family to; coaches can't sign up the players they coach. `birthDate` is for an adult without one when divisions go by age or birth year, `grade` (0 for kindergarten) when they go by grade, and `gender` (`male` or `female`) when the league isn't coed. The player must fit the division. A full division puts them on its waitlist, in sign-up order. The family is notified. `GET` is for the league's admins: everyone signed up, with notes and who signed them up. Logged in, the league's page also lists `youCanRegister` and `yourRegistrations`, and each division its `waitlisted` count |
| `PUT`/`DELETE /api/registrations/<id>/` | `divisionId, status` | The league's admins move a player to another division of the season, or let them in from the waitlist (`status: "registered"`), even past the division's spots; the family is notified. `DELETE` withdraws it, by the family or the league's admins (who notify the family) |
| `GET /api/divisions/<id>/board/` | | For the league's admins: the division's teams and its sign-ups (not the waitlist), each with its draft team (`draftTeamId`) and announced team (`teamId`). `changes` counts what announcing would change |
| `POST /api/divisions/<id>/teams/` | `name` | A league's admin makes a team in the division. Nobody else sees it until it's announced |
| `PUT /api/registrations/<id>/placement/` | `teamId` | A league's admin puts a sign-up on one of the division's teams in the draft (`null` takes them off). Nobody is told until the division is announced |
| `POST /api/divisions/<id>/announce/` | | A league's admin announces the division: the draft becomes the rosters. Families of players whose team changed are told (placed, moved, or taken off), coaches of newly announced teams are told they're running them, and coaches of teams announced before hear who joined or left |
| `GET`/`PUT`/`DELETE /api/teams/<id>/` | `name` | The team's page: its league, division, coaches and manager (with how to reach them), and roster, with the team's `photo` and each coach's and player's `photo` (their profile picture), each a data URI or null. For its coaches, players, and families once it's announced, and always for the league's admins. Coaches and admins also get each player's `contacts`. Admins rename it, or remove it once nobody is placed on it. For a coach's own team, its head coaches rename or remove it (once it has no players and isn't in a league), and the page adds `independent`, `playsIn` (approved leagues), `invites` waiting for an answer, `applications` (head coaches only), `youManage`, and each roster entry's `canRemove` |
| `PUT`/`DELETE /api/teams/<id>/photo/` | `photo` | Sets the photo at the top of the team's page from a JPEG or PNG data URI or plain base64 (up to 600 KB), or removes it. For its league's admins, and its coaches and manager once it's announced. Returns `{photo}` |
| `POST /api/teams/<id>/staff/` | `identifier, role` | Whoever manages the team (a league's admins, or a coach's own team's head coaches) adds someone to run it, by email or username: `head_coach`, `assistant`, or `manager`. Coaches need coach accounts, and for any sport but basketball the multi-sport beta. They're told once the team is announced (right away for a coach's own team) |
| `DELETE /api/team-staff/<id>/` | | Whoever manages the team takes someone off running it. A coach's own team keeps at least one head coach |
| `GET`/`POST /api/teams/` | `name, sport` | Teams you or your children play on, and teams you help run (`yourRole`), once announced. A coach `POST`s to make their own team, in one of the sports they coach, as its head coach |
| `GET /api/teams/<id>/invitable/` | | For a head coach of their own team: the players they coach and their own children who aren't on it or invited |
| `POST /api/teams/<id>/invites/` | `playerId` or `identifier` | A head coach invites a player (by email or username). A youth's family, or an adult player, is asked; when the coach is the player or their family, they join right away. A youth needs a parent on EveryGameHQ |
| `POST`/`DELETE /api/team-invites/<id>/` | `answer` (`accept` or `decline`) | The player's family, or an adult player, answers, and the head coaches are told. `DELETE`: a head coach takes it back |
| `DELETE /api/team-members/<id>/` | | Takes a player off a coach's own team: a head coach (the family is told), or the family or adult player leaving (the coaches are told) |
| `POST /api/teams/<id>/applications/` | `divisionId, notes` | A head coach applies their own team to a division of a league where teams apply, while sign-ups are open: the league's sport, multi-sport coaches for beta leagues, once a season. The league's admins are told |
| `PUT`/`DELETE /api/team-applications/<id>/` | `answer` (`approve` or `decline`) | The league's admins answer, even past the division's spots; the team's coaches are told. `DELETE`: the head coach withdraws it, or the admins take an approved team out (its coaches are told). Where teams apply, divisions' `spotsLeft` counts approved teams and `waitlisted` the applications waiting, and every division lists its `teams` |
| `GET /api/divisions/<id>/applications/` | | For the league's admins: the division's applications, approved and waiting, in order, with each team's coaches, contacts, and roster |
| `GET`/`POST /api/teams/<id>/events/` | `kind, title, date, start, end, arrive, locationName, address, opponent, homeAway, notes, repeatUntil` | The team's upcoming events (`?past=1`: past ones), for anyone who sees the team, each with RSVP `counts`, your players' answers (`yours`), and for whoever keeps the schedule every player's `answers`. Its coaches and manager (and a league's admins) `POST` a practice, game, or other event (`title` needed): times in minutes after midnight where it happens, `arrive` at or before the start, `opponent` and `homeAway` for games. `repeatUntil` adds it every week through that date, for a year at most. The team's families, adult players, and coaches are told |
| `PUT`/`DELETE /api/team-events/<id>/` | same as above (not `repeatUntil`) | Change one event (the team is told when its time or place changes), or cancel it: it stays on the schedule, marked `canceled`, and the team is told |
| `PUT /api/team-events/<id>/rsvp/` | `playerId, answer` | A player's family, or an adult player, answers `going`, `maybe`, or `not_going`. Not for canceled or past events |
| `GET`/`POST /api/teams/<id>/media/` | multipart `file, caption` | The team's photos and videos (`media`), for anyone who sees the team: approved ones, plus those waiting for approval to whoever approves (`youApprove`) or added them. The team's players, their families, and its coaches (`youCanAdd`) add one, converted like any upload. Coaches' and the manager's show right away; anyone else's wait, and the coaches and manager (and a league's admins) are told |
| `PUT`/`DELETE /api/team-media/<id>/` | `answer` (`approve` or `decline`) | The team's coaches or manager answer, and whoever added it is told. `DELETE`: whoever added it, or the coaches, take it off |
| `POST /api/sync/` | `cursor, changes` | See `sync/views.py` |

## Youth accounts and login links

Only a coach or parent can add a Youth; nobody can register as one. A coach or parent adds a Youth (first and last name, email, and phone) with `POST /api/auth/youth/`, which needs a connection. The server links the Youth to whoever added them, with the role matching their account type (coach or parent). A Youth's date of birth is required, and only their coaches and parents can change it. Later edits to the Youth can be made by syncing, including offline.

To get the child onto their own device, the parent makes a login link and shares it by email or iMessage.

## Parent invites

A Youth's coach or parent invites a parent or guardian with `parent-invites/`, giving an `email` or a `phone`. A Youth can have invites out to up to 10 addresses at once, and `youth/<id>/parent-invites/` lists them. For an email, the server emails an invite to link their account to the Youth. It asks them to sign up, or to connect their account if they already have one. For a phone, the app texts the returned `message` from the user's own phone. Inviting the same address again replaces the earlier invite, so only the newest link works. If the address is already the confirmed email or phone of someone's account, they also get a `parent_invite` notification (its `parentInvite` is `{id, status, youth, invitedBy}`, with `status` `pending`, `accepted`, `declined`, or `expired`) and can answer it with `parent-invites/<id>/`. Accepting also removes the Youth's other invites to the parent's own email and phone. A Youth who runs their own account gets no new invites; they ask a parent or guardian to link from their account instead. Once the Youth has a parent or guardian, only family can invite them or change the Youth's profile (by syncing, or their photo); a coach's changes are rejected.

The invite link opens `/invite/<token>/`, a page whose button opens the app at `APP_INVITE_URL?token=<token>` (default `everygamehq://invite`). The app calls `parent-invites/info/` to show who invited them, has the parent sign up or log in, then calls `parent-invites/accept/`, which links them to the Youth with the role `parent`. A parent linked this way can see and record for the Youth and make login links for them.

An invite works once, expires after 30 days, and stops working if the Youth's parent email or phone changes. Sending a new one to the same address replaces the old one. The Youth and the person who sent the invite can't accept it.

The link opens `/login/<token>/`, a page whose button opens the app at `APP_LOGIN_URL?token=<token>`. The app then calls `login-links/use/`. Opening the page doesn't use up the link, because message apps open links to show previews. A link works once, expires after 7 days, and making a new one stops the old one from working.

`APP_LOGIN_URL` defaults to `everygamehq://login`, the app's scheme. Expo Go ignores that scheme, so while testing in Expo Go set it to the `exp://` address Expo prints plus `/--/login`. Builds of the app also still open links using the old scheme, `shottracker://`, so links sent before the rename keep working.

## How sync works

Every record has a numeric id the server assigns, an `updatedAt` time, and a `deleted` flag. The phone sends what changed since its last sync along with the `cursor` from that sync. The server saves what the user may change (if two phones edited the same record, the newer edit wins), then returns everything the user can see that changed after the cursor, plus a new cursor.

Stats, practice locations, practice sessions, and drill sessions can be recorded offline. Until one syncs it has no id, so the phone sends it with a `clientId`: a key it makes up, unique among the records that user made. The server saves the `clientId` with the record and sends it back alongside the new id, so the phone can match them up. Sending the same `clientId` again updates the record instead of adding another, so a sync that failed partway can just be sent again. A practice session made offline names its location by `locationClientId` until the location has an id.

Accounts and links can't be made by syncing: they need a connection. Syncing can delete a link, and a parent or guardian can change their link's `relationship` (`parent`, `legal_guardian`, `grandparent`, `older_sibling`, `aunt_uncle`, or `other_family`). Several accounts can be logged in on one phone (say, two kids), and each syncs with its own token.

A stat is `{sport, kind, x, y, outcome, detail}` plus `playerId` and `date`. [`tracker/sports.py`](tracker/sports.py) lists each sport's kinds: whether they have a place on the field (`x`, `y` in that sport's units; basketball is 50 × 94 feet), and their outcomes. Basketball has `shot` (`made`, `madeFoul`, `missed`, `missedFoul`), `free_throw` (`made`, `missed`), and `rebound` (`offensive`, `defensive`, or none). Soccer (multi-sport beta only) has no stats yet, only practice. A drill session is `{drill, sets, date}` for a player (`playerId`, or you if left off): how many sets of one drill they did. The drills, and what a set of each is, are listed in the app's `frontend/src/drills.ts`. Stats, practice locations, and practice sessions have a `sport`, basketball if it's left off; a session's is its location's. Only accounts with the `multisport` beta feature can record other sports or get them back; everyone else only ever sees basketball.

A user can see and record for themselves and for anyone they manage through a `Link`. Links are made when a coach or parent adds a Youth, or when a parent accepts an invite. See [`sync/views.py`](sync/views.py) for the details.
