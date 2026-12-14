Feature: Checkout validation
  A customer who mistypes their details is told what to fix before paying,
  and no order is placed.

  Background:
    Given a cart with "Smart Watch"
    And the checkout form filled with valid details

  Scenario Outline: An invalid <field> is rejected with a message
    When the customer changes "<field>" to "<value>"
    And tries to pay
    Then the message "<message>" is shown
    And the customer stays on checkout

    Examples:
      | field       | value         | message                        |
      | Email       | dana.example  | Invalid email address          |
      | Full Name   | Al            | Name must be at least 3 characters |
      | Address     | 12            | Address is required            |
      | City        | X             | City is required               |
      | ZIP Code    |               | Invalid ZIP code               |
      | ZIP Code    | 1234          | Invalid ZIP code               |
      | Card Number | 4242          | Invalid card number            |
      | Expiry Date | 1229          | Invalid expiry (MM/YY)         |
      | CVC         | 12            | Invalid CVC                    |

  Scenario: Valid details place the order
    When the customer tries to pay
    Then the order is confirmed
