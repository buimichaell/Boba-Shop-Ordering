"""Real MySQL endpoint tests. Run with python -m pytest --mysql."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import timedelta
from threading import Barrier

import pytest
from flask_jwt_extended import create_access_token

from app import create_app

pytestmark = pytest.mark.integration


def order(case, payload=None):
    return case['client'].post('/api/v1/orders', json=payload if payload is not None else case['payload'],
                               headers=case['headers']['customer'])


def counts(case):
    with case['db'].cursor() as cursor:
        result = []
        for table in ['orders', 'order_items', 'order_item_customizations']:
            cursor.execute(f'SELECT COUNT(*) FROM {table}')
            result.append(cursor.fetchone()[0])
    return result


def test_menu_pagination_search_and_options(case):
    client = case['client']
    response = client.get('/api/v1/menu?per_page=2&page=2')
    assert response.status_code == 200
    assert len(response.json['data']) == 2
    assert response.json['pagination']['total'] == 14
    assert client.get('/api/v1/menu?q=Snowy').json['pagination']['total'] == 2
    assert client.get('/api/v1/menu?q=%27%20OR%201%3D1%20--').json['data'] == []
    assert {row['name'] for row in client.get('/api/v1/menu/options?type=size').json['data']} == {'Regular','Large'}


@pytest.mark.parametrize('path', ['/api/v1/menu?page=0','/api/v1/menu?per_page=101',
    '/api/v1/menu?page=abc','/api/v1/menu?available=bad','/api/v1/menu?q=', '/api/v1/menu/options?type=bad'])
def test_bad_query(case, path):
    assert case['client'].get(path).status_code == 422


def test_admin_menu_crud_and_preserved_seed(case):
    client, headers = case['client'], case['headers']['admin']
    created = client.post('/api/v1/menu', json={'name':'Test Tea','price':'6.25'}, headers=headers)
    assert created.status_code == 201
    path = created.headers['Location']
    assert client.get(path).json['data']['price'] == '6.25'
    assert client.patch(path,json={'price':'7.00'},headers=headers).json['data']['price'] == '7.00'
    assert client.delete(path,headers=headers).status_code == 204
    assert client.get(path).json['data']['is_available'] is False
    item_id = case['menu']['Premium Jasmine Milk Tea']['id']
    client.patch(f'/api/v1/menu/{item_id}',json={'price':'9.00'},headers=headers)
    result = case['app'].test_cli_runner().invoke(args=['menu','seed-molly'])
    assert result.exit_code == 0
    assert client.get(f'/api/v1/menu/{item_id}').json['data']['price'] == '9.00'


@pytest.mark.parametrize('method,path', [('post','/api/v1/menu'),('patch','/api/v1/menu/1'),
    ('delete','/api/v1/menu/1'),('post','/api/v1/orders'),('get','/api/v1/orders'),
    ('get','/api/v1/orders/1'),('patch','/api/v1/orders/1/status')])
def test_missing_auth(case, method, path):
    assert getattr(case['client'],method)(path).status_code == 401


@pytest.mark.parametrize('payload', [{},{'name':'Bad'},{'name':' ','price':1},
    {'name':'Bad','price':-1},{'name':'Bad','price':'NaN'},{'name':'Bad','price':True},
    {'name':'Bad','price':'1.001'},{'name':'Bad','price':1,'is_available':'false'},
    {'name':'Bad','price':1,'id':1}])
def test_menu_bad_input(case,payload):
    assert case['client'].post('/api/v1/menu',json=payload,headers=case['headers']['admin']).status_code == 422


def test_auth_and_conflicts(case):
    client = case['client']
    assert client.post('/api/v1/menu',json={'name':'Test','price':1},headers=case['headers']['customer']).status_code == 403
    assert client.post('/api/v1/menu',json={'name':'Snowy Jasmine','price':1},headers=case['headers']['admin']).status_code == 409
    assert client.get('/api/v1/menu/2147483647').status_code == 404
    assert client.get('/api/v1/orders',headers={'Authorization':'Bearer invalid'}).status_code == 401
    with case['app'].app_context():
        token = create_access_token(identity=str(case['users']['customer']['id']), expires_delta=timedelta(seconds=-1))
    assert client.get('/api/v1/orders',headers={'Authorization':'Bearer '+token}).status_code == 401


def test_checkout_price_persistence_history_and_roles(case):
    response = order(case)
    assert response.status_code == 201
    data = response.json['data']
    assert data['total_price'] == '14.50'
    assert data['items'][0]['unit_price'] == '7.25'
    assert len(data['items'][0]['customizations']) == 4
    fresh = create_app(dict(case['app'].config)).test_client()
    saved = fresh.get(response.headers['Location'],headers=case['headers']['customer']).json['data']
    assert {key: saved[key] for key in data} == data
    assert fresh.get(response.headers['Location'],headers=case['headers']['other']).status_code == 403
    assert fresh.get(response.headers['Location'],headers=case['headers']['admin']).status_code == 200
    assert fresh.get('/api/v1/orders',headers=case['headers']['other']).json['pagination']['total'] == 0
    assert fresh.get('/api/v1/orders',headers=case['headers']['customer']).json['pagination']['total'] == 1


@pytest.mark.parametrize('change', ['no_items','bad_item','bad_quantity','duplicate','unknown','two_sizes','unavailable'])
def test_invalid_orders_leave_no_rows(case, change):
    body = deepcopy(case['payload'])
    line = body['items'][0]
    expected = 422
    if change == 'no_items': body['items'] = []
    elif change == 'bad_item': body['items'] = [None]
    elif change == 'bad_quantity': line['quantity'] = True
    elif change == 'duplicate': line['customization_ids'].append(line['customization_ids'][0])
    elif change == 'unknown':
        line['menu_item_id'] = 2147483647
        expected = 404
    elif change == 'two_sizes': line['customization_ids'].append(case['options']['Regular']['id'])
    elif change == 'client_price': line['unit_price'] = 0
    elif change == 'client_user': body['user_id'] = case['users']['other']['id']
    else:
        with case['db'].cursor() as cursor:
            cursor.execute('UPDATE menu_items SET is_available=FALSE WHERE id=%s',(line['menu_item_id'],))
        expected = 422
    assert order(case,body).status_code == expected
    assert counts(case) == [0,0,0]


def test_real_database_error_rolls_back_checkout(case,monkeypatch):
    from app.services import checkout
    original = checkout.prepare_order_item
    def fail_fk(*args):
        item = original(*args)
        item['customizations'] = [dict(row) for row in item['customizations']]
        item['customizations'][0]['id'] = 2147483647
        return item
    monkeypatch.setattr(checkout,'prepare_order_item',fail_fk)
    monkeypatch.setitem(case['app'].config, 'PROPAGATE_EXCEPTIONS', False)
    response = order(case)
    assert response.status_code == 500
    assert response.json['code'] == 'INTERNAL_SERVER_ERROR'
    assert counts(case) == [0,0,0]
    monkeypatch.setattr(checkout,'prepare_order_item',original)
    assert order(case).status_code == 201


def test_status_transitions_and_snapshot(case):
    response = order(case)
    order_id = response.json['data']['id']
    path = f'/api/v1/orders/{order_id}/status'
    client, headers = case['client'],case['headers']
    assert client.patch(path,json={'status':'cancelled'},headers=headers['other']).status_code == 403
    assert client.patch(path,json={'status':'preparing'},headers=headers['customer']).status_code == 403
    assert client.patch(path,json={'status':'ready'},headers=headers['admin']).status_code == 409
    assert client.patch(path,json={'status':'preparing'},headers=headers['admin']).status_code == 200
    assert client.patch(path,json={'status':'cancelled'},headers=headers['customer']).status_code == 409
    for status in ['ready','completed','completed']:
        assert client.patch(path,json={'status':status},headers=headers['admin']).status_code == 200
    assert client.patch(path,json={'status':'pending'},headers=headers['admin']).status_code == 409
    drink = case['menu']['Premium Jasmine Milk Tea']['id']
    client.patch(f'/api/v1/menu/{drink}',json={'price':'9.99'},headers=headers['admin'])
    client.delete(f'/api/v1/menu/{drink}',headers=headers['admin'])
    assert client.get(response.headers['Location'],headers=headers['customer']).json['data']['total_price'] == '14.50'


def test_concurrent_customer_cancel_and_admin_prepare(case):
    order_id = order(case).json['data']['id']
    barrier = Barrier(2)
    def change(owner,status):
        with case['app'].test_client() as client:
            barrier.wait(timeout=10)
            return client.patch(f'/api/v1/orders/{order_id}/status',json={'status':status},headers=case['headers'][owner]).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        a=pool.submit(change,'customer','cancelled')
        b=pool.submit(change,'admin','preparing')
        assert sorted([a.result(timeout=15),b.result(timeout=15)]) == [200,409]


def test_multiple_drinks_have_correct_line_totals(case):
    body = deepcopy(case['payload'])
    second = deepcopy(body['items'][0])
    second['menu_item_id'] = case['menu']['Snowy Jasmine']['id']
    second['quantity'] = 1
    body['items'].append(second)
    response = order(case, body)
    assert response.status_code == 201
    data = response.json['data']
    assert data['total_price'] == '22.75'
    assert [line['subtotal'] for line in data['items']] == ['14.50', '8.25']
    assert counts(case) == [1, 2, 8]


def test_customer_cancellation_is_saved_and_repeatable(case):
    order_id = order(case).json['data']['id']
    path = f'/api/v1/orders/{order_id}/status'
    for _ in range(2):
        response = case['client'].patch(path, json={'status': 'cancelled'}, headers=case['headers']['customer'])
        assert response.status_code == 200
        assert response.json['data']['status'] == 'cancelled'
    history = case['client'].get('/api/v1/orders?status=cancelled', headers=case['headers']['customer'])
    assert history.json['pagination']['total'] == 1


@pytest.mark.parametrize('unknown', [False, True])
def test_unknown_or_unavailable_option_prevents_checkout(case, unknown):
    body = deepcopy(case['payload'])
    if unknown:
        body['items'][0]['customization_ids'][0] = 2147483647
    else:
        option_id = body['items'][0]['customization_ids'][0]
        with case['db'].cursor() as cursor:
            cursor.execute('UPDATE customizations SET is_available=FALSE WHERE id=%s', (option_id,))
    assert order(case, body).status_code == (404 if unknown else 422)
    assert counts(case) == [0, 0, 0]


def test_checkout_delegates_with_a_clean_transaction_and_trusted_identity(case, monkeypatch):
    from app.services import checkout
    original = checkout.create_order
    calls = []
    def delegated(db, user_id, data):
        assert not db.in_transaction
        calls.append(user_id)
        return original(db, user_id, data)
    monkeypatch.setattr(checkout, 'create_order', delegated)
    body = {'user_id': case['users']['other']['id'], 'total_price': '0.01', 'status': 'completed',
            'items': [{'menu_item_id': case['menu']['Premium Jasmine Milk Tea']['id'],
                       'quantity': 1, 'unit_price': '0.01'}]}
    response = order(case, body)
    assert response.status_code == 201
    data = response.json['data']
    assert calls == [case['users']['customer']['id']]
    assert data['user_id'] == case['users']['customer']['id']
    assert data['status'] == 'pending'
    assert data['total_price'] == '5.75'
    assert data['items'][0]['customizations'] == []


def test_checkout_preserves_service_customer_only_rule(case):
    response = case['client'].post('/api/v1/orders', json=case['payload'], headers=case['headers']['admin'])
    assert response.status_code == 403
    assert response.json == {'code': 'FORBIDDEN', 'message': 'Only customers may place orders.', 'details': {}}
    assert counts(case) == [0, 0, 0]


def test_checkout_preserves_central_validation_error_details(case):
    body = deepcopy(case['payload'])
    body['items'][0]['quantity'] = 0
    response = order(case, body)
    assert response.status_code == 422
    assert response.json['code'] == 'INVALID_FIELD'
    assert response.json['details'] == {'field': 'quantity'}
    assert 'error' not in response.json


def test_catalog_changes_do_not_modify_option_price_snapshots(case):
    response = order(case)
    original = response.json['data']
    topping_id = case['options']['Boba']['id']
    with case['db'].cursor() as cursor:
        cursor.execute('UPDATE customizations SET extra_price=3.00, is_available=FALSE WHERE id=%s', (topping_id,))
    saved = case['client'].get(response.headers['Location'], headers=case['headers']['customer']).json['data']
    assert saved['total_price'] == original['total_price']
    assert next(option for option in saved['items'][0]['customizations'] if option['id'] == topping_id)['extra_price'] == '0.75'


def test_claimed_admin_role_cannot_override_database_role(case):
    with case['app'].app_context():
        token = create_access_token(identity=str(case['users']['customer']['id']), additional_claims={'role': 'admin'})
    response = case['client'].post('/api/v1/menu', json={'name': 'Forbidden', 'price': '1.00'},
                                   headers={'Authorization': 'Bearer ' + token})
    assert response.status_code == 403


def test_deleted_account_cannot_use_old_token(case):
    with case['db'].cursor() as cursor:
        cursor.execute('DELETE FROM users WHERE id=%s', (case['users']['other']['id'],))
    assert case['client'].get('/api/v1/orders', headers=case['headers']['other']).status_code == 401
    assert case['client'].post('/api/v1/orders', json=case['payload'], headers=case['headers']['other']).status_code == 401


def test_request_json_and_supported_methods(case):
    client, headers = case['client'], case['headers']['admin']
    response = client.post('/api/v1/menu', data='{', content_type='application/json', headers=headers)
    assert response.status_code == 400
    assert set(response.json) == {'code', 'message', 'details'}
    assert client.post('/api/v1/menu', data='text', headers=headers).status_code == 415
    assert client.post('/api/v1/menu', json=[], headers=headers).status_code == 422
    response = client.put('/api/v1/orders')
    assert response.status_code == 405
    assert 'GET' in response.headers['Allow']


def test_database_schema_relationships_reject_orphan_order_items(case):
    import mysql.connector
    with case['db'].cursor() as cursor, pytest.raises(mysql.connector.IntegrityError):
        cursor.execute('INSERT INTO order_items (order_id, menu_item_id, quantity, unit_price) VALUES (%s,%s,%s,%s)',
                       (2147483647, case['menu']['Premium Jasmine Milk Tea']['id'], 1, '5.75'))
