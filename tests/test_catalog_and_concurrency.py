from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from flask import Flask
from flask.testing import FlaskClient


def test_seed_preserves_edited_price(
    app: Flask, client: FlaskClient, auth: dict[str, dict[str, str]],
) -> None:
    runner = app.test_cli_runner()
    seeded = runner.invoke(args=["menu", "seed-molly"])
    assert seeded.exit_code == 0, seeded.output
    menu = client.get("/api/v1/menu?q=Snowy").json["data"]
    assert {drink["name"] for drink in menu} == {"Snowy Gardenia", "Snowy Jasmine"}
    route = f"/api/v1/menu/{menu[0]['id']}"
    assert client.patch(route, json={"price": "9.00"}, headers=auth["admin"]).status_code == 200

    reseeded = runner.invoke(args=["menu", "seed-molly"])
    assert reseeded.exit_code == 0, reseeded.output
    assert client.get(route).json["data"]["price"] == "9.00"
    assert client.get("/api/v1/menu?q=Snowy").json["pagination"]["total"] == 2


def test_customer_cancel_and_staff_prepare_are_serialized(
    app: Flask, client: FlaskClient, auth: dict[str, dict[str, str]],
) -> None:
    payload = {"items": [{"menu_item_id": 1, "quantity": 1, "customization_ids": [1, 3, 4]}]}
    order = client.post("/api/v1/orders", json=payload, headers=auth["customer"])
    assert order.status_code == 201
    location = order.headers["Location"]
    barrier = Barrier(2)

    def change_status(role: str, status: str) -> tuple[int, str]:
        with app.test_client() as worker:
            barrier.wait(timeout=10)
            response = worker.patch(
                f"{location}/status", json={"status": status}, headers=auth[role]
            )
            return response.status_code, status

    with ThreadPoolExecutor(max_workers=2) as pool:
        cancellation = pool.submit(change_status, "customer", "cancelled")
        preparation = pool.submit(change_status, "admin", "preparing")
        responses = [cancellation.result(timeout=15), preparation.result(timeout=15)]

    assert sorted(code for code, _ in responses) == [200, 409]
    winning_status = next(status for code, status in responses if code == 200)
    assert client.get(location, headers=auth["customer"]).json["data"]["status"] == winning_status
