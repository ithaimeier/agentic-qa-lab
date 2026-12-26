# Exploration run: api

- Model: `gemini-3.5-flash-lite`  
- Seeded faults: none (clean build)  
- Steps: 16, stopped: finished  
- Tokens: 50,374 in, 1,475 out, 3,778 cache reads; cost $0.00; 32.1s

## Findings (0 confirmed of 0 reported)

## Agent summary

Explored the HTTP API directly using api_request:
- GET /api/products returns all products successfully.
- GET /api/products/<id> returns the correct product for valid ids and 404 with error message for unknown ids.
- POST /api/orders validates inputs properly (rejects zero/negative quantities, unknown product IDs, empty items, missing/invalid customer fields such as email, name length, address length, zipCode digits, malformed JSON, non-object bodies) with appropriate 400 status and error details.
- Unsupported methods on /api/orders (GET, PUT, DELETE) return 405.
- POST /api/orders successfully creates an order (201) with correct total computation based on catalogue prices plus 10% tax.
