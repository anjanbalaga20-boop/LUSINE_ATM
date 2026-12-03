# Entry point used by hosting services (PythonAnywhere, gunicorn, etc.)
from app import app as application   # PythonAnywhere looks for "application"
app = application                    # gunicorn / Railway look for "app"
