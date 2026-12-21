import os

from app import create_app

app = create_app()

if __name__ == "__main__":
    # The debugger shows code and a console in the browser, so it is off unless asked for:
    # set FLASK_DEBUG=1 while developing (auto-reload and the debugger page).
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
