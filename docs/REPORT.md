# Mika — project report

**Module 2 · Django · team task tracker**

Mika is a week-timeline task board for small student teams. Instead of a flat
to-do list, every task is placed at the hour it happens, Monday to Friday, so a
team can see at a glance who is busy, what overlaps, and how far the week has
progressed.

---

## 1. The problem

Student teams plan work in group chats. The plan is a list of messages, so it is
impossible to see:

- **when** something happens, and whether two people are booked at once;
- **who** is doing it, because names scroll away;
- **how much is actually done**, because "done" is a message, not a state.

A calendar solves the first problem but not the second or third. Mika combines
all three on one screen: a time grid, a colour per work stream, assignee
avatars on the card, and a derived progress panel.

## 2. Users and roles

| Role | Can do |
|---|---|
| Visitor | Create an account, verify it by email |
| Member | See and edit every task in the projects they joined |
| Owner | Everything a member can, plus rename/delete the project and remove members |
| Superuser | Manage disciplines and users in Django admin; see the design styleguide |

Accounts are created by open signup, but a project is joined with an 8-character
invite code, so a project is never public by accident.

## 3. Features

**Accounts and security**

- Signup with username, email and password.
- reCAPTCHA v2 on the signup form, a honeypot field, and an IP rate limit.
- Email verification: a 6-character one-time code, valid 10 minutes, 5 attempts,
  60-second resend cooldown, stored hashed.
- Unverified accounts are inactive; trying to log in sends a new code.
- Normal Django sessions and password hashing. No custom auth tables.

**Projects**

- Create a project (you become owner, and a `Membership` row is always created),
  join with an invite code.
- Member list with roles; the owner can remove members but not themselves.
- Removing a member clears their assignments on that project's tasks, atomically.
- Projects created in Django admin automatically gain an owner membership.
- Owner-only delete, behind a confirmation page.

**The board**

- Monday–Friday grid, 08:00–18:00, 30-minute snap.
- Tasks positioned at their real time, coloured by discipline.
- Overlapping tasks split the column side by side (see §5).
- Week navigation with `?week=YYYY-MM-DD`; a "Today" shortcut.
- Progress panel: overall percentage on a radial gauge, one ring per discipline,
  member avatars.

**Tasks**

- Create, edit, delete. Title, description, discipline, status, date, start/end
  time, multiple assignees.
- Server-side validation: weekdays only, end after start, times on the half hour.
- Four statuses with weights: to do 0, in progress 40, in review 75, done 100.

**Admin and extras**

- Django admin for disciplines, projects, memberships, tasks and OTP rows.
- A `/_styleguide/` page rendering every token and component (staff only).
- `seed_demo` management command: 5 users, 1 project, 15 tasks in the current
  week; `--reset` rebuilds the demo week without duplicating it.

## 4. Data model

```mermaid
erDiagram
    USER ||--o{ MEMBERSHIP : joins
    USER ||--o{ PROJECT : owns
    USER ||--o{ TASK : "is assigned"
    USER ||--o{ EMAIL_OTP : verifies
    PROJECT ||--o{ MEMBERSHIP : has
    PROJECT ||--o{ TASK : contains
    DISCIPLINE ||--o{ TASK : classifies

    USER {
        int id PK
        string username
        string email
        bool is_active "false until code entered"
    }
    PROJECT {
        int id PK
        string name
        string invite_code "8 chars, unique"
        int owner_id FK
    }
    MEMBERSHIP {
        int id PK
        int project_id FK
        int user_id FK
        string role "owner or member"
    }
    DISCIPLINE {
        int id PK
        string name
        string slug
        string color "palette token"
        int position
    }
    TASK {
        int id PK
        int project_id FK
        int discipline_id FK
        string title
        text description
        string status
        date date
        time start_time
        time end_time
        int created_by_id FK
    }
    EMAIL_OTP {
        int id PK
        int user_id FK
        string code_hash
        string purpose
        datetime expires_at
        int attempts
        datetime consumed_at
    }
```

Notes on the design:

- `Membership` is an explicit through model, not a `ManyToManyField`, because it
  carries a role and a join date. A unique constraint prevents duplicates.
- **Owner always has a membership.** `get_project()` filters on
  `memberships__user=user`, not `Project.owner`, so an invariant is needed: the
  app creates it, `ProjectAdmin.save_related` creates it, a data migration
  backfills it. `Project.remove_member()` clears assignees when removing a member.
- `Discipline` uses `on_delete=PROTECT`: deleting a colour that tasks depend on
  is refused rather than silently destroying tasks.
- Progress is **not** a column. It is computed from task statuses, so it can
  never disagree with the board.
- `EmailOTP.code_hash` stores a password-hash of the code, never the code.

## 5. The layout algorithm

The interesting part of the project, in `tasks/layout.py`. It has no Django
imports and is unit-tested on its own.

1. Tasks for one day are sorted by start time.
2. Walking the sorted list, a task joins the current **cluster** if it starts
   before the cluster's latest end time; otherwise it opens a new cluster.
   Touching tasks (`09:00–10:00`, `10:00–11:00`) do **not** overlap.
3. Inside a cluster, each task takes the first column whose last task ends at or
   before it starts (a greedy graph colouring).
4. A task's `left` is `column / column_count`, its `width` is `1 / column_count`.
5. Top and height come from the time, at 1 hour = 10% of the grid.

Cards below a height threshold switch to compact and then tiny variants, so a
30-minute task still shows a readable title, time and avatar.

## 6. Security decisions

| Decision | Why |
|---|---|
| Password stored by Django from the start, account inactive | Nothing sensitive waits in the session between signup and verification |
| OTP stored hashed, with expiry, attempts and consumption | A database leak does not hand over working codes; guessing is bounded |
| Attempts counted in the database, not the session | Clearing cookies does not reset the lockout |
| reCAPTCHA secret and SMTP credentials in `.env` | Never committed; `.env.example` documents the keys |
| Google's public test keys as the default | The widget works out of the box with no secret in the repo |
| Honeypot + IP rate limit on signup | Cheap protection that works even if Google is unreachable |
| Project access always filtered by membership | `get_project()` returns 404 for non-members, not 403 — no existence leak |
| Owner-only actions checked server-side | Hiding a button is not a permission |
| CSRF tokens on every form | Django default, no form is exempt |

Known trade-offs, stated honestly:

- If Google is unreachable, signup is **allowed** rather than blocked. A school
  network should not make the demo impossible.
- The rate limit uses Django's local-memory cache, so it resets on restart and is
  per-process. Adequate for a single-user demo, not for production.
- `DEBUG=True` and a fallback `SECRET_KEY` are development defaults.

## 7. Testing

```bash
python manage.py test
```

**55 tests, all passing.** They cover:

- `tasks/layout.py`: single task, touching tasks, three-way overlap, clipping,
  minimum height, hour marks.
- `Task` validation: weekend rejected, end before start rejected, status weights.
- Request flow: signup creates an inactive user, verify activates and logs in,
  code single use, expiry, five-attempt lockout, resend cooldown, unverified
  login redirect, reCAPTCHA rejection and kill switch, honeypot rejection.
- Projects: owner assignment, invite codes (case-insensitive), permission walls,
  **admin-created projects gain an owner membership**, **removing a member
  clears their task assignments**, and removing the owner is refused.
- Board rendering and derived progress.

The suite disables reCAPTCHA with `override_settings`, so it never touches the
network.

## 8. What I would do next

- Password reset by email (the same OTP machinery, a different purpose value).
- A per-member workload view — the data is already there.
- Drag to move a task on the grid; deliberately cut because it needs JavaScript
  and the project's constraint was to avoid it.
- Move the rate limit to a shared cache before any real deployment.

## 9. Running it

See `README.md`. In short:

```bash
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

Demo logins are `piter` / `mika12345` (owner, superuser) and `sara`, `ahmed`,
`mei`, `tun` with the same password.
