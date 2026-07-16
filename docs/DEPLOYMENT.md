# Deployment Guide

## Recommended Setup
- App hosting: Render, Railway, or any Python host that supports Flask
- Database: MongoDB Atlas

## Environment Variables
Use [backend/.env.example](../backend/.env.example) as the starting point.

Required variables:
- `SECRET_KEY`
- `MONGODB_URI`
- `MONGODB_DB`
- `PORT`

Optional variable:
- `FLASK_ENV`

## Deployment Steps
1. Deploy the `backend/` folder as the application root.
2. Install dependencies with:
   - `pip install -r requirements.txt`
3. Start the server with:
   - `python app.py`
4. Point the app at a MongoDB Atlas database.

## Post-Deploy Checklist
- The landing page loads.
- Signup and login work.
- Lost and found reports can be created.
- Search filters return expected data.
- Match suggestions appear on item detail pages.
- Claims can be submitted and reviewed.
- Admin dashboard opens for admin users.
