from app import create_app

app = create_app()

with app.test_client() as c:
    r = c.get('/health')
    print(r.status_code, r.get_json())