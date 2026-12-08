# EveryGameHQ

A home for youth sports, from one player's practice to a whole league.

- **The phone app** is a shot tracker. Tap where each shot was taken, made or missed, and see stats, heat maps, and practice charts over time. It works offline.
- **The website** is for parents, coaches, players, and league admins. Parents add their children and see their progress. Coaches set their hours and run events people sign up for. Teams keep a roster, a schedule with RSVPs, and photos. Leagues run seasons, divisions, and placing players on teams.

Kids' accounts are run with their parents: a parent answers a child's friend requests and photo tags, and okays a new profile picture.

## What's in here

| Folder | What it is |
|---|---|
| [`frontend/`](frontend/) | One Expo / React Native codebase that is both products: the shot tracker on phones, and the website in a browser ([`src/website/`](frontend/src/website/)). |
| [`backend/`](backend/) | The Django REST Framework API that stores everything. Its [README](backend/README.md) lists every endpoint. |
| [`render.yaml`](render.yaml) | How the API, its Postgres database, and the website are deployed on Render. |
| [`docs/`](docs/) | Notes, terminology, and ideas. |

## Getting started

You'll need [uv](https://docs.astral.sh/uv/) (it installs Python 3.15 for you) and Node.js.

**1. Start the API**

```sh
cd backend
uv run manage.py migrate
uv run manage.py seed_test_users          # test accounts: coach, parent, grandparent, youth, and player
uv run manage.py runserver 0.0.0.0:8000   # 0.0.0.0 so your phone can reach it over Wi-Fi
```

**2. Start the website or the app**

```sh
cd frontend
npm install
npm run web          # the website, on http://localhost:8081
npx expo start       # the phone app: scan the QR code with Expo Go
```

The website logs you in as the test coach. The yellow bar at the top switches between the test accounts. Every test account logs in with the code `000000`.

Nothing else needs setting up to run locally. With no database configured, the API uses SQLite. Login codes that would be emailed or texted are printed in the `runserver` terminal instead.

## Checking your work

```sh
cd backend && uv run manage.py test     # backend tests
cd frontend && npm run typecheck        # TypeScript
```

## Deploying

Everything deploys to Render from [`render.yaml`](render.yaml): in Render, choose **New > Blueprint** and pick this repository. [backend/README.md](backend/README.md#deploy-to-render) explains the settings it asks for, including email (Resend), texts (Twilio), and storage for photos and videos (any S3-compatible bucket, like Cloudflare R2).

## Learn more

- [backend/README.md](backend/README.md): the API, its apps, and every endpoint.
- [CLAUDE.md](CLAUDE.md): how the pieces fit together (accounts and permissions, syncing, teams and leagues) and the project's conventions.
