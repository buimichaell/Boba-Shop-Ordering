# API guide

All paths use the `/api/v1` prefix. Send JSON as `Content-Type: application/json`. Successful resource responses use a `data` field. List responses also include `pagination` with `page`, `per_page`, `total`, and `total_pages`. List endpoints default to page 1 and 20 rows. Menu and order errors return an `error` object with `code` and `message`.

| Method and path | Access | Behavior |
| --- | --- | --- |
| POST `/auth/register` | Public | Create a customer account with `name`, `email`, and `password` |
| POST `/auth/login` | Public | Exchange `email` and `password` for an access token |
| GET `/health` | Public | App liveness |
| GET `/db-test` | Public | Development database connectivity check |
| GET `/menu` | Public | Browse drinks. Use `q`, `available=true/false/all`, `page`, or `per_page` |
| GET `/menu/<id>` | Public | Retrieve one drink |
| GET `/menu/options` | Public | Browse available options. Filter by `type` and paginate |
| POST `/menu` | Admin | Create a drink using `name` and `price`, with optional `description` and `is_available` |
| PATCH `/menu/<id>` | Admin | Change supplied drink fields |
| DELETE `/menu/<id>` | Admin | Mark the drink unavailable |
| GET `/customizations` | Admin | List catalog options, including disabled options. Filter by `type` or `available` |
| POST `/customizations` | Admin | Create an option with `name` and `type`, plus optional `extra_price` and `is_available` |
| PATCH `/customizations/<id>` | Admin | Edit an option or change its availability |
| DELETE `/customizations/<id>` | Admin | Mark the option unavailable |
| POST `/orders` | Signed in | Place an order for the caller |
| GET `/orders` | Signed in | List own orders, or all orders for staff. Filter by `status` and paginate |
| GET `/orders/<id>` | Owner or admin | Read the order with its drink lines and customizations |
| PATCH `/orders/<id>/status` | Owner or admin | Update status within the role's allowed transitions |

## Sign up and log in

Register with `POST /api/v1/auth/register`. Provide a name, email, and password of at least eight characters. A public registration always creates a customer. For development, provision a staff role in your local database and log in through the same endpoint.

Send your email and password to `POST /api/v1/auth/login`. Take `data.access_token` from the response and send it as `Authorization: Bearer <token>` on protected requests. Permissions come from the user's current database role.

## From menu to completed order

1. Browse `GET /api/v1/menu` to choose an available drink.
2. Find IDs through `GET /api/v1/menu/options`. Leave customizations out for a plain drink, or pick at most one size, one sweetness level, one ice level, and five distinct toppings per drink line.
3. Send `POST /api/v1/orders` with your bearer token and a JSON body like the example below. Replace IDs with values returned by your catalog. An order accepts 1–20 lines and each line accepts a quantity of 1–20.
4. Expect `201 Created` and a `Location` header for the new order. Read that URL to retrieve the saved order and current status.

```json
{
  "items": [
    {"menu_item_id": 1, "quantity": 2, "customization_ids": [2, 5, 9, 12]}
  ]
}
```

The server calculates and saves the price. For a `5.00` drink with a `0.75` size upgrade and `0.75` topping, two drinks cost `13.00`. Item `unit_price` is the saved base price, each option has its saved `price_at_order`, and `line_total` includes add-ons and quantity. Money is returned as decimal strings. Catalog names come from the current catalog.

Send a status update with a body such as `{"status":"preparing"}`. Admins can move an order through `pending → preparing → ready → completed` and can cancel an order in `pending` or `preparing`. Customers can cancel their own pending orders. Repeating a status update already applied is safe when the role is authorized to request it.

| HTTP status | Typical cause |
| --- | --- |
| 400 | Invalid fields, options, quantity, or status |
| 401 | Missing, invalid, or expired token, or missing user |
| 403 | Another customer's order or an admin-only action |
| 404 | Missing drink or order |
| 409 | Unavailable drink or option, duplicate menu name, or disallowed state transition |
