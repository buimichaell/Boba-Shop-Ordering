# API reference

Base URL: `http://127.0.0.1:5000/api/v1`.
JSON request bodies require `Content-Type: application/json`.
Protected endpoints use `Authorization: Bearer <access_token>`.

## Endpoints

| Method | Path | Access | Success |
| --- | --- | --- | --- |
| GET | /menu | Public | 200 |
| GET | /menu/options | Public | 200 |
| GET | /menu/<item_id> | Public | 200 |
| POST | /menu | Admin | 201 and Location |
| PATCH | /menu/<item_id> | Admin | 200 |
| DELETE | /menu/<item_id> | Admin | 204, empty body |
| POST | /orders | Customer | 201 and Location |
| GET | /orders | Customer's own orders; admin sees all | 200 |
| GET | /orders/<order_id> | Owner or admin | 200 |
| PATCH | /orders/<order_id>/status | Owner cancellation or admin | 200 |
| GET | /health | Public, existing local diagnostic | 200 |
| GET | /db-test | Public, existing local DB diagnostic | 200 |

The [Postman collection](boba.postman_collection.json) has a request for every
method/path above. Diagnostic routes predate this contribution and are not
a substitute for testing actual business endpoints.

## Response and error format

Reads/updates and creation responses use `{"data": ...}`.
Lists also return `pagination` with `page`, `per_page`, `total`, and
`total_pages`. Money is serialized as strings such as `"5.75"`.

Errors use the teammate's centralized format:

```json
{"code": "INVALID_FIELD", "message": "quantity must be a positive integer.", "details": {"field": "quantity"}}
```

| Status | Meaning |
| --- | --- |
| 400 | Malformed JSON |
| 401 | Missing/invalid/expired token, invalid identity, or missing account |
| 403 | Insufficient role or another customer's order |
| 404 | Unknown URL, menu item, customization, or order |
| 405 | Unsupported method, preserving Allow |
| 409 | Duplicate menu name or invalid order lifecycle change |
| 415 | Non-JSON content type for a JSON endpoint |
| 422 | Invalid fields, selections, unavailable catalog item, or schema-range limit |
| 500 | Unexpected internal/database failure, with a safe generic response |
| 503 | JWT signing configuration missing for an authenticated request |

JWT error code strings currently use lowercase `unauthorized`; HTTP/service
errors use their existing uppercase codes. The envelope remains consistent.
An unavailable database uses centralized 500 handling; no database-specific
503 guarantee is made.

## Menu browsing and writes

`page` defaults to 1 and `per_page` to 20, with a maximum of 100.
Menu browsing accepts name search `q` (1-100 characters) and
`available=true|false|all` (default true). Choices support
`type=size|sweetness|ice|topping` and the same pagination.

Creation requires a nonblank `name` of at most 100 characters and `price`
from 0 through 9999.99 with at most two decimal places. Optional fields:
`description` (text up to 255 characters, or null) and boolean `is_available`.

```json
{"name": "Demo Floral Milk Tea", "description": "Student example", "price": "6.25"}
```

PATCH accepts a nonempty subset of those fields and rejects unknown fields.
DELETE sets is_available=false rather than removing historical foreign-key
references. The item remains accessible by ID and with available=all.
An administrator can restore availability using PATCH.

## Checkout

Use actual IDs from menu/options browsing. A minimal valid order has no
customizations:

```json
{"items": [{"menu_item_id": 1, "quantity": 1}]}
```

A customized order:

```json
{"items": [{"menu_item_id": 1, "quantity": 2, "customization_ids": [2, 5, 9, 12]}]}
```

Example IDs are illustrative. Check them in your own database. The services
allow customizations to be omitted, reject repeated IDs, and permit at most
one choice of each of size, sweetness and ice. Multiple distinct toppings
are supported. The earlier requirement to select all three single-choice
types is not enforced by this shared service.

The server uses the authenticated customer ID. It ignores client-provided
prices, totals, initial status and ownership fields when normalizing checkout.
Only customers may place orders, including when an admin token is otherwise valid.

The shared services calculate a drink's unit price from the menu plus selected
extras, multiply by quantity, and sum all item subtotals using Decimal rounding.
Item quantities/IDs and money must fit the schema's numeric limits.

The checkout service requires a clean connection, validates the current account,
takes shared locks on selected catalog rows, and saves the complete order in
one transaction. Failure rolls back parent and child rows. No prior auth SELECT
is run on its connection by the POST adapter.

Creation returns the service's result. Item responses contain `name`,
`unit_price`, `subtotal` and selected customizations with `extra_price`.
The detail route adds `created_at` from MySQL. Stored prices are snapshots,
but names/type labels come from current catalog records. Timestamp strings
reflect the database session timezone and do not promise UTC conversion.

Repeating a successful POST creates another order. Idempotency, payment
collection and ingredient inventory reservations are outside this version.

## Order history and status

Order lists accept page/per_page and an optional valid `status`.
Customers always see only their own orders. Admins may list all orders.

Send `{"status": "preparing"}` to the status endpoint. The shared service allows:

- Pending to preparing or cancelled.
- Preparing to ready or cancelled.
- Ready to completed.
- Repeating the current status as a no-op.

Completed/cancelled orders cannot reopen. Customer authorization further limits
changes to cancellation of their own pending orders (repeat cancellation is
allowed). Administrators control other allowed transitions. Updates lock the
order row to serialize conflicting concurrent changes.

## Authentication integration

Registration/login routes remain unimplemented. Obtain a customer/admin token
through the development helper described in the README until that teammate's
HTTP endpoints are available. JWT subject must be the user ID as a string.
Protected requests check the current account/role in MySQL; they do not trust
a role supplied in a token claim. The route adapters preserve an existing
JWTManager and its callbacks when the authentication teammate registers one.
