"""Entry point: python -m warren"""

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
        reload=True,
    )


if __name__ == "__main__":
    main()
