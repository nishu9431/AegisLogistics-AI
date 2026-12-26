# Phase 9: Backend API

> The API serves a fictional network with **synthetic** stock, demand and roads. Only the weather is real public data.

FastAPI, 25 endpoints. With the server running, http://127.0.0.1:8010/docs lists all of them and lets you try them.

## 1. Start

```bash
docker compose up -d --wait db
echo "API_SECRET=$(openssl rand -hex 32)" >> .env                      # once only
uv run python -m logistics.api.users you@example.com admin             # asks for a password
uv run uvicorn logistics.api.main:app --port 8010
```

There is no default account. The admin can add planners and viewers through the API.

## 2. Endpoints

| Path (after `/api`) | Method | Who | Purpose |
|---|---|---|---|
| `/health` | GET | everyone | Is the service ready? |
| `/auth/login`, `/auth/me` | POST, GET | everyone, logged in | Get a token; who am I? |
| `/meta` | GET | logged in | Sites, units, origin of each dataset |
| `/summary` | GET | logged in | Dashboard numbers |
| `/inventory` | GET | logged in | Stock, days of supply, shortage risk, reorder quantity |
| `/forecasts/{site}/{category}` | GET | logged in | Recent history and 30-day forecast with range |
| `/map`, `/weather` | GET | logged in | Map layers (`/map?plan_id=5` shows one plan, such as the approved one); weather forecast and road risk |
| `/what-if/roads?closed=R1-F2` | GET | logged in | Effect of closing roads |
| `/plans`, `/plans/{id}` | GET | logged in | Three plans; every truck and load |
| `/plans/{id}/decision` | POST | planner | Approve or reject |
| `/recommendations` | GET | logged in | Alerts and advice with evidence |
| `/recommendations/{id}/decision` | POST | planner | Accept or reject |
| `/models`, `/models/comparison`, `/models/planning`, `/models/monitoring` | GET | logged in | Model versions, test results, forecasts against actuals |
| `/jobs/plan` | POST | planner | Calculate new risks, plans and recommendations |
| `/jobs/retrain` | POST | admin | Retrain the demand model, then plan again |
| `/jobs/latest` | GET | logged in | Is the job finished? |
| `/users`, `/users/{id}` | GET, POST, PATCH | admin | Manage accounts |

A planner makes decisions; an admin manages the system but does not approve plans.

## 3. Security

| Risk | Protection |
|---|---|
| Stolen database | Passwords are stored only as Argon2id hashes |
| Password guessing | 5 failed logins per email or 30 per address block login for 15 minutes |
| Finding out who has an account | Unknown email and wrong password give the same answer and do the same work |
| Fake or old token | Signed tokens that end after 8 hours |
| User loses access | Role, active status and password are checked in the database on every request |
| Changed password | Ends all earlier sessions |
| Hidden buttons only | Roles are enforced by the server, not only by the web page |
| Database errors or passwords in replies | Error messages leave out technical details and submitted values |

## 4. Decisions

- Only one plan per day can be approved. The plans are locked during the check: when two planners approved two
  plans at the same moment on the real server, one succeeded and the other was refused.
- Each decision stores who made it and when, and cannot be changed afterwards.
- Accounts are switched off, never deleted, so past decisions keep their author.
- Approval records a decision. **Nothing is sent automatically**, and approval does not change stock or create shipments.

## 5. Monitoring

`/models/monitoring` compares past forecasts for 1 to 7 days ahead with what was issued, from July to December 2025.
It raises an alert when the newest month's error is more than 25% above the earlier average.

One alert is active: **fuel error was 15.6% in December, against 12.1% on average before.** Monthly errors were
11.0, 7.5, 10.1, 13.3, 18.8 and 15.6%. Error rose in the cold months; the cause has not been studied.
The 25% limit is a simple choice, not a statistical test.

## 6. Tests

20 API tests (70 Python tests in total). They run in a database transaction that is always rolled back.

- One test reads the API's own endpoint list and checks that each needs a login, so a new endpoint cannot be forgotten.
- Every reply has an exact type, from which the web interface generates its own. A test compares each larger reply with
  the raw data, so no field can be lost.
- Others cover roles, bad tokens, blocked logins, single approval and job failures.
- On the real server, each read endpoint answered in under 40 ms (one user, one laptop; not a load test).

## 7. Limits

- Run **one** server process: failed logins and job status are kept in memory and are lost on restart.
- Tokens travel over plain HTTP on the local machine. Use HTTPS before any public deployment.
- Logging out means deleting the token in the browser; the token itself stays valid until it ends.
- Data import (planned for admins) is only available from the terminal: `logistics.data.load`.
- Monitoring checks stored forecasts of the tested model. It needs new daily records to follow the live model.
