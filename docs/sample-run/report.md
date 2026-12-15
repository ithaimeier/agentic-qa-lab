# Exploration run: cart

- Model: `gemini-3.5-flash-lite`  
- Seeded faults: cart-subtotal-qty3  
- Steps: 27, stopped: finished  
- Tokens: 74,286 in, 1,156 out, 49,046 cache reads; cost $0.00; 26.4s

## Findings (1 confirmed of 1 reported)

### F1: Cart quantity increase calculation bug

✅ confirmed · major · calculation

Steps:
1. Navigate to home page
2. Add Wireless Headphones, Smart Watch, and Laptop Backpack to cart
3. Go to cart
4. Click '+' twice on Wireless Headphones to increase quantity to 3

- Expected: Line total for 3 units of $99.99 should be $299.97, and Subtotal ($599.95), Tax ($60.00), and Total ($659.95) should reflect the updated quantities correctly.
- Actual: When increasing quantity of Wireless Headphones to 3, the line total displays $199.98 (which is 2 * 99.99), and Subtotal, Tax, and Total do not update correctly ($499.96, $50.00, $549.96 instead of $599.95, $60.00, $659.95).
- Verifier: The replayed actions show that for 3 units of Wireless Headphones ($99.99 each), the line total is incorrectly displayed as $199.98 (which is 2 * 99.99) instead of $299.97, and the Order Summary shows Subtotal $499.96, Tax $50.00, and Total $549.96 instead of the expected $599.95, $60.00, and $659.95.

## Agent summary

Explored the shopping cart thoroughly. Added several different products, tested changing quantities (including increasing up to 3 and decreasing down to zero which successfully removes the item), tested removing items when multiple were present, and verified the calculations and header badge amounts. Identified and reported a calculation/state bug when increasing quantity to 3.
