Setup
  Start the app first:

  source .venv/bin/activate
  .venv/bin/uvicorn app.main:app --reload

  Base URL:

  - http://127.0.0.1:8000

  In Postman, create an environment:

  - base_url = http://127.0.0.1:8000
  - access_token = empty
  - refresh_token = empty

  1. Health Check
  Request:

  - GET {{base_url}}/health

  Expected response:

  {
    "status": "ok"
  }

  2. Login
  Request:

  - POST {{base_url}}/api/auth/login
  - Header: Content-Type: application/json

  Body:

  {
    "email": "admin@test.com",
    "password": "Password123!"
  }

  Expected response:

  {
    "access_token": "...",
    "refresh_token": "...",
    "token_type": "bearer"
  }

  In Postman, copy:

  - access_token into environment variable access_token
  - refresh_token into environment variable refresh_token

  Or use this in the Tests tab:

  const data = pm.response.json();
  pm.environment.set("access_token", data.access_token);
  pm.environment.set("refresh_token", data.refresh_token);

  3. Public Store Search by Coordinates
  Request:

  - POST {{base_url}}/api/stores/search
  - Header: Content-Type: application/json

  Body:

  {
    "latitude": 41.8781,
    "longitude": -87.6298,
    "radius_miles": 10,
    "services": ["pickup"],
    "store_types": ["regular", "flagship"],
    "open_now": false
  }

  Expected response shape:

  {
    "stores": [
      {
        "store_id": "S0001",
        "name": "Chicago Store",
        "store_type": "regular",
        "status": "active",
        "latitude": 41.88,
        "longitude": -87.63,
        "address_street": "100 Main St",
        "address_city": "Chicago",
        "address_state": "IL",
        "address_postal_code": "60601",
        "address_country": "USA",
        "phone": "312-555-0100",
        "services": ["pickup", "pharmacy"],
        "hours": {
          "mon": "08:00-20:00",
          "tue": "08:00-20:00",
          "wed": "08:00-20:00",
          "thu": "08:00-20:00",
          "fri": "08:00-20:00",
          "sat": "09:00-18:00",
          "sun": "closed"
        },
        "distance_miles": 1.25,
        "is_open_now": true
      }
    ],
    "metadata": {
      "search_latitude": 41.8781,
      "search_longitude": -87.6298,
      "radius_miles": 10,
      "services": ["pickup"],
      "store_types": ["regular", "flagship"],
      "open_now": false,
      "result_count": 1
    }
  }

  4. Public Store Search by ZIP
  Request:

  - POST {{base_url}}/api/stores/search
  - Header: Content-Type: application/json

  Body:

  {
    "postal_code": "60601",
    "radius_miles": 10
  }

  5. Create Store
  Request:

  - POST {{base_url}}/api/admin/stores/
  - Headers:
      - Content-Type: application/json
      - Authorization: Bearer {{access_token}}

  Body:

  {
    "store_id": "S2001",
    "name": "North Store",
    "store_type": "regular",
    "status": "active",
    "latitude": 41.9001,
    "longitude": -87.6501,
    "address_street": "100 Main St",
    "address_city": "Chicago",
    "address_state": "IL",
    "address_postal_code": "60601",
    "address_country": "USA",
    "phone": "312-555-0100",
    "services": ["pickup", "pharmacy"],
    "hours": {
      "mon": "08:00-20:00",
      "tue": "08:00-20:00",
      "wed": "08:00-20:00",
      "thu": "08:00-20:00",
      "fri": "08:00-20:00",
      "sat": "09:00-18:00",
      "sun": "closed"
    }
  }

  6. List Stores
  Request:

  - GET {{base_url}}/api/admin/stores/
  - Header: Authorization: Bearer {{access_token}}

  7. Update Store
  Request:

  - PATCH {{base_url}}/api/admin/stores/S2001
  - Headers:
      - Content-Type: application/json
      - Authorization: Bearer {{access_token}}

  Body:

  {
    "phone": "312-555-9999",
    "services": ["pickup"],
    "status": "temporarily_closed"
  }

  8. Deactivate Store
  Request:

  - DELETE {{base_url}}/api/admin/stores/S2001
  - Header: Authorization: Bearer {{access_token}}

  Expected response:

  {
    "message": "Store deactivated"
  }

  9. Import CSV
  Request:

  - POST {{base_url}}/api/admin/stores/import
  - Header: Authorization: Bearer {{access_token}}
  - Body type: form-data
  - Key:
      - file as type File
      - choose stores_50.csv

  Expected response shape:

  {
    "total_rows": 50,
    "created": 50,
    "updated": 0,
    "failed": 0,
    "errors": []
  }

  10. Create User
  Request:

  - POST {{base_url}}/api/admin/users/
  - Headers:
      - Content-Type: application/json
      - Authorization: Bearer {{access_token}}

  Body:

  {
    "email": "new.user@test.com",
    "password": "Password123!",
    "role": "viewer"
  }

  11. List Users
  Request:

  - GET {{base_url}}/api/admin/users/
  - Header: Authorization: Bearer {{access_token}}

  12. Update User
  Request:

  - PUT {{base_url}}/api/admin/users/UADMIN01
  - Headers:
      - Content-Type: application/json
      - Authorization: Bearer {{access_token}}

  Body:

  {
    "role": "admin",
    "is_active": true
  }

  Use a real user_id returned by list users.

  13. Logout
  Request:

  - POST {{base_url}}/api/auth/logout
  - Headers:
      - Content-Type: application/json

  Body:

  {
    "refresh_token": "{{refresh_token}}"
  }

  Common Postman mistakes

  - Missing Bearer  before the token
  - Using x-www-form-urlencoded instead of raw JSON
  - Using raw JSON for CSV import instead of form-data
  - Sending both postal_code and latitude in the same search request
  - Forgetting to save access_token after login