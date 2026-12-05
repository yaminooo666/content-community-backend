from fastapi import FastAPI
from routers import posts,auth,vote,comments


app = FastAPI()
app.include_router(posts.router)
app.include_router(auth.router)
app.include_router(vote.router)
app.include_router(comments.router)



