# Architecture

## Overview
The project is a traditional Flask application with server-rendered HTML templates and a MongoDB database. The backend owns authentication, report workflows, claim review, and match scoring.

## Core Collections
- `users`: authentication and role data
- `items`: lost and found reports
- `claims`: ownership claims on found reports
- `matches`: scored lost/found candidate pairs
- `notifications`: in-app alerts shown on the dashboard

## Backend Structure
- [backend/app.py](../backend/app.py) contains:
  - app configuration
  - MongoDB collection setup and indexes
  - authentication decorators
  - validation helpers
  - match scoring logic
  - report, search, claim, and admin routes
- [backend/seed.py](../backend/seed.py) creates a local demo dataset.

## UI Structure
- Templates live in [backend/templates](../backend/templates).
- Shared styling lives in [backend/static/style.css](../backend/static/style.css).
- The UI stays server-rendered and intentionally simple to customize without JavaScript build tooling.

## Matching Flow
1. A user creates or edits a lost/found report.
2. The app recalculates matches for that report.
3. Matches are scored using title, description, category, location, color, brand, distinctive features, and date proximity.
4. Strong matches are stored in the `matches` collection and surfaced on dashboards and detail pages.

## Claim Flow
1. A user opens a found report and submits a claim.
2. The claim can optionally link one of the user's own lost reports.
3. The found item moves into `claimed` status while pending claims exist.
4. An admin approves or rejects the claim.
5. Approval resolves the found report and, when linked, also resolves the claimant's lost report.
