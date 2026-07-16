# Campus Lost & Found Tracker

Lost-and-found workflow for a campus community, built with Flask, server-rendered HTML, and MongoDB.

## What This Version Adds
- Public landing page plus cleaner login and signup flow
- Richer lost/found report fields: color, brand, distinctive features, reward note, admin storage location
- Better report management: edit report, reopen report, mark returned
- Smarter matching with stored reasons and notifications
- Claim workflow for found items with proof of ownership and optional linked lost report
- Admin console for claim review, stored-item visibility, and high-confidence matches
- Cleaner templates and CSS that are easier to customize

## Stack
- Backend: Flask
- Frontend: Jinja templates + HTML + CSS
- Database: MongoDB with PyMongo
- Auth: Session authentication + Werkzeug password hashing

## Project Layout
```text
.
├── backend
│   ├── app.py
│   ├── seed.py
│   ├── requirements.txt
│   ├── .env.example
│   ├── static/
│   └── templates/
├── docs
│   ├── API.md
│   ├── ARCHITECTURE.md
│   └── DEPLOYMENT.md
├── .gitignore
└── README.md
```

## Local Setup
1. Go to the backend folder:
   - `cd backend`
2. Create a virtual environment and install dependencies:
   - `python -m venv .venv`
   - `source .venv/bin/activate`
   - `pip install -r requirements.txt`
3. Copy the environment file:
   - `cp .env.example .env`
4. Start MongoDB locally.
5. Run the application:
   - `python app.py`
6. Open `http://127.0.0.1:5000`

## Seed Demo Data
- `cd backend`
- `python seed.py`

Demo accounts:
- Admin: `admin@campus.local` / `Admin@123`
- Student: `student@campus.local` / `Student@123`
- Staff: `staff@campus.local` / `Staff@1234`

## Main Pages
- `/` public landing page
- `/dashboard` personalized user dashboard
- `/my-items` reports created by the current user
- `/search` filterable search for lost and found reports
- `/item/<item_id>` detailed report view with matches and claim workflow
- `/admin` admin review dashboard

## Notes For Customization
- Most backend logic lives in [backend/app.py](backend/app.py) and is documented with function docstrings and block comments.
- All HTML views live in [backend/templates](backend/templates).
- Shared styling lives in [backend/static/style.css](backend/static/style.css).
- This folder is not currently initialized as a Git repository, so run `git init` before your first commit if needed.
