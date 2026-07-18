import click
from flask.cli import with_appcontext
from app.extensions import db
from app.models import User

@click.command('make-admin')
@click.argument('username')
@with_appcontext
def make_admin_command(username):
    """Grant admin status to a specific user."""
    user = User.query.filter_by(username=username).first()
    if not user:
        click.echo(f"Error: User '{username}' not found.")
        return
    
    user.is_admin = True
    db.session.commit()
    click.echo(f"Success: User '{username}' is now an Admin.")

@click.command('init-db')
@with_appcontext
def init_db_command():
    """Clear existing data and create new tables, and seed default admin."""
    # Create all tables
    db.create_all()
    click.echo("Database tables created.")

    # Check if admin already exists
    admin_user = User.query.filter_by(username='admin').first()
    if not admin_user:
        admin_user = User(username='admin', is_admin=True, can_use_tokens=True)
        admin_user.set_password('AdminPass123!')
        db.session.add(admin_user)
        db.session.commit()
        click.echo("Seeded default admin user: username='admin', password='AdminPass123!'")
    else:
        click.echo("Admin user already exists.")

def register_cli_commands(app):
    """Register CLI commands with the Flask application instance."""
    app.cli.add_command(make_admin_command)
    app.cli.add_command(init_db_command)
