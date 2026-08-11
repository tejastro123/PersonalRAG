"""
Setup script for PersonalRAG local development.

This script helps you get started without Docker.
"""

import os
import sys


def check_postgresql():
    """Check if PostgreSQL is available."""
    import subprocess
    try:
        result = subprocess.run(["psql", "--version"], capture_output=True, text=True)
        if result.returncode == 0:
            print(f"PostgreSQL found: {result.stdout.strip()}")
            return True
    except FileNotFoundError:
        pass
    print("PostgreSQL not found. Please install it from https://www.postgresql.org/download/")
    return False


def check_database():
    """Check if database connection works."""
    try:
        from config.settings import get_settings
        settings = get_settings()
        if "postgresql" in settings.database_url:
            import asyncpg
            import asyncio

            async def test_conn():
                conn = await asyncpg.connect(settings.database_url.replace("+asyncpg", ""))
                await conn.close()

            asyncio.run(test_conn())
            print("Database connection successful!")
            return True
    except Exception as e:
        print(f"Database connection failed: {e}")
    return False


def check_ollama():
    """Check if Ollama is running."""
    import urllib.request
    try:
        from config.settings import get_settings
        settings = get_settings()
        url = f"{settings.ollama_base_url}/api/tags"
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=5) as resp:
            if resp.status == 200:
                print("Ollama is running!")
                return True
    except Exception:
        pass
    print("Ollama not found (optional). Install from https://ollama.com/")
    return False


if __name__ == "__main__":
    print("PersonalRAG Setup Check")
    print("=" * 40)

    print("\n1. Checking PostgreSQL...")
    pg_ok = check_postgresql()

    print("\n2. Checking database connection...")
    db_ok = check_database()

    print("\n3. Checking Ollama (optional)...")
    ollama_ok = check_ollama()

    print("\n" + "=" * 40)
    if pg_ok and db_ok:
        print("Ready to run! Start with: python run.py")
    else:
        print("Please fix the issues above before running.")
        sys.exit(1)
