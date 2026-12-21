import click
from werkzeug.security import generate_password_hash


def register_cli(app):
    """Register local-only management commands (never exposed over HTTP)."""

    @app.cli.command('create-admin')
    @click.argument('username')
    @click.option('--password', prompt=True, hide_input=True, confirmation_prompt=True,
                  help='Password for the admin user (prompted if omitted).')
    def create_admin(username, password):
        """Create an admin user, or promote an existing user to admin."""
        from . import db
        from .models import User

        if len(username.strip()) < 3 or len(username.strip()) > 32:
            raise click.ClickException('username must be 3-32 characters')
        if len(password) < 8:
            raise click.ClickException('password must be at least 8 characters')

        username = username.strip()
        user = User.query.filter_by(username=username).first()
        if user is None:
            user = User(username=username,
                        password_hash=generate_password_hash(password),
                        role='admin')
            db.session.add(user)
        else:
            user.role = 'admin'

        db.session.commit()
        click.echo(f'{user.username}: id={user.id} role={user.role}')
