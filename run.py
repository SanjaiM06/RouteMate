import os
from app import create_app, reminders

app = create_app()

if __name__ == "__main__":
    debug = os.getenv("FLASK_DEBUG") == "1"
    # with the debug reloader, start the scheduler only in the child process
    if os.getenv("SCHEDULER_ENABLED", "1") == "1" and (not debug or os.getenv("WERKZEUG_RUN_MAIN") == "true"):
        reminders.start_scheduler(app)
    app.run(debug=debug)
