import sys
import os

# Add repository root to sys.path so modules can be imported when run directly
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from database import engine, Base
import models

print("Creating database tables...")
Base.metadata.create_all(bind=engine)
print("Tables created successfully!")
