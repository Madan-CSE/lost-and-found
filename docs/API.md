# Routes Documentation

Base URL: `http://127.0.0.1:5000`

## Public Pages
- `GET /`

## Authentication
- `GET/POST /signup`
- `GET/POST /login`
- `GET /logout`

## User Pages
- `GET /dashboard`
- `GET /my-items`
- `GET/POST /report/lost`
- `GET/POST /report/found`
- `GET/POST /item/<item_id>/edit`
- `POST /item/<item_id>/status`
- `GET /search?q=&category=&type=&status=&location=&color=&handed_to_admin=&mine=&sort=`
- `GET /item/<item_id>`
- `POST /claim/<item_id>`
- `POST /claim/<claim_id>/withdraw`
- `GET /my-claims`
- `POST /notifications/read-all`

## Admin Pages
- `GET /admin`
- `POST /admin/claims/<claim_id>` with `decision=approved|rejected`

## Important Item Fields
- `type`: `lost` or `found`
- `status`: `open`, `claimed`, `resolved`
- `title`
- `category`
- `description`
- `location_text`
- `date_time`
- `color`
- `brand`
- `distinctive_features`
- `contact_visible`
- `contact_info`
- `reward_note`
- `handed_to_admin`
- `storage_location`

## Important Claim Fields
- `item_id`
- `claimant_id`
- `linked_lost_item_id`
- `evidence`
- `preferred_contact`
- `meeting_preference`
- `status`
- `review_note`
