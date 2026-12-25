#!/usr/bin/env python3
"""Create the API's database tables and store the owner's GitHub projects."""

import asyncio
import os
import sys

import httpx

sys.path.append(os.path.dirname(os.path.dirname(__file__)))

from app.core.database import SessionLocal, engine
from app.models.database import Base
from app.services.github_service import GitHubService


def main() -> None:
    Base.metadata.create_all(bind=engine)
    print("Database tables are ready.")
    try:
        with SessionLocal() as db:
            result = asyncio.run(GitHubService().sync_projects_to_database(db))
    except httpx.HTTPError as error:
        sys.exit(f"GitHub sync failed: {error}. Run this script again to retry it.")
    print(f"GitHub sync finished: {result}")


if __name__ == "__main__":
    main()
