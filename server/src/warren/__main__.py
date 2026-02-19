"""Entry point: python -m warren"""

import os

import uvicorn

from warren.config import Settings


def main():
    settings = Settings()
    uvicorn.run(
        "warren.app:app",
        host=settings.host,
        port=settings.port,
        proxy_headers=True,
        forwarded_allow_ips="*",
        reload=os.environ.get("WARREN_DEV", "") == "1",
    )


if __name__ == "__main__":
    main()
