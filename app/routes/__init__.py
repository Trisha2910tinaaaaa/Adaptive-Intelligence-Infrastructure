from flask import Flask


def register_blueprints(app: Flask) -> None:
    from .approvals import bp as approvals_bp
    from .auth import bp as auth_bp
    from .dashboard import bp as dashboard_bp
    from .datasets import bp as datasets_bp
    from .experiments import bp as experiments_bp
    from .main import bp as main_bp
    from .optimizer import bp as optimizer_bp
    from .registry import bp as registry_bp
    from .settings import bp as settings_bp
    from .tasks import bp as tasks_bp

    for bp in (main_bp, auth_bp, dashboard_bp, tasks_bp, optimizer_bp, datasets_bp, registry_bp,
               experiments_bp, approvals_bp, settings_bp):
        app.register_blueprint(bp)
