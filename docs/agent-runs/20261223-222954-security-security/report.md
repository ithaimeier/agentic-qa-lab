# Exploration run: security (security persona)

- Model: `gemini-3.5-flash-lite`  
- Seeded faults: orders-trust-client-price  
- Steps: 40, stopped: finished  
- Tokens: 101,225 in, 2,654 out, 135,062 cache reads; cost $0.00; 144.5s

## Findings (2 confirmed of 2 reported)

### F1: Server trusts client-supplied product prices and order totals in POST /api/orders

✅ confirmed · critical · functional

Steps:
1. Send a POST request to /api/orders with items containing a tampered 'price' or total, and custom 'total'/'subtotal' at root, e.g. {"items": [{"productId": "prod-1", "quantity": 1, "price": 0.01}], "customer": {"fullName": "Test", "email": "a@b.com", "address": "123 St", "city": "City", "zipCode": "12345", "cardNumber": "1234567812345678", "cardExpiry": "12/25", "cardCvc": "123"}, "total": 0.01}
2. Observe that the server accepts the tampered price and returns HTTP 201 with the manipulated total.

- Expected: The server should calculate prices and totals strictly from the internal product catalog regardless of client-supplied price or total overrides.
- Actual: The server accepted a client-supplied price and subtotal/total of $0.01 for prod-1 (catalog price $99.99), returning HTTP 201 with total $0.01.
- Verifier: The replayed API request with a client-supplied price and total of 0.01 for prod-1 successfully returned HTTP 201 with subtotal and total set to 0.01, confirming the server trusts client-supplied pricing overrides.

### F2: Cross-Site Scripting (XSS) via URL query parameters on order confirmation page

✅ confirmed · critical · functional

Steps:
1. Navigate to /success?order=TEST-ORD&total=100.00&name=%3Cimg%20src=x%20onerror=%22console.log(%27qa-xss-canary%27)%22%3E
2. Observe that the script executes (or 'qa-xss-canary' log/signal fires, or unescaped HTML tag renders and executes).

- Expected: URL query parameters rendered on the confirmation page must be properly HTML-escaped to prevent execution of injected scripts.
- Actual: Navigating to the confirmation page with raw HTML/JS injected via the `name` URL parameter (`/success?order=TEST-ORD&total=100.00&name=<img src=x onerror="console.log('qa-xss-canary')">`) causes the browser to evaluate the unescaped script, triggering the canary script execution (Cross-Site Scripting).
- Verifier: The browser successfully navigated to the order confirmation page with the injected HTML/JS in the name query parameter, and the final page state shows unescaped HTML rendered inside the paragraph ('Thank you, <img src=x onerror="console.log('qa-xss-canary')">!'), confirming the XSS vulnerability.

## Agent summary

Probed the order flow as an attacker:
1. Tested POST /api/orders tamperings (client-supplied item prices and order subtotals/totals are blindly trusted by the server, allowing price manipulation/fraud).
2. Tested handling of unknown product IDs and out-of-range/negative/decimal quantities (correctly rejected with 400 validation errors).
3. Tested markup/script injection in checkout form fields and confirmation page URL parameters (discovered that URL parameters rendered on the order confirmation page are unescaped and vulnerable to XSS).
