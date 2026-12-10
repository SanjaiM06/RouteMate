import logging
import secrets
from flask import Flask, abort, g, render_template, request, session, jsonify
from . import tickets
from .config import load_config
from .validators import AppError


def create_app(config=None, store=None, auth_provider=None):
    app = Flask(__name__)
    app.config.update(config or load_config())
    if store is None:
        from .firebase import connect
        store, auth_provider = connect()
    app.extensions["store"], app.extensions["auth"] = store, auth_provider
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    from .web import bp, load_user
    from .admin import bp as admin_bp
    app.before_request(load_user)
    app.register_blueprint(bp)
    app.register_blueprint(admin_bp, url_prefix="/admin")

    @app.before_request
    def csrf_protect():
        if request.method == "POST":
            sent = request.headers.get("X-CSRF-Token") or request.form.get("csrf", "")
            if not secrets.compare_digest(sent, session.get("csrf", secrets.token_hex())):
                abort(400, "Your page expired. Refresh and try again.")

    def csrf_token():
        session.setdefault("csrf", secrets.token_hex(24))
        return session["csrf"]

    app.jinja_env.globals["csrf_token"] = csrf_token
    app.jinja_env.filters["when"] = tickets.when

    def error_page(message, status):
        if request.is_json:
            return jsonify(error=message), status
        return render_template("error.html", message=message, status=status), status

    app.register_error_handler(AppError, lambda e: error_page(e.message, e.status))
    for code in (400, 403, 404, 405, 413):
        app.register_error_handler(code, lambda e: error_page(e.description, e.code))

    @app.errorhandler(500)
    def server_error(e):
        return error_page("Something went wrong. Please try again.", 500)

    @app.after_request
    def headers(resp):
        resp.headers.update({
            "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY",
            "Referrer-Policy": "strict-origin-when-cross-origin",
            "Content-Security-Policy": "default-src 'self'; script-src 'self' https://www.gstatic.com https://apis.google.com; "
            "connect-src 'self' https://identitytoolkit.googleapis.com https://securetoken.googleapis.com; "
            "img-src 'self' data:; style-src 'self'"})
        if g.get("user"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.cli.command("send-reminders")
    def send_reminders():
        from . import reminders
        print(reminders.run(app.extensions["store"], app.config))

    return app
