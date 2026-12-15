import os
import sys
import traceback

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

try:
    from src.app import create_app

    app = create_app()
except Exception as startup_error:
    traceback.print_exc(file=sys.stderr)
    from flask import Flask, jsonify

    app = Flask(__name__)
    _err_type = type(startup_error).__name__
    _err_msg = str(startup_error)
    if "@" in _err_msg:
        _err_msg = _err_msg.split("@", 1)[-1]

    @app.route("/api/health")
    def health_error():
        return jsonify({
            "status": "startup_error",
            "error_type": _err_type,
            "error": _err_msg,
        }), 500
