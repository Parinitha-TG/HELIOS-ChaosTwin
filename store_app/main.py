
from fastapi import FastAPI

app = FastAPI(title="ChaosTwin Store App")


@app.get("/")
async def home():
    return {"message": "ChaosTwin Store App is running!"}


@app.get("/health")
async def health():
    return {"status": "healthy"}
    