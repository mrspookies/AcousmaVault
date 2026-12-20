from app import create_app

app = create_app()

with app.app_context():
    rules = [str(rule) for rule in app.url_map.iter_rules()]
    for r in rules:
        if 'health' not in r.lower():
            print(r)