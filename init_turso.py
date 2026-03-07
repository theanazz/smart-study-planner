import os
import sys

# Load environment variables directly from the shell or existing .env before we import models
from dotenv import load_dotenv
load_dotenv()

# We need the user to export their Turso keys first, so let's verify
turso_url = os.environ.get('TURSO_DB_URL')
turso_token = os.environ.get('TURSO_AUTH_TOKEN')

if not turso_url or not turso_token:
    print("ERROR: Missing Turso Environment Variables!")
    print("Please make sure you have added TURSO_DB_URL and TURSO_AUTH_TOKEN to your .env file")
    sys.exit(1)

print(f"Connecting to Turso Database: {turso_url}...")

# Import our app's models module
import models

try:
    # This will trigger our proxy connection to Turso and execute the schema!
    models.init_db()
    print("SUCCESS: Database tables created successfully on Turso!")
except Exception as e:
    print(f"FAILED: Could not initialize database. Error details:")
    print(e)
