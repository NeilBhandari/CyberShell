import uvicorn

if __name__ == "__main__":
    uvicorn.run(
        "cybershell.api:app",
        host="127.0.0.1",
        port=8717,
        access_log=False,
        proxy_headers=False,
    )
